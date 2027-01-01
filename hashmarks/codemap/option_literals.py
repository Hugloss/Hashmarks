"""Lexical long-option spellings; never runtime argument ownership."""

from __future__ import annotations

import re

# The exact spelling is indexed as a narrowing hint, not an AST declaration.
# Refuse partial matches in longer words/options, including oversized names.
_LONG_OPTION = re.compile(r"(?<![\w-])--[A-Za-z][A-Za-z0-9_-]{0,127}(?![\w-])")


def option_boundary(char: str) -> bool:
    """A Unicode identifier continuation cannot end/start an exact option."""
    return not (char.isalnum() or char in "_-" or ("a" + char).isidentifier())


def long_option_spellings(text: str) -> tuple[str, ...]:
    if "--" not in text:
        return ()
    return tuple(
        dict.fromkeys(
            match.group()
            for match in _LONG_OPTION.finditer(text)
            if (match.start() == 0 or option_boundary(text[match.start() - 1]))
            and (match.end() == len(text) or option_boundary(text[match.end()]))
        )
    )


def is_long_option(value: str) -> bool:
    return _LONG_OPTION.fullmatch(value) is not None


PYTHON_OPTION_CALL_NAMES = frozenset({"add_argument", "option", "argument", "Option"})


def option_argument_spellings(value: str) -> tuple[str, ...]:
    """Accept an exact flag or a direct two-flag string such as Click's pair."""
    if is_long_option(value):
        return (value,)
    for separator in ("/", ";"):
        parts = tuple(value.split(separator))
        if len(parts) == 2 and all(is_long_option(part) for part in parts):
            return parts
    return ()


def option_query_anchors(query: str) -> tuple[str, ...]:
    """Recognize only a direct list of options, not a natural-language query."""
    parts = tuple(query.split())
    return parts if parts and all(is_long_option(part) for part in parts) else ()


def validate_option_witnesses(value: object) -> None:
    """Validate bounded positive disclosure; no omitted source is authenticated."""
    if not isinstance(value, dict):
        raise RuntimeError("invalid option witnesses shape")
    if (
        value.get("coverage") != "bounded-python-option-occurrences"
        or value.get("ownership_authority") is not False
        or value.get("negative_evidence_admissible") is not False
    ):
        raise RuntimeError("invalid option witnesses qualification")
    anchors, shown = value.get("anchors"), value.get("shown")
    if (
        not isinstance(anchors, list)
        or not 1 <= len(anchors) <= 2
        or any(
            not isinstance(anchor, str) or not is_long_option(anchor)
            for anchor in anchors
        )
        or not isinstance(shown, list)
        or len(shown) > 8
    ):
        raise RuntimeError("invalid option witnesses bounds")
    if len(set(anchors)) != len(anchors):
        raise RuntimeError("invalid duplicate option witnesses anchors")
    observed, omitted = (
        value.get("observed_boundary_matches"),
        value.get("omitted_observed_matches"),
    )
    if (
        type(observed) is not int
        or type(omitted) is not int
        or omitted < 0
        or observed != len(shown) + omitted
    ):
        raise RuntimeError("invalid option witnesses counts")
    for row in shown:
        _validate_option_witness_row(row, anchors)


def _validate_option_witness_row(row: object, anchors: list[str]) -> None:
    if not isinstance(row, dict) or row.get("literal") not in anchors:
        raise RuntimeError("invalid option witness anchor")
    if (
        not isinstance(row.get("path"), str)
        or type(row.get("line")) is not int
        or row["line"] < 1
        or type(row.get("column")) is not int
        or row["column"] < 1
    ):
        raise RuntimeError("invalid option witness location")
    if (
        row.get("path_role") not in ("non-test-path", "test-path")
        or type(row.get("quoted_spelling")) is not bool
        or not isinstance(row.get("member_revision"), str)
        or not isinstance(row.get("evidence_identity"), str)
        or not isinstance(row.get("context_excerpt"), list)
    ):
        raise RuntimeError("invalid option witness source qualification")
    if "option_call_context" in row:
        _validate_option_call_context(row["option_call_context"], str(row["literal"]))


def _validate_option_call_context(value: object, literal: str) -> None:
    keys = {
        "basis",
        "callee_name",
        "argument_index",
        "argument_value",
        "option_spellings",
        "argument_syntax_range",
        "runtime_binding",
    }
    if not isinstance(value, dict) or set(value) not in (
        keys,
        keys | {"direct_import_alias"},
    ):
        raise RuntimeError("invalid option call syntax context")
    callee = value["callee_name"]
    if (
        value["basis"] != "python-ast-direct-string-argument"
        or value["runtime_binding"] != "unestablished"
        or not isinstance(callee, str)
        or callee not in PYTHON_OPTION_CALL_NAMES
    ):
        raise RuntimeError("invalid option call syntax authority")
    if type(value["argument_index"]) is not int or value["argument_index"] < 0:
        raise RuntimeError("invalid option call syntax authority")
    argument = value["argument_value"]
    if not isinstance(argument, str):
        raise RuntimeError("invalid option call argument")
    spellings = option_argument_spellings(argument)
    if value["option_spellings"] != list(spellings) or literal not in spellings:
        raise RuntimeError("invalid option call argument spellings")
    _validate_option_syntax_range(value["argument_syntax_range"])
    if "direct_import_alias" in value:
        _validate_option_import_alias(value["direct_import_alias"], callee)


def _validate_option_import_alias(value: object, callee: str) -> None:
    if not isinstance(value, dict) or set(value) != {
        "local_spelling",
        "import_target",
        "basis",
    }:
        raise RuntimeError("invalid option import alias syntax")
    local, target = value["local_spelling"], value["import_target"]
    if (
        not isinstance(local, str)
        or not local.isidentifier()
        or not isinstance(target, str)
        or target.rsplit(".", 1)[-1] != callee
        or value["basis"] != "ordered-source-module-import-syntax"
    ):
        raise RuntimeError("invalid option import alias qualification")


def _validate_option_syntax_range(span: object) -> None:
    if not isinstance(span, dict) or set(span) != {
        "start_line",
        "start_utf8_byte_column",
        "end_line",
        "end_utf8_byte_column",
    }:
        raise RuntimeError("invalid option call syntax range")
    if any(type(n) is not int or n < 0 for n in span.values()):
        raise RuntimeError("invalid option call syntax coordinates")
    if span["start_line"] < 1 or (
        span["start_line"],
        span["start_utf8_byte_column"],
    ) >= (span["end_line"], span["end_utf8_byte_column"]):
        raise RuntimeError("invalid option call syntax span")
