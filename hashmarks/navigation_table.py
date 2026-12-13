"""Short terminal view of a native navigation profile."""

from __future__ import annotations

import json
from typing import cast


def _row(target: dict[str, object]) -> str:
    dimensions = cast("dict[str, int]", target["dimensions"])
    coverage = cast("dict[str, object]", target["coverage"])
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
        f"{dimensions['unresolved_call_count']:>10} "
        f"{dimensions['external_or_unindexed_call_count']:>8} "
        f"{dimensions['verifier_file_count']:>6}  {name}"
        + (f"  [limited: {', '.join(limits)}]" if limits else "")
    )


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


def _coverage_rows(packet: dict[str, object]) -> list[str]:
    if "coverage" not in packet:
        return []
    coverage = cast("dict[str, object]", packet["coverage"])
    lines = [
        f"Coverage: {coverage['indexed_files']} source-visible indexed files "
        f"({coverage['scope']})."
    ]
    for language in cast("list[dict[str, object]]", coverage["languages"]):
        qualified = language["syntax_qualified_files"]
        syntax = (
            "syntax qualification not established"
            if qualified is None
            else f"{qualified} syntax-qualified"
        )
        name = json.dumps(language["language"])[1:-1]
        lines.append(
            f"  {name}: {language['indexed_files']} files; {syntax}; "
            f"{language['syntax_unavailable_files']} syntax unavailable; "
            f"{language['parse_error_files']} parse errors; "
            f"built-in calls: {language['builtin_call_extraction']}."
        )
    lines.append(
        "Index coverage does not establish complete call or test relationships."
    )
    return lines


def _overlap_continuation_rows(packet: dict[str, object]) -> list[str]:
    detail = cast("dict[str, object]", packet.get("overlap", {}))
    bounds = cast("dict[str, object]", packet["bounds"])
    lines = (
        ["Overlap continuation: only the requested family or site page is shown."]
        if "overlap_continuation" in bounds
        else []
    )
    for family in ("file_names", "symbol_names", "python_bodies", "python_defaults"):
        result = cast("dict[str, object]", detail.get(family, {}))
        groups = cast("list[dict[str, object]]", result.get("groups", []))
        if result.get("next_cursor") or any(
            group.get("next_sites_cursor") for group in groups
        ):
            lines.append(
                "More overlap groups or sites are available. Omit --table for cursors; "
                "pass --overlap-cursor with the same scope and --overlap."
            )
            break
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
                *_overlap_continuation_rows(packet),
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
            *_overlap_rows(packet),
            *_overlap_continuation_rows(packet),
        ]
    )
