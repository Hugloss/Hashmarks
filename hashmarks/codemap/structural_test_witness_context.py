"""Bounded exact line context for an already observed oversized test declaration."""

from __future__ import annotations

from collections.abc import Mapping
from typing import cast

from .source_line_correspondence import source_context_excerpt, source_line_anchors


def _test_witness_context(
    raw: bytes, member: Mapping[str, object], definition: Mapping[str, object]
) -> dict[str, object]:
    """Reuse the canonical byte capture; never fetch another member or infer an assertion."""
    base: dict[str, object] = {
        "coverage": "bounded-exact-physical-line-context-not-complete-declaration",
        "negative_evidence_admissible": False,
        "execution_authority": False,
    }
    # Python AST line numbers include bare CR. Physical Source anchors split
    # only LF. Reject mismatches, including exact static caller witnesses.
    if raw.count(b"\r") != raw.count(b"\r\n"):
        return {
            **base,
            "state": "unavailable",
            "reason": "incompatible-witness-line-basis",
        }
    if b"\x00" in raw:
        return {**base, "state": "unavailable", "reason": "null-byte-text"}
    try:
        text = raw.decode("utf-8")
    except UnicodeError:
        return {**base, "state": "unavailable", "reason": "invalid-utf8"}
    line = cast("int", definition["witness_line"])
    first, last = cast("list[int]", definition["lines"])
    anchors, coverage = source_line_anchors(raw, requested=[line], member=member)
    if coverage != "complete":
        return {**base, "state": "unavailable", "reason": "line-unavailable-or-blank"}
    lines = text.split("\n")
    if text.endswith("\n"):
        lines.pop()
    excerpt = [
        row
        for row in source_context_excerpt(
            lines, line=line, column=1, literal_length=0, anchor_role="anchor"
        )
        if first <= cast("int", row["line"]) <= last
    ]
    return {
        **base,
        "state": "observed",
        "line_anchor": anchors[0],
        "context_excerpt": excerpt,
    }


def attach_test_witness_context(
    raw: bytes, member: Mapping[str, object], definition: dict[str, object]
) -> None:
    if definition.get("content_omitted") in ("source-token-bound", "source-byte-bound"):
        definition["witness_excerpt"] = _test_witness_context(raw, member, definition)
