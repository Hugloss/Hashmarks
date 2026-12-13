"""Short terminal view of a native navigation profile."""

from __future__ import annotations

import json
from typing import cast


def _safe(value: object) -> str:
    return json.dumps(str(value))[1:-1]


def _scope_rows(packet: dict[str, object]) -> list[str]:
    scope = cast("dict[str,object]", packet["scope"])
    excluded = cast("dict[str,int]", scope["excluded_files"])
    languages = cast("dict[str,dict[str,object]]", scope["languages"])
    rows = [
        f"Scope: {scope['admitted_files']}/{scope['indexed_files']} indexed files admitted"
    ]
    if scope["status"] != "observed":
        rows[0] += f" ({scope['status']})"
    if excluded:
        rows[0] += ". Excluded: " + ", ".join(
            f"{n} {_safe(k)}" for k, n in excluded.items()
        )
    for language, facts in languages.items():
        excluded_count = facts["syntax_excluded"]
        omitted = f", {excluded_count} syntax exclusions" if excluded_count else ""
        rows.append(
            f"{_safe(language)} ({facts['files']}{omitted}): declarations {facts['declarations']}, "
            f"calls {facts['calls']}, refs {facts['references']}, tests {facts['verifiers']}"
        )
    return rows


def _limits(target: dict[str, object]) -> list[str]:
    coverage = cast("dict[str, object]", target["coverage"])
    limits = []
    if coverage["call_limit_reached"]:
        limits.append("calls")
    if coverage["candidate_search_bounded"]:
        limits.append("candidates")
    if not coverage["caller_reference_bound_complete"]:
        limits.append("refs")
    return limits


def _row(target: dict[str, object]) -> str:
    dimensions = cast("dict[str, int]", target["dimensions"])
    coverage = cast("dict[str, object]", target["coverage"])
    limits = _limits(target)
    # Keep repository-controlled identifiers on one terminal-safe line.
    name = _safe(target["target"])
    file_lines = cast("dict[str,object]", target["file"])["lines"]
    return (
        f"{file_lines if file_lines is not None else '?':>7} {target['span_lines']:>6} {dimensions['context_lines']:>8} "
        f"{dimensions['file_count']:>6} {dimensions['symbol_count']:>8} "
        f"{dimensions['unresolved_call_count']:>10} "
        f"{dimensions['external_or_unindexed_call_count']:>8} "
        f"{dimensions['verifier_file_count']:>6} {target['exact_test_caller_files']:>6}  {name}"
        + (f"  [limited: {', '.join(limits)}]" if limits else "")
        + (
            f"  [{coverage['unresolved_caller_candidates']} unresolved callers]"
            if coverage["unresolved_caller_candidates"]
            else ""
        )
    )


def _location(site: dict[str, object], prefix: str) -> str:
    path = str(site["path"]).removeprefix(prefix)
    owner = f" in {site['owner']}" if site.get("owner") else ""
    role = f" ({site['kind']}{owner})" if "kind" in site else ""
    return _safe(f"{path}:{site['line']} {site['name']}{role}")


def _group_row(group: dict[str, object], prefix: str) -> str:
    sites = cast("list[dict[str,object]]", group["sites"])
    term = group.get("shared_terms") or group.get("key")
    title = f"{_safe(term)} " if term else ""
    syntax = f" ({_safe(group['syntax'])})" if "syntax" in group else ""
    count = f"{group['site_count']} sites"
    if len(sites) < cast("int", group["site_count"]):
        count = f"showing {len(sites)} of {count}"
    locations = ", ".join(_location(site, prefix) for site in sites)
    return f"  {title}{count}{syntax}  {locations}"


def _overlap_rows(packet: dict[str, object]) -> list[str]:
    if "overlap" not in packet:
        return []
    detail = cast("dict[str,object]", packet["overlap"])
    scanned = cast("list[str]", detail["scanned_path_range"])
    reasons = cast("dict[str,int]", detail["skip_reasons"])
    path = cast("dict[str,object]", packet["selection"])["path"]
    prefix = (
        f"{path}/" if path and path != "." and scanned and scanned[0] != path else ""
    )
    lines = [
        f"Overlap in {detail['files_observed']} files, {detail['files_skipped']} skipped"
        + (" (file limit reached)" if detail["more_files"] else "")
        + f", {detail['body_limit_count']} bodies over the limit"
    ]
    if scanned:
        lines.append("Scanned " + " .. ".join(_safe(p) for p in scanned))
    if reasons:
        lines.append(
            "Skipped: " + ", ".join(f"{n} {_safe(k)}" for k, n in reasons.items())
        )
    if prefix:
        lines.append(f"Locations relative to {_safe(prefix)}")
    omitted = bool(detail["more_files"])
    for key, label in (
        ("file_names", "Shared file names or terms"),
        ("symbol_names", "Shared symbol names or terms"),
        ("python_bodies", "Matching Python bodies"),
        ("python_defaults", "Repeated Python settings"),
    ):
        result = cast("dict[str,object]", detail[key])
        groups = cast("list[dict[str,object]]", result["groups"])
        lines.append(f"{label} (showing {len(groups)} of {result['observed_groups']})")
        lines.extend(_group_row(group, prefix) for group in groups)
        omitted |= len(groups) < cast("int", result["observed_groups"]) or any(
            len(cast("list[object]", g["sites"])) < cast("int", g["site_count"])
            for g in groups
        )
    if omitted:
        lines.append(
            "Partial overlap sample. Narrow --path or compare exact targets with --overlap."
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
                *_scope_rows(packet),
                *_overlap_rows(packet),
            ]
        )
    files = "file" if summary["file_count"] == 1 else "files"
    lines = "line" if summary["context_lines"] == 1 else "lines"
    hint = []
    if any(_limits(row) for row in rows):
        hint.append(
            "For a limited Target use structural-locality TARGET --max-depth 1 --call-limit 1024 --ref-limit 1024. Candidate limits still apply."
        )
    return "\n".join(
        [
            f"{selection['selected_count']} of {selection['eligible_count']} targets "
            f"({selection['basis']}, one hop, {freshness['state']})",
            *_scope_rows(packet),
            "FileLen   Span  Context  Files  Symbols Unresolved External  Tests Direct  Target",
            *(_row(row) for row in rows),
            f"Selected targets span {summary['context_lines']} distinct {lines} "
            f"in {summary['file_count']} {files} including resolved direct calls.",
            "External includes unindexed calls. Tests counts related files, Direct counts exact test caller files. Neither proves coverage.",
            *hint,
            *_overlap_rows(packet),
        ]
    )
