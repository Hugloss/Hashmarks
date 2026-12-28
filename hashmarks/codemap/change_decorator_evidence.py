"""Direct, bounded Python decorator-to-declaration evidence for changed lines.

The canonical symbol range begins at the def/class line. Decorators precede
that range, so a changed decorator is not an indexed symbol overlap. This
request-local syntax observation preserves that distinction and never claims
route registration, runtime impact, or a relationship edge.
"""

from __future__ import annotations

import ast
from collections.abc import Mapping
from typing import Protocol

from hashmarks.python_ast_cache import parse_python_ast
from hashmarks.records import qualified_symbol_span

from .handler_input_syntax import handler_input_syntax
from .source_coordinates import indexed_line_count
from .static_python_interface_declarations import _handler_body_syntax

MAX_DECORATOR_SOURCE_BYTES = 262_144
MAX_DECORATOR_ASSOCIATIONS = 16
MAX_DECLARATION_POINT_CANDIDATES = 33


class _SymbolRangeStore(Protocol):
    def symbols_overlapping_lines(
        self, path: str, start_line: int, end_line: int, *, limit: int
    ) -> list[dict[str, object]]: ...


def _unresolved(reason: str) -> dict[str, object]:
    return {
        "state": "unresolved",
        "reason": reason,
        "coverage": "unknown",
        "associations": [],
        "negative_evidence_admissible": False,
    }


MAX_HANDLER_DECORATOR_CONTEXT = 6
MAX_DECORATOR_LITERAL_CHARS = 128
MAX_HANDLER_BODY_SITES_PER_KIND = 8
MAX_INDEXED_SIGNATURE_CHARS = 1024


def _literal_string(node: ast.expr | None) -> dict[str, object]:
    if node is None:
        return {"state": "not-supplied"}
    if not isinstance(node, ast.Constant) or type(node.value) is not str:
        return {"state": "dynamic-or-unsupported"}
    if len(node.value) > MAX_DECORATOR_LITERAL_CHARS:
        return {"state": "over-bound"}
    return {"state": "literal", "value": node.value}


def _keyword_string(call: ast.Call, key: str) -> dict[str, object]:
    matches = [keyword.value for keyword in call.keywords if keyword.arg == key]
    if len(matches) > 1:
        return {"state": "ambiguous-duplicate-syntax"}
    return _literal_string(matches[0] if matches else None)


def _callee_syntax(node: ast.expr) -> dict[str, object]:
    if isinstance(node, ast.Name):
        return {"state": "simple-name", "name_syntax": node.id}
    if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
        return {
            "state": "simple-member",
            "receiver_syntax": node.value.id,
            "member_syntax": node.attr,
        }
    return {"state": "dynamic-or-unsupported"}


def _direct_decorator_syntax(
    node: ast.expr, *, intersects_reported_span: bool
) -> dict[str, object]:
    call = node if isinstance(node, ast.Call) else None
    target = call.func if call is not None else node
    record: dict[str, object] = {
        "start_line": node.lineno,
        "end_line": node.end_lineno or node.lineno,
        "intersects_reported_span": intersects_reported_span,
        "form": "call" if call is not None else "bare",
        "callee_syntax": _callee_syntax(target),
    }
    if call is not None:
        record["arguments"] = {
            "first_positional_string": _literal_string(
                call.args[0] if call.args else None
            ),
            "path_keyword_string": _keyword_string(call, "path"),
            "name_keyword_string": _keyword_string(call, "name"),
            "has_argument_expansion": any(
                isinstance(arg, ast.Starred) for arg in call.args
            )
            or any(keyword.arg is None for keyword in call.keywords),
        }
    return record


def _decorator_context(
    decorators: list[ast.expr],
    span: Mapping[str, int],
    *,
    allow_source_syntax: bool,
) -> dict[str, object]:
    if not allow_source_syntax:
        return {
            "state": "source-visibility-required",
            "observations": [],
            "negative_evidence_admissible": False,
        }

    def intersects(node: ast.expr) -> bool:
        return (
            node.lineno <= span["end_line"]
            and (node.end_lineno or node.lineno) >= span["start_line"]
        )

    edited = [node for node in decorators if intersects(node)]
    adjacent = [node for node in decorators if not intersects(node)]
    retained = sorted(
        (edited + adjacent)[:MAX_HANDLER_DECORATOR_CONTEXT],
        key=lambda node: (node.lineno, node.col_offset),
    )
    return {
        "state": "bounded-current-python-ast-decorator-syntax",
        "authority": "direct-static-syntax-only",
        "runtime_registration": "not-asserted",
        "declaration_decorator_count": len(decorators),
        "retained_count": len(retained),
        "omitted_count": len(decorators) - len(retained),
        "observations": [
            _direct_decorator_syntax(node, intersects_reported_span=intersects(node))
            for node in retained
        ],
        "negative_evidence_admissible": False,
    }


