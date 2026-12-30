from __future__ import annotations

import hashlib
import json
import re
from dataclasses import replace
from functools import lru_cache
from typing import TYPE_CHECKING

from hashmarks.python_ast_cache import UNQUALIFIED_SOURCE_ENCODING
from hashmarks.records import (
    CODEMAP_SCHEMA,
    ArtifactBinding,
    EdgeRecord,
    ParsedArtifact,
    SymbolRecord,
)

from .model import allocate_symbol_occurrence
from .outline_text import outline_lines
from .providers import ECMASCRIPT_GRAMMARS, TreeSitterRangeProvider, source_grammar
from .python_ast import (
    PYTHON_PARSER,
    estimate_tokens,
    lexical_records,
    parse_python,
    python_parser_signature,
)
from .source_languages import SOURCE_LANGUAGES

if TYPE_CHECKING:
    from .providers import SourceRangeProvider

NODE_PARSER = "hashmarks.ecmascript-syntax.v7"
GO_PARSER = "hashmarks.go-outline.v4"
RUST_PARSER = "hashmarks.rust-outline.v4"
JAVA_PARSER = "hashmarks.java-outline.v2"
SQL_PARSER = "hashmarks.sql-outline.v2"
PATH_ONLY_PARSER = "hashmarks.path-only.v4"
_ARTIFACT_KEY_DOMAIN = b"hashmarks.codemap-artifact.v6\0"


_PARSER_BY_LANGUAGE = {
    "python": PYTHON_PARSER,
    "go": GO_PARSER,
    "rust": RUST_PARSER,
    "java": JAVA_PARSER,
    "sql": SQL_PARSER,
}


def classify_parse_error(error: str) -> str:
    """Expose a bounded category without disclosing source or exception text."""
    if error.startswith(
        ("SyntaxError:", "IndentationError:", "TabError:", "ValueError:")
    ):
        return "syntax"
    if error.startswith(("UnicodeDecodeError:", "UnicodeError:")):
        return "encoding"
    return {
        UNQUALIFIED_SOURCE_ENCODING: "encoding",
        "invalid-utf8": "encoding",
        "null-byte-text": "null-byte",
        "native-syntax-unavailable": "provider-unavailable",
        "native-syntax-provider-changed": "provider-changed",
        "native-syntax-parse-failed": "native-parse-failed",
        "native-syntax-node-bound": "node-bound",
    }.get(error, "other")


def parser_id(language: str) -> str:
    if language in ECMASCRIPT_GRAMMARS:
        return NODE_PARSER
    return _PARSER_BY_LANGUAGE.get(language, PATH_ONLY_PARSER)


def declaration_basis(
    language: str, range_provider: SourceRangeProvider
) -> tuple[str, bool]:
    """Return the declaration source and whether syntax qualification is retained.

    This is parser provenance, not a per-file success or completeness claim.
    Arbitrary enrichers may replace parser artifacts, including parse_error.
    """
    if type(range_provider) is not TreeSitterRangeProvider:
        return "configured-provider-index", False
    parser = parser_id(language)
    if parser == PYTHON_PARSER:
        return "python-ast", True
    if parser == NODE_PARSER:
        return "native-syntax", True
    if parser in {GO_PARSER, RUST_PARSER, JAVA_PARSER, SQL_PARSER}:
        return "advisory-outline-with-optional-native-ranges", False
    return "path-only-with-optional-native-ranges", False


def parser_signature(
    language: str,
    range_provider: SourceRangeProvider | None = None,
    *,
    path: str | None = None,
) -> str:
    grammar = source_grammar(path) or language if path is not None else language
    return _signature_for_grammar(language, grammar, range_provider)


def _signature_for_grammar(
    language: str, grammar: str, range_provider: SourceRangeProvider | None
) -> str:
    """Sample the provider for the exact grammar used by this artifact."""
    base = python_parser_signature() if language == "python" else parser_id(language)
    if range_provider is None:
        return base
    extra = range_provider.signature(grammar)
    return base if extra is None else f"{base}+{extra}"


