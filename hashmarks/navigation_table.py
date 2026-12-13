"""Short terminal view of a native navigation profile."""

from __future__ import annotations

import json
from typing import cast


def _row(target: dict[str, object]) -> str:
    dimensions = cast("dict[str, int]", target["dimensions"])
    coverage = cast("dict[str, object]", target["coverage"])
    call_relations = cast(
        "dict[str, object]", coverage.get("indexed_call_relations", {})
    )
    calls_unavailable = bool(call_relations) and call_relations["state"] != "available"
    limits = []
    if coverage["call_limit_reached"]:
        limits.append("calls")
    if coverage["candidate_search_bounded"]:
        limits.append("candidates")
    if not coverage["caller_reference_bound_complete"]:
        limits.append("refs")
    # Keep repository-controlled identifiers on one terminal-safe line.
    name = json.dumps(target["target"])[1:-1]
    file_lines = cast("dict[str,object]", target["file"])["lines"]
    return (
        f"{file_lines if file_lines is not None else '?':>7} {target['span_lines']:>6} {dimensions['context_lines']:>8} "
        f"{dimensions['file_count']:>6} {dimensions['symbol_count']:>8} "
        f"{'?' if calls_unavailable else dimensions['unresolved_call_count']:>10} "
        f"{'?' if calls_unavailable else dimensions['external_or_unindexed_call_count']:>8} "
        f"{dimensions['verifier_file_count']:>6}  {name}"
        + (f"  [limited: {', '.join(limits)}]" if limits else "")
        + ("  [unavailable: indexed calls/callers]" if calls_unavailable else "")
    )


def _coverage_rows(packet: dict[str, object]) -> list[str]:
    coverage = cast("dict[str, object]", packet.get("coverage", {}))
    if not coverage:
        return []
    lines = [
        f"Indexed scope: {coverage['file_count']} source-visible files; "
        f"{coverage['files_with_parse_error']} excluded by parse errors or unavailable syntax."
    ]
    for group in cast("list[dict[str, object]]", coverage["groups"]):
        if group["reason"] is not None:
            label = json.dumps(f"{group['language']}: {group['reason']}")[1:-1]
            lines.append(f"  {group['file_count']} files: {label}")
    lines.append(
        "Coverage counts indexed files only; unindexed files are outside this scope."
    )
    return lines


def _overlap_rows(packet: dict[str, object]) -> list[str]:
    if "overlap" not in packet:
        return []
    detail = cast("dict[str,object]", packet["overlap"])
    lines = [
        f"Overlap in {detail['files_observed']} files, {detail['files_skipped']} skipped"
        + (" (file limit reached)" if detail["more_files"] else "")
        + f", {detail['body_limit_count']} bodies over the limit"
    ]
    for key, label in (
        ("file_names", "Shared file names or terms"),
        ("symbol_names", "Shared symbol names or terms"),
        ("python_bodies", "Matching Python bodies"),
        ("python_defaults", "Repeated Python settings"),
    ):
        result = cast("dict[str,object]", detail[key])
        groups = cast("list[dict[str,object]]", result["groups"])
        lines.append(f"{label} (showing {len(groups)} of {result['observed_groups']})")
        for group in groups:
            sites = cast("list[dict[str,object]]", group["sites"])
            locations = ", ".join(
                f"{site['path']}:{site['line']} {site['name']}" for site in sites
            )
            suffix = f" ({group['syntax']})" if "syntax" in group else ""
            lines.append(
                f"  {group['site_count']} sites{suffix}  " + json.dumps(locations)[1:-1]
            )
    return lines


def navigation_table(packet: dict[str, object]) -> str:
    """Summarize selected targets without adding a score or extrapolating totals."""
    selection = cast("dict[str, object]", packet["selection"])
    summary = cast("dict[str, int]", packet["summary"])
    freshness = cast("dict[str, object]", packet["freshness"])
    rows = cast("list[dict[str, object]]", packet["targets"])
    if not rows:
        return "\n".join(
            [
                "No eligible indexed functions or methods observed in this scope.",
                *_coverage_rows(packet),
                *_overlap_rows(packet),
            ]
        )
    files = "file" if summary["file_count"] == 1 else "files"
    lines = "line" if summary["context_lines"] == 1 else "lines"
    return "\n".join(
        [
            f"{selection['selected_count']} of {selection['eligible_count']} targets "
            f"({selection['basis']}, one hop, {freshness['state']})",
            *_coverage_rows(packet),
            "FileLen   Span  Context  Files  Symbols Unresolved External  Tests  Target",
            *(_row(row) for row in rows),
            f"Selected targets span {summary['context_lines']} distinct {lines} "
            f"in {summary['file_count']} {files} including resolved direct calls.",
            "External includes unindexed calls. The Tests column counts related files.",
            "? marks unavailable indexed call evidence. Zero related tests does not establish absence.",
            *_overlap_rows(packet),
        ]
    )
