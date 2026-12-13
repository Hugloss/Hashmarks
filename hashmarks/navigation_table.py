"""Short terminal view of a native navigation profile."""

from __future__ import annotations

import json
from typing import cast


def _call_analysis_marker(coverage: dict[str, object]) -> str:
    analysis = cast("dict[str, object]", coverage.get("call_analysis", {}))
    availability = analysis.get("availability", "unknown")
    if availability == "observed":
        return ""
    label = f"call analysis: {availability}"
    if reason := analysis.get("reason"):
        label += f" ({reason})"
    return "  [" + json.dumps(label)[1:-1] + "]"


def _call_count(value: int, coverage: dict[str, object]) -> str:
    analysis = cast("dict[str, object]", coverage.get("call_analysis", {}))
    # Keep any positive observations; an unqualified zero cannot imply absence.
    return str(value) if value or analysis.get("availability") == "observed" else "?"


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
        f"{_call_count(dimensions['unresolved_call_count'], coverage):>10} "
        f"{_call_count(dimensions['external_or_unindexed_call_count'], coverage):>8} "
        f"{dimensions['verifier_file_count']:>6}  {name}"
        + (f"  [limited: {', '.join(limits)}]" if limits else "")
        + _call_analysis_marker(coverage)
    )


def _source_coverage_rows(packet: dict[str, object]) -> list[str]:
    if "source_coverage" not in packet:
        return ["Source/parser coverage was not reported by this producer."]
    coverage = cast("dict[str, object]", packet["source_coverage"])
    lines = [
        f"Scope has {coverage['source_visible_file_count']} source-visible indexed files; "
        f"{coverage['parser_excluded_file_count']} excluded by parser diagnostics."
    ]
    groups = cast("list[dict[str, object]]", coverage["parser_exclusions"])
    for group in groups:
        label = f"{group['language']}: {group['reason']}"
        lines.append(
            f"  {group['file_count']} files: "
            + json.dumps(label)[1:-1]
            + (" [reason truncated]" if group["reason_truncated"] else "")
        )
    if coverage["parser_exclusion_groups_omitted"]:
        lines.append(
            f"  {coverage['parser_exclusion_groups_omitted']} additional parser diagnostic groups omitted."
        )
    if any(group["reason"] == "native-syntax-unavailable" for group in groups):
        lines.append(
            "Native syntax is unavailable. Python-package installations can use "
            "the hashmarks[syntax] extra; standalone executables need a build with syntax support."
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
                *_source_coverage_rows(packet),
                "An empty selection does not establish that the scope has no callables.",
                *_overlap_rows(packet),
            ]
        )
    files = "file" if summary["file_count"] == 1 else "files"
    lines = "line" if summary["context_lines"] == 1 else "lines"
    return "\n".join(
        [
            f"{selection['selected_count']} of {selection['eligible_count']} targets "
            f"({selection['basis']}, one hop, {freshness['state']})",
            "FileLen   Span  Context  Files  Symbols Unresolved External  Tests  Target",
            *(_row(row) for row in rows),
            f"Selected targets span {summary['context_lines']} distinct {lines} "
            f"in {summary['file_count']} {files} including resolved direct calls.",
            "External includes unindexed calls. ? means call analysis is unavailable or unqualified.",
            "Call counts and context are bounded observations. The Tests column counts related files; "
            "test association is incomplete and zero does not establish that no tests exist.",
            *_source_coverage_rows(packet),
            *_overlap_rows(packet),
        ]
    )