def _handler_body_context(
    node: ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef,
    *,
    allow_source_syntax: bool,
) -> dict[str, object]:
    """Reuse the source provider's one direct handler-body syntax oracle."""
    if not allow_source_syntax:
        return {
            "state": "source-visibility-required",
            "coverage": "unknown",
            "negative_evidence_admissible": False,
        }
    if isinstance(node, ast.ClassDef):
        return {
            "state": "not-a-function-declaration",
            "coverage": "unknown",
            "negative_evidence_admissible": False,
        }
    try:
        observed = _handler_body_syntax(node)
        assert isinstance(observed, dict)
    except (ValueError, RecursionError):
        return {
            "state": "unresolved",
            "reason": "handler-body-syntax-over-bound-or-unavailable",
            "coverage": "unknown",
            "negative_evidence_admissible": False,
        }
    returns = observed["literal_dictionary_returns"]
    assert isinstance(returns, list)
    accesses = observed["literal_subscript_accesses"]
    assert isinstance(accesses, list)
    return {
        "state": "bounded-direct-handler-body-syntax",
        "authority": observed["authority"],
        "coverage": observed["coverage"],
        "runtime_response_shape": observed["runtime_response_shape"],
        "cross_artifact_correspondence": observed["cross_artifact_correspondence"],
        "declaration_syntax": (
            "async" if isinstance(node, ast.AsyncFunctionDef) else "sync"
        ),
        "return_sites_observed": len(returns),
        "return_sites_omitted": max(0, len(returns) - MAX_HANDLER_BODY_SITES_PER_KIND),
        "literal_dictionary_returns": returns[:MAX_HANDLER_BODY_SITES_PER_KIND],
        "subscript_sites_observed": len(accesses),
        "subscript_sites_omitted": max(
            0, len(accesses) - MAX_HANDLER_BODY_SITES_PER_KIND
        ),
        "literal_subscript_accesses": accesses[:MAX_HANDLER_BODY_SITES_PER_KIND],
        "negative_evidence_admissible": False,
    }


def _handler_input_context(
    node: ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef,
    *,
    allow_source_syntax: bool,
) -> dict[str, object]:
    """Reuse the explicit declaration provider's input syntax oracle."""
    if not allow_source_syntax:
        return {
            "state": "source-visibility-required",
            "coverage": "unknown",
            "negative_evidence_admissible": False,
        }
    if isinstance(node, ast.ClassDef):
        return {
            "state": "not-a-function-declaration",
            "coverage": "unknown",
            "negative_evidence_admissible": False,
        }
    try:
        return handler_input_syntax(node)
    except (ValueError, RecursionError):
        return {
            "state": "unresolved",
            "reason": "handler-input-syntax-over-bound-or-unavailable",
            "coverage": "unknown",
            "negative_evidence_admissible": False,
        }


def _indexed_signature(
    row: Mapping[str, object], *, allow_source_syntax: bool
) -> dict[str, object]:
    if not allow_source_syntax:
        return {"state": "source-visibility-required"}
    value = row.get("signature")
    if not isinstance(value, str):
        return {"state": "unavailable"}
    if len(value) > MAX_INDEXED_SIGNATURE_CHARS:
        return {"state": "over-bound"}
    return {"state": "indexed-declaration", "value": value}


def _decorator_hits(
    source: str,
    path: str,
    start_line: int,
    end_line: int,
    *,
    tree: ast.Module | None = None,
) -> list[
    tuple[
        int,
        str,
        list[dict[str, int]],
        ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef,
    ]
]:
    if tree is None:
        tree = parse_python_ast(source, filename=path)
    hits: list[
        tuple[
            int,
            str,
            list[dict[str, int]],
            ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef,
        ]
    ] = []
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            continue
        matched = [
            {
                "start_line": decorator.lineno,
                "end_line": decorator.end_lineno or decorator.lineno,
            }
            for decorator in node.decorator_list
            if decorator.lineno <= end_line
            and (decorator.end_lineno or decorator.lineno) >= start_line
        ]
        if matched:
            hits.append((node.lineno, node.name, matched, node))
    return sorted(hits, key=lambda row: (row[2][0]["start_line"], row[0], row[1]))


