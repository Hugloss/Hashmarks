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
