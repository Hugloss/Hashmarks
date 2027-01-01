"""Small admitted physical source displays for already qualified external callers."""

from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, cast

from .source_line_correspondence import source_context_excerpt, source_line_anchors
from .source_member_reuse import source_member_once
from .structural_caller_preview import displayed_caller_lines

if TYPE_CHECKING:
    from .repository_source import RepositorySource

_MEMBER_LIMIT = 2
_LINE_LIMIT = 4
_MEMBER_BYTES = 131_072


def _call_lines(
    raw: bytes, metadata: Mapping[str, object], requested: list[int]
) -> dict[str, object]:
    if raw.count(b"\r") != raw.count(b"\r\n"):
        return {"state": "unavailable", "reason": "incompatible-witness-line-basis"}
    if b"\x00" in raw:
        return {"state": "unavailable", "reason": "null-byte-text"}
    try:
        text = raw.decode("utf-8")
    except UnicodeError:
        return {"state": "unavailable", "reason": "invalid-utf8"}
    anchors, _coverage = source_line_anchors(raw, requested=requested, member=metadata)
    lines = text.split("\n")
    if text.endswith("\n"):
        lines.pop()
    result = []
    for anchor in anchors:
        if anchor["state"] != "observed":
            continue
        row = next(
            row
            for row in source_context_excerpt(
                lines,
                line=cast("int", anchor["line"]),
                column=1,
                literal_length=0,
                anchor_role="anchor",
            )
            if row["role"] == "anchor"
        )
        result.append(
            {
                "line": row["line"],
                "text": row["text"],
                **({"truncated_right": True} if row["truncated_right"] else {}),
            }
        )
    if not result:
        return {"state": "unavailable", "reason": "observed-line-unavailable"}
    return {
        "member_revision": metadata["member_revision"],
        "lines": result,
        **(
            {"unavailable_line_count": len(requested) - len(result)}
            if len(result) != len(requested)
            else {}
        ),
    }


def _external_line_context(
    source: RepositorySource, row: Mapping[str, object], remaining: int
) -> tuple[dict[str, object], int]:
    path = str(row["path"])
    requested = [
        line for line in displayed_caller_lines(row) if type(line) is int and line > 0
    ]
    shown = requested[:remaining]
    observed_count = cast("int", row.get("observed_call_line_count", len(requested)))
    if not shown:
        return {"state": "unavailable", "reason": "no-observed-line"}, 0
    member, raw = source_member_once(source, path, max_bytes=_MEMBER_BYTES)
    if raw is None or member.get("index_state") != "indexed":
        return {
            "state": "unavailable",
            "reason": member.get("reason") or "indexed-member-unavailable",
        }, len(shown)
    context = _call_lines(raw, member, shown)
    lines = cast("list[object]", context.get("lines", []))
    return {
        **context,
        **(
            {"omitted_line_count": observed_count - len(lines)}
            if observed_count != len(lines)
            else {}
        ),
    }, len(shown)


def attach_external_caller_context(
    source: RepositorySource, group: dict[str, object], target_path: str
) -> None:
    """Preview at most two displayed external members and four observed lines."""
    shown = [dict(row) for row in cast("list[dict[str, object]]", group["shown"])]
    external = [row for row in shown if row["path"] != target_path]
    if not external:
        return
    # Keep the canonical observed caller rows immutable; this is a display.
    group["shown"] = shown
    selected: dict[str, dict[str, object]] = {}
    # More distinct observed lines are a useful edit-context priority; the
    # caller preview itself keeps native order and this is not a binding rank.
    for row in sorted(external, key=lambda item: -len(displayed_caller_lines(item))):
        selected.setdefault(str(row["path"]), row)
    remaining = _LINE_LIMIT
    chosen = list(selected.values())[:_MEMBER_LIMIT]
    for index, row in enumerate(chosen):
        reserve = len(chosen) - index - 1
        record, charged = _external_line_context(source, row, remaining - reserve)
        row["line_context"] = record
        remaining -= charged
    observed = len(external) + cast("int", group.get("omitted_from_other_files", 0))
    group["external_line_context"] = {
        "coverage": "bounded-admitted-physical-lines-not-complete-calls",
        "negative_evidence_admissible": False,
        "line_receipts_omitted": True,
        "observed_external_caller_rows": observed,
        "unshown_caller_rows": observed - len(chosen),
    }