def _qualified_declaration(
    store: _SymbolRangeStore, path: str, line: int, name: str, line_count: int
) -> Mapping[str, object] | None:
    candidates = store.symbols_overlapping_lines(
        path, line, line, limit=MAX_DECLARATION_POINT_CANDIDATES
    )
    # Do not use a truncated set to establish uniqueness, even if one row
    # happens to match the syntax. A distinct symbol is not an exact owner.
    if len(candidates) >= MAX_DECLARATION_POINT_CANDIDATES:
        return None
    matches = [
        row
        for row in candidates
        if row["start_line"] == line
        and row["name"] == name
        and row["kind"] in {"function", "method", "class"}
    ]
    if len(matches) != 1:
        return None
    row = matches[0]
    if (
        qualified_symbol_span(row["start_line"], row["end_line"], line_count=line_count)
        is None
    ):
        return None
    return row


def observe_python_decorator_associations(
    store: _SymbolRangeStore,
    path: str,
    raw: bytes,
    span: Mapping[str, int],
    *,
    allow_source_syntax: bool = True,
    tree: ast.Module | None = None,
) -> dict[str, object] | None:
    """Associate edited decorators with *current* indexed declarations only.

    Returns None for non-Python files; callers separately establish revision,
    visibility and read-after-observation stability.
    """
    if not path.endswith(".py"):
        return None
    if len(raw) > MAX_DECORATOR_SOURCE_BYTES:
        return _unresolved("python-decorator-source-over-bound")
    if raw.count(b"\r") != raw.count(b"\r\n"):
        return _unresolved("physical-line-encoding-unqualified")
    try:
        hits = _decorator_hits(
            raw.decode("utf-8"),
            path,
            span["start_line"],
            span["end_line"],
            tree=tree,
        )
    except (SyntaxError, UnicodeDecodeError, ValueError, RecursionError):
        return _unresolved("python-decorator-syntax-unavailable")

    associations: list[dict[str, object]] = []
    unresolved = 0
    line_count = indexed_line_count(raw, line_basis="physical-lf")
    for declaration_line, name, decorators, declaration in hits[
        :MAX_DECORATOR_ASSOCIATIONS
    ]:
        row = _qualified_declaration(store, path, declaration_line, name, line_count)
        if row is None:
            unresolved += 1
            continue
        subject = f"{path}::{row['qualname']}"
        associations.append(
            {
                "subject": subject,
                "path": path,
                "name": row["name"],
                "qualname": row["qualname"],
                "kind": row["kind"],
                "declaration_line": declaration_line,
                "indexed_symbol_range": {
                    "start_line": row["start_line"],
                    "end_line": row["end_line"],
                },
                "overlapping_decorator_ranges": decorators,
                "decorator_context": _decorator_context(
                    declaration.decorator_list,
                    span,
                    allow_source_syntax=allow_source_syntax,
                ),
                "indexed_declaration_signature": _indexed_signature(
                    row, allow_source_syntax=allow_source_syntax
                ),
                "handler_body_context": _handler_body_context(
                    declaration, allow_source_syntax=allow_source_syntax
                ),
                "handler_input_context": _handler_input_context(
                    declaration, allow_source_syntax=allow_source_syntax
                ),
                "relationship_detail": {
                    "target": subject,
                    "result_mode": "relationships",
                },
                "basis": "direct-current-python-ast-decorator-and-indexed-declaration",
                "runtime_registration": "not-asserted",
                "semantic_impact": "not-asserted",
            }
        )
    return {
        "state": "bounded-python-decorator-syntax",
        "coverage": "observed-source-syntax-only",
        "matched_declaration_count": len(hits),
        "retained_count": len(associations),
        "unresolved_count": unresolved,
        "omitted_count": max(0, len(hits) - MAX_DECORATOR_ASSOCIATIONS),
        "association_limit": MAX_DECORATOR_ASSOCIATIONS,
        "associations": associations,
        "negative_evidence_admissible": False,
    }