def parser_configuration_identity(provider: SourceRangeProvider) -> str:
    """Bind the configured grammar surface used by the index and its readers.

    Reverse evidence can come from languages outside the requested paths.
    Hash the bounded signature set without exposing custom provider details.
    """
    grammars = {"text"}
    for suffix in SOURCE_LANGUAGES:
        grammar = source_grammar("member" + suffix)
        if grammar is not None:
            grammars.add(grammar)
    signatures = {
        grammar: parser_signature(grammar, provider) for grammar in sorted(grammars)
    }
    encoded = json.dumps(
        signatures, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")
    # A storage projection change can invalidate unrequested members and
    # cached disclosures even when the provider signatures have not changed.
    return "sha256:" + hashlib.sha256(_ARTIFACT_KEY_DOMAIN + encoded).hexdigest()


def artifact_key_for(
    file_digest: str,
    language: str,
    *,
    range_provider: SourceRangeProvider | None = None,
    path: str | None = None,
) -> str:
    grammar = source_grammar(path) or language if path is not None else language
    return _artifact_key(
        file_digest,
        language,
        grammar,
        _signature_for_grammar(language, grammar, range_provider),
    )


def _artifact_payload(
    file_digest: str, language: str, grammar: str, parser: str, schema: str
) -> bytes:
    return json.dumps(
        {
            "schema": schema,
            "parser": parser,
            "grammar": grammar,
            "file_digest": file_digest,
            "language": language,
        },
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")


@lru_cache(maxsize=64)
def _artifact_key_parts(
    language: str, grammar: str, parser: str, schema: str
) -> tuple[bytes, bytes] | None:
    """Split the canonical encoding at the empty digest, never at provider text."""
    payload = _artifact_payload("", language, grammar, parser, schema)
    before, slot, after = payload.partition(b'"file_digest":""')
    if not slot:
        return None
    return before + slot[:-2], after


def _artifact_key(file_digest: str, language: str, grammar: str, parser: str) -> str:
    metadata = (language, grammar, parser, CODEMAP_SCHEMA)
    if type(file_digest) is str and all(
        type(item) is str and len(item) <= 512 for item in metadata
    ):
        if len(file_digest) <= 128:
            return _cached_artifact_key(file_digest, metadata, _ARTIFACT_KEY_DOMAIN)
        return _encode_artifact_key(file_digest, metadata, _ARTIFACT_KEY_DOMAIN)
    payload = _artifact_payload(file_digest, *metadata)
    return hashlib.sha256(_ARTIFACT_KEY_DOMAIN + payload).hexdigest()


def _encode_artifact_key(
    file_digest: str, metadata: tuple[str, str, str, str], domain: bytes
) -> str:
    parts = _artifact_key_parts(*metadata)
    if parts is None:
        payload = _artifact_payload(file_digest, *metadata)
    else:
        before, after = parts
        payload = before + json.dumps(file_digest).encode("utf-8") + after
    return hashlib.sha256(domain + payload).hexdigest()


# Only the pure encoding is shared. The live digest and provider signature
# have already been sampled, and schema and domain are part of the key.
_cached_artifact_key = lru_cache(maxsize=256)(_encode_artifact_key)


def matches_artifact_key(binding: ArtifactBinding, key: str, *, path: str) -> bool:
    """Qualify decoded fields against the expected source and parser address."""
    grammar = source_grammar(path) or binding.language
    return (
        binding.artifact_key
        == key
        == _artifact_key(binding.file_digest, binding.language, grammar, binding.parser)
    )


def _symbol(
    *,
    name: str,
    kind: str,
    signature: str,
    line: int,
    parent: str | None = None,
) -> SymbolRecord:
    qualname = name if parent is None else f"{parent}.{name}"
    return SymbolRecord(
        name=name,
        qualname=qualname,
        kind=kind,
        signature=signature.rstrip(),
        start_line=line,
        end_line=line,
        signature_tokens=estimate_tokens(signature),
        body_tokens=estimate_tokens(signature),
        parent=parent,
    )


def _go_outline(source: str, *, file_digest: str) -> ParsedArtifact:
    symbols: list[SymbolRecord] = []
    edges: list[EdgeRecord] = []
    in_import = False
    for line_no, raw in enumerate(source.split("\n"), 1):
        stripped = raw.strip()
        if stripped.startswith("import ("):
            in_import = True
            continue
        if in_import and stripped == ")":
            in_import = False
            continue
        if stripped.startswith("import ") or in_import:
            match = re.search(r'"([^"]+)"', stripped)
            if match:
                edges.append(
                    EdgeRecord(None, "import", match.group(1), line_no, "lexical")
                )
        match = re.match(
            r"^func\s+(?:\([^)]*\)\s*)?([A-Za-z_][A-Za-z0-9_]*)\s*\(", stripped
        )
        if match:
            kind = "method" if stripped.startswith("func (") else "function"
            symbols.append(
                _symbol(
                    name=match.group(1),
                    kind=kind,
                    signature=stripped.split("{")[0].rstrip(),
                    line=line_no,
                )
            )
            continue
        match = re.match(
            r"^type\s+([A-Za-z_][A-Za-z0-9_]*)\s+(struct|interface)\b", stripped
        )
        if match:
            symbols.append(
                _symbol(
                    name=match.group(1),
                    kind=match.group(2),
                    signature=stripped.split("{")[0].rstrip(),
                    line=line_no,
                )
            )
    outline = "\n".join(
        f"{symbol.signature}  [{symbol.start_line}]" for symbol in symbols
    )
    return ParsedArtifact(
        artifact_key=artifact_key_for(file_digest, "go"),
        file_digest=file_digest,
        language="go",
        parser=GO_PARSER,
        full_tokens=estimate_tokens(source),
        outline=outline,
        symbols=tuple(symbols),
        edges=tuple(edges),
        lexical=lexical_records(source),
    )


def _rust_outline(source: str, *, file_digest: str) -> ParsedArtifact:
    symbols: list[SymbolRecord] = []
    edges: list[EdgeRecord] = []
    for line_no, raw in enumerate(source.split("\n"), 1):
        stripped = raw.strip()
        match = re.match(r"^(?:pub(?:\([^)]*\))?\s+)?use\s+([^;]+);", stripped)
        if match:
            edges.append(
                EdgeRecord(None, "import", match.group(1).strip(), line_no, "lexical")
            )
        match = re.match(
            r"^(?:pub(?:\([^)]*\))?\s+)?(?:async\s+)?fn\s+([A-Za-z_][A-Za-z0-9_]*)\s*\(",
            stripped,
        )
        if match:
            symbols.append(
                _symbol(
                    name=match.group(1),
                    kind="function",
                    signature=stripped.split("{")[0].rstrip(),
                    line=line_no,
                )
            )
            continue
        match = re.match(
            r"^(?:pub(?:\([^)]*\))?\s+)?(struct|enum|trait)\s+([A-Za-z_][A-Za-z0-9_]*)\b",
            stripped,
        )
        if match:
            symbols.append(
                _symbol(
                    name=match.group(2),
                    kind=match.group(1),
                    signature=stripped.split("{")[0].rstrip(),
                    line=line_no,
                )
            )
    outline = "\n".join(
        f"{symbol.signature}  [{symbol.start_line}]" for symbol in symbols
    )
    return ParsedArtifact(
        artifact_key=artifact_key_for(file_digest, "rust"),
        file_digest=file_digest,
        language="rust",
        parser=RUST_PARSER,
        full_tokens=estimate_tokens(source),
        outline=outline,
        symbols=tuple(symbols),
        edges=tuple(edges),
        lexical=lexical_records(source),
    )


_JAVA_NAME = r"[a-zA-Z_$][\w$]*"
_JAVA_IMPORT = re.compile(
    rf"import\s+(?:static\s+)?({_JAVA_NAME}(?:\.{_JAVA_NAME})+(?:\.\*)?)\s*;"
)
_JAVA_TYPE = re.compile(
    r"(?:(?:public|private|protected|abstract|final|sealed|non-sealed|static)\s+)*+"
    rf"(@interface|class|interface|enum|record)\s+({_JAVA_NAME})(?=[\s<({{]|$)"
)
_JAVA_MODIFIERS = re.compile(
    r"^(?:(?:public|private|protected|static|final|abstract|synchronized|native|"
    r"strictfp|default)\s+)*+"
)


def _java_method(header: str, parent: str, line: int) -> SymbolRecord | None:
    head, sep, tail = header.partition("(")
    if not sep or not re.fullmatch(r"[^;{}()]*\)(?:\s*throws\s+[\w.$,\s]+)?", tail):
        return None
    parts = _JAVA_MODIFIERS.sub("", head, count=1).rsplit(None, 1)
    if not parts or not re.fullmatch(_JAVA_NAME, parts[-1]):
        return None
    if len(parts) == 1:
        if parts[0] != parent.rsplit(".", 1)[-1]:
            return None
    elif parts[0] in {"new", "return", "throw"} or not re.fullmatch(
        r"[\w$<>\[\],.?\s]+", parts[0]
    ):
        return None
    return _symbol(
        name=parts[-1], kind="method", signature=header, line=line, parent=parent
    )


def _java_header(text: str, parents: list[str], line: int) -> SymbolRecord | None:
    header, brace, tail = text.partition("{")
    if match := _JAVA_TYPE.match(header):
        kind = "annotation" if match[1] == "@interface" else match[1]
        row = _symbol(
            name=match[2],
            kind=kind,
            signature=header,
            line=line,
            parent=parents[-1] if parents else None,
        )
        if brace and "}" not in tail:
            parents.append(row.qualname)
        return row
    if parents and (brace or text.endswith(";")):
        return _java_method(header.removesuffix(";").strip(), parents[-1], line)
    return None


def _java_outline(source: str, *, file_digest: str) -> ParsedArtifact:
    """Single-line advisory headers only at top level or directly within a type."""
    symbols: list[SymbolRecord] = []
    edges: list[EdgeRecord] = []
    depth = 0
    parents: list[str] = []
    for line_no, stripped in outline_lines(source, sql=False):
        if depth == 0 and (match := _JAVA_IMPORT.fullmatch(stripped)):
            edges.append(EdgeRecord(None, "import", match[1], line_no, "lexical"))
        # Limit the cost of constructing qualified names for deeply nested types.
        if depth == len(parents) and depth < 64:
            row = _java_header(stripped, parents, line_no)
            if row:
                symbols.append(row)
        depth += stripped.count("{") - stripped.count("}")
        if depth < 0:
            break
        del parents[depth:]
    outline = "\n".join(
        f"{symbol.signature}  [{symbol.start_line}]" for symbol in symbols
    )
    return ParsedArtifact(
        artifact_key=artifact_key_for(file_digest, "java"),
        file_digest=file_digest,
        language="java",
        parser=JAVA_PARSER,
        full_tokens=estimate_tokens(source),
        outline=outline,
        symbols=tuple(symbols),
        edges=tuple(edges),
        lexical=lexical_records(source),
    )


def _unique_symbol_occurrences(
    symbols: tuple[SymbolRecord, ...],
) -> tuple[SymbolRecord, ...]:
    """Make persisted symbol occurrence keys deterministic and unique.

    Source languages can legally contain repeated lexical qualnames: Python local
    helper redefinitions/properties, overload-style declarations, and advisory
    polyglot parsers can all surface this.  WorkspaceMapStore intentionally uses
    ``(path, qualname)`` as its compact lookup key, so repeated occurrences get a
    line-qualified derived qualname instead of making a cold CodeMap sync fail.

    The first occurrence keeps the natural qualname for ergonomic lookup. Later
    occurrences preserve ``name`` and ``parent`` but receive ``@L<line>`` (and a
    deterministic numeric suffix only if the line also collides). CodeMap is
    derived state; these occurrence suffixes are never canonical Identity input.
    """
    used: set[str] = set()
    out: list[SymbolRecord] = []
    # Invalid producer coordinates remain raw evidence; they cannot order source
    # declarations or be compared across unrelated Python value types.
    for row in sorted(
        symbols,
        key=lambda value: (
            value.start_line if type(value.start_line) is int else 0,
            value.end_line if type(value.end_line) is int else 0,
            value.qualname,
            value.kind,
        ),
    ):
        candidate = allocate_symbol_occurrence(used, row.qualname, row.start_line)
        if candidate != row.qualname:
            row = replace(row, qualname=candidate)
        out.append(row)
    return tuple(out)


def _path_only(source: str, *, file_digest: str, language: str) -> ParsedArtifact:
    """Retain retrieval text without claiming source structure or its absence."""
    return ParsedArtifact(
        artifact_key=artifact_key_for(file_digest, language),
        file_digest=file_digest,
        language=language,
        parser=NODE_PARSER if language in ECMASCRIPT_GRAMMARS else PATH_ONLY_PARSER,
        full_tokens=estimate_tokens(source),
        outline="",
        lexical=lexical_records(source),
        parse_error="native-syntax-unavailable"
        if language in ECMASCRIPT_GRAMMARS
        else None,
    )


_SQL_NAME = r'(?:"[\w$]+"|[a-zA-Z_][\w$]*)'
_SQL_CREATE = re.compile(
    r"CREATE\s+(?:OR\s+REPLACE\s+)?(?:TEMP(?:ORARY)?\s+)?(?:UNIQUE\s+)?"
    r"(TABLE|VIEW|INDEX|TRIGGER|FUNCTION|SCHEMA|SEQUENCE)\s+"
    r"(?:IF\s+NOT\s+EXISTS\s+)?+(?!IF\b)"
    rf"({_SQL_NAME}(?:\s*\.\s*{_SQL_NAME})*+)(?=\s|[;(]|$)(?!\s*\.)",
    re.IGNORECASE,
)


def _sql_outline(source: str, *, file_digest: str) -> ParsedArtifact:
    """Advisory SQL object names only. Do not retain query text in signatures."""
    symbols: list[SymbolRecord] = []
    for line_no, stripped in outline_lines(source, sql=True):
        match = _SQL_CREATE.match(stripped)
        if match:
            name = "".join(match[2].split())
            symbols.append(
                _symbol(
                    name=name, kind=match[1].lower(), signature=match[0], line=line_no
                )
            )
    outline = "\n".join(
        f"{symbol.signature}  [{symbol.start_line}]" for symbol in symbols
    )
    return ParsedArtifact(
        artifact_key=artifact_key_for(file_digest, "sql"),
        file_digest=file_digest,
        language="sql",
        parser=SQL_PARSER,
        full_tokens=estimate_tokens(source),
        outline=outline,
        symbols=tuple(symbols),
        lexical=lexical_records(source),
    )


_OUTLINE_PARSERS = {
    "go": _go_outline,
    "rust": _rust_outline,
    "java": _java_outline,
    "sql": _sql_outline,
}


def parse_source(
    source: str | bytes,
    *,
    file_digest: str,
    language: str,
    range_provider: SourceRangeProvider | None = None,
    path: str | None = None,
) -> ParsedArtifact:
    grammar = source_grammar(path) or language if path is not None else language
    expected_parser = _signature_for_grammar(language, grammar, range_provider)
    expected = _artifact_key(file_digest, language, grammar, expected_parser)
    text = (
        source.decode("utf-8", errors="replace")
        if isinstance(source, bytes)
        else source
    )
    if language == "python":
        artifact = parse_python(source, file_digest=file_digest)
    elif language in _OUTLINE_PARSERS:
        artifact = _OUTLINE_PARSERS[language](text, file_digest=file_digest)
    else:
        artifact = _path_only(text, file_digest=file_digest, language=language)

    if (
        range_provider is not None
        and artifact.parse_error != UNQUALIFIED_SOURCE_ENCODING
    ):
        artifact = range_provider.enrich(artifact, source, grammar)
    if (
        language in ECMASCRIPT_GRAMMARS | {"python", "java", "sql"}
        and parser_signature(language, range_provider, path=path) != expected_parser
    ):
        artifact = replace(
            artifact,
            symbols=(),
            edges=(),
            outline="",
            parse_error="native-syntax-provider-changed",
        )
    unique_symbols = _unique_symbol_occurrences(artifact.symbols)
    if unique_symbols != artifact.symbols:
        artifact = replace(artifact, symbols=unique_symbols)
    if artifact.artifact_key != expected or artifact.parser != expected_parser:
        artifact = ParsedArtifact(
            artifact_key=expected,
            file_digest=artifact.file_digest,
            language=artifact.language,
            parser=expected_parser,
            full_tokens=artifact.full_tokens,
            outline=artifact.outline,
            symbols=artifact.symbols,
            edges=artifact.edges,
            lexical=artifact.lexical,
            parse_error=artifact.parse_error,
        )
    return artifact
