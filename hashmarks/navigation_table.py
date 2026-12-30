"""Short terminal view of a native navigation profile."""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import cast

from .operation_contract import operation_schema


def _safe(value: object) -> str:
    return json.dumps(str(value))[1:-1]


def _language_row(facts: dict[str, object]) -> str:
    calls = facts["builtin_call_extraction"]
    if facts["declaration_basis"] == "configured-provider-index":
        relationship = "calls and refs unknown"
    elif calls == "python-ast":
        relationship = "bounded calls, refs and test associations"
    else:
        references = (
            "module-imports"
            if facts["declaration_basis"] == "native-syntax"
            else "unknown"
        )
        relationship = f"built-in calls: {_safe(calls)}, refs {references}, tests bounded-file-impact"
    parsed = facts["syntax_qualified_files"]
    count = facts["indexed_files"]
    if parsed is not None and parsed != count:
        count = f"{parsed}/{count} syntax qualified"
    return f"{_safe(facts['language'])} ({count}): declarations {_safe(facts['declaration_basis'])}, {relationship}"


def _scope_rows(packet: dict[str, object]) -> list[str]:
    scope = cast("dict[str,object]", packet.get("coverage"))
    if not scope:
        return ["Source/parser coverage was not reported."]
    excluded = cast("dict[str,int]", scope["excluded_files"])
    languages = cast("list[dict[str,object]]", scope["languages"])
    unit = "file" if scope["indexed_files"] == 1 else "files"
    rows = [
        f"Coverage: {scope['indexed_files']} source-visible indexed {unit}, {scope['admitted_files']} admitted"
    ]
    if scope["selection_state"] == "policy-denied":
        rows[0] += " (policy-denied)"
    if excluded:
        rows[0] += ". Excluded: " + ", ".join(
            f"{n} {_safe(k)}" for k, n in excluded.items()
        )
    rows.extend(_language_row(facts) for facts in languages)
    if "native-syntax-unavailable" in excluded:
        rows.append(
            "Native syntax unavailable. Python installs can use hashmarks[syntax]. Standalone builds need syntax support."
        )
    return rows


def _metric(value: int, analysis: object) -> str:
    return str(value) if value or analysis == "bounded-static" else "?"


def _limits(target: dict[str, object]) -> list[str]:
    coverage = cast("dict[str, object]", target["coverage"])
    limits = []
    if coverage["call_limit_reached"]:
        truncated = coverage.get("call_limit_truncated_rows")
        limits.append(
            f"calls ({truncated} truncated)"
            if type(truncated) is int and truncated > 0
            else "calls"
        )
    if coverage["candidate_search_bounded"]:
        limits.append("candidates")
    if not coverage["caller_reference_bound_complete"]:
        reasons = coverage.get("caller_reference_incomplete_reasons")
        label = "refs"
        if isinstance(reasons, list) and reasons:
            label += " (" + ", ".join(_safe(reason) for reason in reasons) + ")"
        limits.append(label)
    return limits


def _row(target: dict[str, object]) -> str:
    dimensions = cast("dict[str, int]", target["dimensions"])
    coverage = cast("dict[str, object]", target["coverage"])
    limits = _limits(target)
    analysis = coverage.get("call_analysis", "unknown")
    # Keep repository-controlled identifiers on one terminal-safe line.
    name = _safe(target["target"])
    file_lines = cast("dict[str,object]", target["file"])["lines"]
    return (
        f"{file_lines if file_lines is not None else '?':>7} {target['span_lines']:>6} {dimensions['context_lines']:>8} "
        f"{dimensions['file_count']:>6} {dimensions['symbol_count']:>8} "
        f"{_metric(dimensions['unresolved_call_count'], analysis):>10} "
        f"{_metric(dimensions['external_or_unindexed_call_count'], analysis):>8} "
        f"{dimensions['verifier_file_count']:>6} {_metric(cast('int', target.get('exact_test_caller_files', 0)), analysis):>6}  {name}"
        + (
            f"  [{_safe(target.get('language', '?'))} call analysis: {_safe(analysis)}]"
            if analysis != "bounded-static"
            else ""
        )
        + (f"  [limited: {', '.join(limits)}]" if limits else "")
        + (
            f"  [{coverage['unresolved_caller_candidates']} unresolved callers]"
            if coverage["unresolved_caller_candidates"]
            else ""
        )
    )


def _unresolved_rows(target: dict[str, object]) -> list[str]:
    """Display bounded navigation candidates without treating them as resolved."""
    coverage = cast("dict[str, object]", target["coverage"])
    sites = cast("list[dict[str, object]]", coverage.get("unresolved_call_sites", []))
    rows = []
    for site in sites:
        candidates = cast("list[str]", site["candidate_symbol_ids"])
        if not candidates:
            continue
        detail = (
            "decorated class may be replaced; identity not qualified"
            if site.get("binding_limitation")
            == "decorated-class-identity-not-qualified"
            else "identity not qualified"
        )
        names = ", ".join(_safe(candidate) for candidate in candidates[:3])
        if len(candidates) > 3:
            names += f" (+{len(candidates) - 3} more observed)"
        rows.append(
            f"  Unresolved {_safe(site['target_text'])} at "
            f"{_safe(site['path'])}:{_safe(site['line'])}: {detail}; "
            f"candidate only: {names}"
        )
    omitted = coverage.get("unresolved_call_sites_omitted", 0)
    if omitted:
        rows.append(f"  {omitted} further unresolved call sites omitted")
    return rows


def _site_name(site: dict[str, object]) -> str:
    if "qualname" in site:
        target = site.get("target")
        if isinstance(target, str):
            return _safe(target.partition("::")[2])
        return f"{_safe(site['qualname'])} (syntax only)"
    owner = f" in {site['owner']}" if site.get("owner") else ""
    role = f" ({site['kind']}{owner})" if "kind" in site else ""
    return _safe(f"{site['name']}{role}")


def _syntax_annotation(group: dict[str, object]) -> str:
    if "syntax" not in group:
        return ""
    facts = [_safe(group["syntax"])]
    if group.get("semantic_equivalence") == "not-established":
        facts.extend(
            (
                f"identifiers {_safe(group['identifier_spellings'])}",
                f"literals {_safe(group['literal_values'])}",
                "semantic equivalence not established",
            )
        )
    return " (" + "; ".join(facts) + ")"


def _locations(
    group: dict[str, object], sites: list[dict[str, object]], prefix: str
) -> str:
    paths = [_safe(str(site["path"]).removeprefix(prefix)) for site in sites]
    if group.get("kind") == "file":
        # A filename group always points at line 1 and uses the path's own stem.
        return ", ".join(paths)
    labels = [_site_name(site) for site in sites]
    positions = [
        f"{path}:{site['line']}" for path, site in zip(paths, sites, strict=True)
    ]
    if "key" in group and len(labels) > 1 and len(set(labels)) == 1:
        return f"{labels[0]} at " + ", ".join(positions)
    return ", ".join(
        f"{loc} {label}" for loc, label in zip(positions, labels, strict=True)
    )


def _group_row(group: dict[str, object], prefix: str) -> str:
    sites = cast("list[dict[str,object]]", group["sites"])
    title = ""
    if "shared_terms" in group:
        title = f"terms: {json.dumps(group['shared_terms'])} "
    elif "key" in group:
        title = f"key: {json.dumps(group['key'])} "
    syntax = _syntax_annotation(group)
    count = f"{group['site_count']} sites" if group["site_count"] != 1 else "1 site"
    if len(sites) < cast("int", group["site_count"]):
        count = f"showing {len(sites)} of {count}"
    more = (
        f" [more sites: {_safe(group['next_sites_cursor'])}]"
        if group.get("next_sites_cursor")
        else ""
    )
    locations = _locations(group, sites, prefix)
    return f"  {title}{count}{syntax}  {locations}{more}"


def _first_path_lines(detail: dict[str, object]) -> list[str]:
    lines = []
    for key, label in (
        ("first_unscanned_path", "First unscanned"),
        ("first_skipped_path", "First skipped"),
    ):
        value = detail.get(key)
        if isinstance(value, str):
            lines.append(f"{label}: {_safe(value)}")
    return lines


def _overlap_scope(
    detail: dict[str, object], selection: dict[str, object]
) -> tuple[list[str], str]:
    scanned = cast("list[str]", detail.get("scanned_path_range", []))
    reasons = cast("dict[str,int]", detail.get("skip_reasons", {}))
    path = selection.get("path")
    prefix = (
        f"{path}/" if path and path != "." and scanned and scanned[0] != path else ""
    )
    unscanned = detail.get("files_unscanned")
    lines = [
        f"Overlap in {detail['files_observed']} files, {detail['files_skipped']} skipped"
        + (
            f" (file limit reached: {unscanned} more files unscanned)"
            if detail["more_files"] and type(unscanned) is int and unscanned > 0
            else " (file limit reached)"
            if detail["more_files"]
            else ""
        )
        + f", {detail['body_limit_count']} exact bodies over the limit"
    ]
    lines.extend(_first_path_lines(detail))
    page_bounds = detail.get("bounds")
    if isinstance(page_bounds, dict) and page_bounds.get("preview") == "wide":
        lines.append(
            f"Wide preview: {page_bounds.get('groups_per_family', '?')} groups per family, "
            f"{page_bounds.get('sites_per_group', '?')} sites per group"
        )
    if scanned:
        lines.append("Scanned " + " .. ".join(_safe(p) for p in scanned))
    if reasons:
        lines.append(
            "Skipped: " + ", ".join(f"{n} {_safe(k)}" for k, n in reasons.items())
        )
    invalid_spans = detail.get("invalid_symbol_span_count")
    if type(invalid_spans) is int and invalid_spans > 0:
        lines.append(
            "1 indexed symbol location excluded due to an invalid line range."
            if invalid_spans == 1
            else f"{invalid_spans} indexed symbol locations excluded due to invalid line ranges."
        )
    excluded = cast("dict[str,int]", detail.get("body_shape_exclusions", {}))
    if excluded:
        lines.append(
            "Excluded from Python body shapes — "
            + ", ".join(f"{n} {_safe(k)}" for k, n in sorted(excluded.items()))
        )
    if prefix:
        lines.append(f"Locations relative to {_safe(prefix)}")
    return lines, prefix


def _overlap_family_rows(
    detail: dict[str, object], requested: dict[str, object], prefix: str
) -> list[str]:
    lines = []
    for key, label in (
        ("file_names", "Shared file names or terms"),
        ("symbol_names", "Shared symbol names or terms"),
        ("python_bodies", "Matching Python bodies"),
        ("python_defaults", "Repeated Python settings"),
        ("python_body_shapes", "Similar Python body syntax"),
    ):
        if key not in detail:
            continue
        if requested and requested["family"] != key:
            continue
        result = cast("dict[str,object]", detail[key])
        groups = cast("list[dict[str,object]]", result["groups"])
        lines.append(f"{label} (showing {len(groups)} of {result['observed_groups']})")
        lines.extend(_group_row(group, prefix) for group in groups)
        if result.get("next_cursor"):
            lines.append(f"  More groups: {_safe(result['next_cursor'])}")
    return lines


def _overlap_rows(packet: dict[str, object]) -> list[str]:
    if "overlap" not in packet:
        return []
    detail = cast("dict[str,object]", packet["overlap"])
    lines, prefix = _overlap_scope(
        detail, cast("dict[str,object]", packet["selection"])
    )
    bounds = cast("dict[str,object]", packet.get("bounds", {}))
    if "overlap_file_limit" in bounds:
        lines.append(
            f"Sample bound --overlap-file-limit {_safe(bounds['overlap_file_limit'])}"
        )
    if detail.get("negative_evidence_admissible") is False:
        lines.append("This sample cannot establish absence.")
    if detail.get("cursor_prefix"):
        lines.append(
            f"For --overlap-cursor append a suffix below to {_safe(detail['cursor_prefix'])}"
        )
    requested = cast(
        "dict[str,object]",
        bounds.get("overlap_continuation", {}),
    )
    if requested:
        lines.append(
            f"Continuation for {_safe(requested['family'])}, group offset {requested['group_offset']}, site offset {requested.get('site_offset', 0)}"
        )
    lines.extend(_overlap_family_rows(detail, requested, prefix))
    if detail["more_files"]:
        lines.append("Partial file sample. Continuations cover only the scanned files.")
    return lines


def _phase_times(phases: object) -> list[str]:
    return [
        f"  {_safe(name.replace('_', ' ')):<26} {seconds * 1000:10.2f}"
        for name, seconds in cast("dict[str, float]", phases).items()
    ]


def _artifact_rows(label: str, value: object) -> list[str]:
    if not value:
        return []
    reads = cast("dict[str, dict[str, int]]", value)
    return [
        f"  {label} artifacts ({mode})  {costs['hits']} hits  "
        f"{costs['payload_queries']} queries  {costs['payload_rows']} rows  "
        f"{costs['upgrades']} upgrades  {costs['decodes']} decodes  "
        f"{costs['lexical_records']} lexical records"
        for mode, costs in reads.items()
    ]


def _target_work_rows(
    value: object, title: str = "Target work (included, nested)"
) -> list[str]:
    work = cast("dict[str, dict[str, float]]", value)
    if not work:
        return []
    return [
        title,
        *(
            f"  {_safe(name.replace('_', ' ')):<26} {item['seconds'] * 1000:10.2f}  {item['calls']} calls"
            for name, item in work.items()
        ),
    ]


def _reconciliation_rows(value: object) -> list[str]:
    costs = cast("dict[str, float]", value)
    if not costs or not costs["checks"]:
        return []
    return [
        f"Member reconciliation (included)  {costs['checks']} checks  {costs['digests']} digests",
        f"  Admission {costs['admission_seconds'] * 1000:.2f} ms  "
        f"digest {costs['digest_seconds'] * 1000:.2f} ms  "
        f"artifact {costs['artifact_seconds'] * 1000:.2f} ms",
    ]


def _export_source_rows(value: object) -> list[str]:
    detail = cast("dict[str, float]", value)
    if not detail:
        return []
    return [
        f"  Source {detail['lookups']} lookups  {detail['path_reuses']} paths reused  "
        f"{detail['grammar_checks']} grammar checks  {detail['signature_builds']} signatures built",
        f"  Metadata {detail['metadata_seconds'] * 1000:.2f} ms  {detail['metadata_checks']} checks  "
        f"{detail['source_cache_hits']} source cache hits  {detail['forced_lookups']} forced lookups",
        f"  File reads {detail['read_seconds'] * 1000:.2f} ms  {detail['read_attempts']} attempts  "
        f"{detail['bytes_read']} bytes  {detail['unstable_reads']} unstable",
        f"  Parsing {detail['parse_seconds'] * 1000:.2f} ms  {detail['parse_misses']} misses  "
        f"{detail['tree_hits']} tree hits  {detail['snapshot_reuses']} snapshot reuses  "
        f"longest miss {detail['longest_parse_seconds'] * 1000:.2f} ms",
        f"  Other source work {detail['other_seconds'] * 1000:.2f} ms  "
        f"{detail['failures']} failed source lookups",
    ]


_PARSE_SIZE_BANDS = (
    "empty",
    "1_to_4096",
    "4097_to_16384",
    "16385_to_65536",
    "over_65536",
)


def _export_tree_rows(value: object) -> list[str]:
    use = cast("dict[str, object] | None", value)
    if not use:
        return []
    rows = [
        f"  Body analysis observed for {use['body_use']} of {use['tracked']} tracked export trees"
        f"  {use['untracked']} untracked",
        "  Input bytes          Bindings  Expr scope  Overlap  Re-exports  No body use seen  Untracked",
    ]
    sizes = cast("dict[str, dict[str, int]]", use["by_size"])
    for band in _PARSE_SIZE_BANDS:
        if band in sizes:
            counts = sizes[band]
            rows.append(
                f"  {band.replace('_', ' '):<16} {counts['call_bindings']:>11} {counts['expression_scope']:>11}"
                f" {counts['overlap']:>8} {counts['reexport_targets']:>11}"
                f" {counts['no_body_use_observed']:>17} {counts['untracked']:>10}"
            )
    return rows


def _volume_rows(title: str, value: object) -> list[str]:
    groups = cast("dict[str,dict[str,float]]", value or {})
    rows: list[str] = []
    if groups:
        rows.append(f"  {title}")
        for name in sorted(groups, key=lambda k: (-groups[k]["misses"], k)):
            row = groups[name]
            rows.append(
                f"    {_safe(name.replace('_', ' ')):<22} {row['misses']:>4} misses  {row['bytes']:>9} bytes  {row['seconds'] * 1000:>9.2f} ms"
            )
    return rows


def _large_group_rows(inputs: Mapping[str, object]) -> list[str]:
    groups = cast("dict[str,dict[str,int]]", inputs.get("large_groups") or {})
    if not groups:
        return []
    rows = ["  Receiver groups above four calls"]
    for key, row in groups.items():
        rows.append(
            f"    {_safe(key.replace('_', ' ')):<22} {row['groups']} groups  {row['calls']} calls  {row['owners']} owners  {row['bytes']} bytes"
        )
    rows.append(f"  Accepted calls in larger groups  {inputs.get('large_proofs', 0)}")
    return rows


def _receiver_rows(inputs: Mapping[str, object]) -> list[str]:
    rows = _volume_rows(
        "Full call-resolution misses by receiver", inputs.get("by_receiver")
    )
    rows.extend(
        _volume_rows(
            "Local binding misses by fallback reason",
            inputs.get("local_binding_fallbacks"),
        )
    )
    rows.extend(_large_group_rows(inputs))
    if groups := inputs.get("half_file_groups"):
        rows.append("  Spans over half the file  " + _frequent_counts(groups, 3))
        rows.append(
            f"  Local receiver proofs from separate spans  {inputs.get('disjoint_proofs', 0)}"
        )
    if inputs.get("group_proofs"):
        rows.append(
            f"  Local receiver proofs in multi-call groups  {inputs['group_proofs']}"
        )
    proofs = inputs.get("function_proofs")
    if proofs:
        later = cast("dict[str,int]", inputs.get("full_after_proof") or {})
        if later:
            limited = (
                " (tracking limited)" if inputs.get("proof_tracking_limited") else ""
            )
            rows.append(
                f"  Full parses after local proof  {later['misses']} misses  {later['bytes']} bytes{limited}"
            )
        rows.append(
            "  Local receiver proofs from function syntax  "
            + _frequent_counts(proofs, 2)
        )
    return rows


def _parse_origin_rows(parsing: Mapping[str, object]) -> list[str]:
    inputs = cast("dict[str,object]", parsing.get("inputs") or {})
    rows = _volume_rows("Parse misses by request", inputs.get("by_origin"))
    rows.extend(_volume_rows("Overlap parse misses", inputs.get("overlap_misses")))
    indexed = cast("dict[str, int]", inputs.get("overlap_indexed_only") or {})
    if indexed.get("files"):
        rows.append(
            f"  Overlap from index only  {indexed['files']} files  {indexed['bytes']} bytes"
        )
    rows.extend(_receiver_rows(inputs))
    if parsing.get("computed_receiver_proofs"):
        rows.append(
            f"  Computed receivers  Indexed scope checks  {parsing['computed_receiver_proofs']}"
        )
    return rows


def _parse_input_rows(value: object) -> list[str]:
    inputs = cast("dict[str, dict[str, object]]", value)
    if not inputs:
        return []
    rows = []
    for key, title in (
        ("total", "All parse inputs"),
        ("exports", "Export parse inputs"),
    ):
        summary = inputs.get(key)
        if not summary:
            continue
        repeats = cast("dict[str, float]", summary["repeated"])
        unknown = cast("dict[str, float]", summary["unclassified"])
        rows.extend(
            [
                f"{title}  {summary['misses']} misses  {summary['bytes']} bytes  "
                f"largest {summary['max_bytes']} bytes  {summary['failures']} failed",
                f"  {summary['first_misses']} first  {repeats['misses']} repeated "
                f"({repeats['bytes']} bytes, {repeats['seconds'] * 1000:.2f} ms)  "
                f"{unknown['misses']} unclassified",
            ]
        )
        sizes = cast("dict[str, dict[str, float]]", summary["by_size"])
        for band in _PARSE_SIZE_BANDS:
            if band in sizes:
                bucket = sizes[band]
                rows.append(
                    f"  {band.replace('_', ' '):<16} {bucket['misses']:>5} misses  "
                    f"{bucket['bytes']:>9} bytes  {bucket['seconds'] * 1000:>9.2f} ms"
                )
        rows.extend(_export_tree_rows(summary.get("tree_use")))
    return rows


def _python_cost_rows(read: dict[str, object]) -> list[str]:
    calls = cast("dict[str, float]", read.get("python_call_facts"))
    parsing = cast("dict[str, float]", read.get("python_parsing"))
    rows = []
    exports = cast("dict[str, float]", read.get("python_exports"))
    if exports and (exports["requests"] or exports["freshness_seconds"]):
        rows.extend(
            [
                f"Python exports (included)  {exports['requests']} binding requests  {exports['reuses']} reused  {exports['walks']} ordered walks",
                f"  Freshness {exports['freshness_seconds'] * 1000:.2f} ms  "
                f"source {exports['source_seconds'] * 1000:.2f} ms  "
                f"binding {exports['binding_seconds'] * 1000:.2f} ms",
            ]
        )
        rows.extend(_export_source_rows(exports.get("source_detail")))
        if (
            exports.get("source_filters")
            or exports.get("reexport_index_filters")
            or exports.get("reexport_scans")
            or exports.get("reexport_filters")
        ):
            rows.append(
                f"  Source filters  {exports['source_filters']} binding lookups skipped  "
                f"{exports['reexport_filters']} re-export scans skipped  "
                f"{exports['reexport_index_filters']} skipped by binding index  "
                f"{exports['reexport_scans']} re-export scans performed"
            )
    if calls and calls["requests"]:
        rows.extend(
            [
                f"Python call facts (included)  {calls['seconds'] * 1000:.2f} ms  "
                f"{calls['requests']} requests  {calls['builds']} builds",
                f"  Projection  {calls['projection_seconds'] * 1000:.2f} ms  "
                f"{calls['candidate_visits']} candidate visits",
            ]
        )
    if parsing and (parsing["hits"] or parsing["misses"]):
        rows.append(
            f"Python parsing (included)  {parsing['miss_seconds'] * 1000:.2f} ms on misses  "
            f"{parsing['hits']} tree hits ({parsing.get('snapshot_hits', 0)} from callers)  {parsing['misses']} misses  {parsing['streamed']} streamed"
        )
        by_phase = cast("dict[str, dict[str, float]] | None", parsing.get("by_phase"))
        if by_phase:
            for name, phase in by_phase.items():
                rows.append(
                    f"  {_safe(name.replace('_', ' ')):<26} "
                    f"{phase['miss_seconds'] * 1000:10.2f} ms on misses  "
                    f"{phase['hits']} tree hits ({phase.get('snapshot_hits', 0)} from callers)  {phase['misses']} misses  "
                    f"{phase['streamed']} streamed"
                )
        rows.extend(_parse_input_rows(parsing.get("inputs")))
    if parsing:
        rows.extend(_parse_origin_rows(parsing))
    return rows


def _generic_walk_rows(value: object) -> list[str]:
    counts = cast("dict[str, int]", value)
    if not counts:
        return []
    top = sorted(counts, key=lambda name: (-counts[name], name))[:5]
    return [
        "  Most frequent generic walks  "
        + "  ".join(f"{_safe(name)} {counts[name]}" for name in top)
    ]


def _visitor_write_rows(costs: dict[str, object]) -> list[str]:
    if not (
        costs.get("visitor_from_export")
        or costs.get("visitor_from_function")
        or costs.get("visitor_invalidated")
    ):
        return []
    return [
        f"  Visitor write reuse  {costs['visitor_from_export']} from exports  "
        f"{costs['visitor_from_function']} from function checks  "
        f"{costs['visitor_writes_saved']} writes  {costs['visitor_empty_reuses']} empty  "
        f"{costs['visitor_invalidated']} invalidated",
    ]


def _frequent_counts(value: object, limit: int) -> str:
    counts = cast("dict[str,int]", value)
    top = sorted(counts, key=lambda k: (-counts[k], k))[:limit]
    return ", ".join(f"{_safe(k)} {counts[k]}" for k in top)


def _entry_rows(label: str, value: object) -> list[str]:
    if not value:
        return []
    counts = cast("dict[str,object]", value)
    reasons = cast("dict[str,int]", counts["rescans_by_reason"])
    if "with_declarations" in counts:
        detail = (
            f"{counts['with_declarations']} with declarations  "
            f"{counts['with_nested_declarations']} with nested declarations  "
            f"{counts['with_global_writes']} with writes  {counts['global_bindings']} global bindings"
        )
    else:
        detail = f"{counts['named']} named"
    rows = [
        f"  {label}  {counts['visits']} visited  {detail}",
        f"    Entries  {counts['visitor_entries']} collected during visit  "
        f"{counts['supplied_entries']} supplied  {sum(reasons.values())} rescanned",
    ]
    if counts["visitor_entries"]:
        rows.append(
            f"    Visitor entries  {counts['visitor_writes']} writes  {counts['visitor_empty']} empty"
        )
    if reasons:
        rows.append(f"    Rescan reasons  {_frequent_counts(reasons, 6)}")
    return rows


def _annotation_rows(value: object) -> list[str]:
    if not value:
        return []
    groups = cast("dict[str,object]", value)
    return [
        row
        for kind in sorted(groups)
        for row in _entry_rows(f"Annotation only ({_safe(kind)})", groups[kind])
    ]


def _rescan_rows(costs: dict[str, object]) -> list[str]:
    rows = []
    if costs.get("comprehension_resumes"):
        rows.append(
            f"  Comprehensions  {costs['comprehension_resumes']} resumed enclosing write collection"
        )
    reasons = cast("dict[str,dict[str,object]]", costs.get("rescans_by_reason"))
    if not reasons:
        return rows
    total = cast(float, costs["rescan_seconds"])
    rows.append(
        f"  Lexical rescans  {costs['rescanned_entries']} entries  {total * 1000:.3f} ms (included)"
    )
    for name in sorted(reasons, key=lambda k: (-cast(int, reasons[k]["entries"]), k)):
        row = reasons[name]
        seconds = cast(float, row["seconds"])
        rows.append(
            f"    {_safe(name.replace('_', ' ')):<20} {row['entries']:>5} entries  {seconds * 1000:>8.3f} ms  {row['writes']} writes  {row['empty']} empty"
        )
        rows.append(
            f"      Scopes  {_frequent_counts(row['by_scope'], 4)}    Top entries  {_frequent_counts(row['by_entry_type'], 3)}"
        )
    return rows


def _line_index_rows(costs: dict[str, object]) -> list[str]:
    if not costs.get("line_indexes"):
        return []
    seconds = cast(float, costs["line_index_seconds"])
    return [
        f"Binding line indexes (outside scope time)  {costs['line_indexes']} built  {costs['line_bytes']} bytes  {costs['universal_indexes']} with CR  {seconds * 1000:.2f} ms"
    ]


def _scope_cost_rows(value: object) -> list[str]:
    costs = cast("dict[str, object]", value)
    if not costs or not costs["builds"]:
        return []
    seconds = cast(float, costs["seconds"])
    dispatch = (
        [
            f"  Visitor  {costs['handler_lookups']} handler lookups  {costs['generic_walks']} generic child walks"
        ]
        if "handler_lookups" in costs and "generic_walks" in costs
        else []
    )
    return [
        f"Python scopes (included)  {seconds * 1000:.2f} ms  "
        f"{costs['builds']} builds  {costs['bounded']} bounded  "
        f"{costs['nodes']} nodes  {costs['scopes']} scopes",
        *dispatch,
        *_line_index_rows(costs),
        *_visitor_write_rows(costs),
        *_entry_rows("Class globals", costs.get("class_globals")),
        *_entry_rows("Exception handlers", costs.get("exception_handlers")),
        *_annotation_rows(costs.get("annotation_only")),
        *_rescan_rows(costs),
        *_generic_walk_rows(costs.get("generic_walks_by_type")),
        f"  Body entries  {costs['reused_entries']} reused  {costs['rescanned_entries']} rescanned  "
        f"{costs.get('export_reuses', 0)} reused from exports  "
        f"{costs.get('function_reuses', 0)} reused from function checks",
    ]


def _fallback_rows(costs: dict[str, object]) -> list[str]:
    rows: list[str] = []
    if costs.get("function_fallback_entries") or costs.get(
        "function_fallback_overflow"
    ):
        rows.append(
            f"  Function fallback  Statements retained {costs['function_fallback_entries']}  "
            f"Over budget {costs['function_fallback_overflow']}"
        )
    if costs.get("export_order_entries") or costs.get("export_order_overflow"):
        rows.append(
            f"  Ordered exports  {costs['export_order_entries']} retained  "
            f"{costs['export_order_overflow']} over budget"
        )
    if costs.get("fallback_flags") or costs.get("fallback_flag_overflow"):
        rows.append(
            f"  Export fallback  Statements tracked {costs['fallback_flags']}  "
            f"Modules over budget {costs['fallback_flag_overflow']}"
        )
    return rows


def _binding_write_rows(value: object) -> list[str]:
    costs = cast("dict[str, object]", value)
    if not costs or not (
        costs["started"]
        or costs["ordered_queries"]
        or costs.get("ordered_reuses")
        or costs.get("receiver_lookups")
        or costs.get("module_summary_hits")
        or costs.get("function_prefix_hits")
    ):
        return []
    rows = [
        f"Binding entries  {costs['started']} started  {costs['repeated_entries']} repeated  "
        f"{costs['repeated_writes']} repeated writes  {costs['unclassified']} unclassified",
        f"  Ordered queries  {costs['ordered_queries']} walked  "
        f"{costs['repeated_queries']} repeated  {costs['unclassified_queries']} unclassified",
    ]
    groups = cast("dict[str, dict[str, int]]", costs.get("by_query", {}))
    for name, row in sorted(groups.items()):
        rows.append(
            f"    {name.replace('_', ' ')}  {row['walks']} walked  {row['repeated']} repeated  {row['reuses']} reused"
        )
    rows.extend(_fallback_rows(costs))
    if (
        costs.get("module_summary_entries")
        or costs.get("module_summary_hits")
        or costs.get("module_summary_overflow")
    ):
        rows.append(
            f"  Module writes  {costs['module_summary_entries']} statements published  "
            f"{costs['module_summary_hits']} reused  {costs['module_summary_overflow']} modules over budget"
        )
    if (
        costs.get("function_summaries")
        or costs.get("function_summary_overflow")
        or costs.get("function_early_exits")
    ):
        rows.append(
            f"  Function writes  {costs['function_summaries']} summaries  "
            f"{costs['function_summary_hits']} hits  {costs['function_summary_overflow']} over budget  "
            f"{costs['function_early_exits']} early exits"
        )
    if (
        costs.get("function_prefixes")
        or costs.get("function_prefix_hits")
        or costs.get("function_prefix_resumes")
        or costs.get("function_prefix_overflow")
    ):
        rows.append(
            f"  Function prefixes  {costs['function_prefixes']} retained  "
            f"{costs['function_prefix_hits']} positive hits  {costs['function_prefix_resumes']} resumed  "
            f"{costs['function_prefix_entries']} complete entries  {costs['function_prefix_overflow']} over budget"
        )
    if costs.get("receiver_lookups"):
        rows.append(
            f"  Receiver statements  {costs['receiver_statements']} visited  {costs['receiver_skipped']} skipped  "
            f"{costs['receiver_index_hits']} indexed lookups of {costs['receiver_lookups']}"
        )
    return rows


def _reuse_label(reused: object) -> str:
    if reused is None:
        return "off"
    return "revalidated" if reused else "measured"


def _symbol_query_rows(value: object) -> list[str]:
    reads = cast("dict[str,int]", value or {})
    batches = reads.get("store_visible_symbol_candidate_batches", 0)
    name_batches = reads.get("store_visible_symbol_name_batches", 0)
    singles = reads.get("store_visible_symbol_candidates", 0)
    if not (batches or name_batches or singles):
        return []
    owners = reads.get("store_visible_symbol_batched_owners", 0)
    global_names = reads.get("store_visible_symbol_global", 0)
    singleton = reads.get("store_visible_symbol_single_owner", 0)
    other = reads.get("store_visible_symbol_scoped", 0) - singleton
    return [
        f"Visible symbol candidates  {singles + batches + name_batches} statements  Single {singles}  Owner batches {batches}  Owners {owners}",
        f"  Single searches  Repository-wide {global_names}  Receiver owners {singleton}  Other scoped {other}",
        f"  Repository-wide batches  {name_batches} statements  {reads.get('store_visible_symbol_batched_names', 0)} names  {reads.get('store_visible_symbol_prefetched', 0)} consumed  {reads.get('store_visible_symbol_batch_bypass', 0)} bypassed",
    ]


def _symbol_sql_rows(value: object) -> list[str]:
    groups = cast("dict[str,dict[str,float]]", value or {})
    if not groups:
        return []
    rows = [
        "  Symbol SQLite time (included, ms)",
        f"    {'Query':<18} {'SQL':>5} {'Searches':>8} {'Rows':>6} {'Execute':>10} {'Fetch':>10} {'Total':>10}",
    ]
    for key, row in groups.items():
        rows.append(
            f"    {_safe(key.replace('_', ' ')):<18} {row['statements']:>5} {row['searches']:>8} {row['rows']:>6} "
            f"{row['execute_seconds'] * 1000:>10.3f} {row['fetch_seconds'] * 1000:>10.3f} {row['seconds'] * 1000:>10.3f}"
        )
    single = groups.get("owner_single", {})
    if single.get("groups"):
        rows.append(
            f"  Singleton owner searches  {single['groups']} caller groups  Largest {single['largest_group']}"
        )
    return rows


def _call_candidate_rows(value: object) -> list[str]:
    groups = cast("dict[str,dict[str,int]]", value or {})
    if not groups:
        return []
    return [
        "  Candidate searches by call",
        *(
            f"    {_safe(key.replace('_', ' ')):<23} {row['single']:>4} single  {row['prefetched']:>4} prefetched  {row['reuse']:>4} reused"
            for key, row in sorted(groups.items())
        ),
    ]


def _diagnostic_rows(value: object) -> list[str]:
    costs = cast("dict[str, object]", value)
    sync = cast("dict[str, object]", costs["sync"])
    batches = cast("dict[str, int]", sync["digest_batches"])
    observation = cast("dict[str, float]", costs["observation"])
    read = cast("dict[str, object]", costs["accepted_read"])
    source = cast("dict[str, float]", read["source_reads"])
    total = cast("float", costs["total_seconds"])
    sync_ms = cast("float", sync["seconds"]) * 1000
    return [
        f"Navigation diagnostics (ms)  Total {total * 1000:.2f}  Sync {sync_ms:.2f}  "
        f"Observation {observation['seconds'] * 1000:.2f}",
        f"Sync phases ({_safe(sync['cache_state'])} index)",
        *_phase_times(sync["phase_seconds"]),
        *_artifact_rows("Sync", sync.get("artifact_reads")),
        f"Digest batches  {batches['attempted']} attempted  {batches['failed']} failed  "
        f"{batches['fallback_files']} fallback files",
        f"Read attempts {observation['attempts']}  "
        f"Reconciliations {observation['reconciliations']}",
        f"Accepted read  Targets {_reuse_label(read['targets_reused'])}  "
        f"Overlap {_reuse_label(read['overlap_reused'])}",
        *_phase_times(read["phase_seconds"]),
        *_artifact_rows("Read", read.get("artifact_reads")),
        *_target_work_rows(read.get("target_work")),
        *_target_work_rows(read.get("overlap_work"), "Overlap work (included)"),
        *_reconciliation_rows(read.get("reconciliation")),
        *_symbol_query_rows(read.get("store_reads")),
        *_symbol_sql_rows(read.get("symbol_sql")),
        *_call_candidate_rows(read.get("call_candidates")),
        *_python_cost_rows(read),
        *_scope_cost_rows(read.get("python_scopes")),
        *_binding_write_rows(read.get("python_binding_writes")),
        f"Source reads (included)  {source['seconds'] * 1000:.2f} ms  "
        f"{source['hits']} reuse hits  {source['misses']} misses",
        f"Retained source  {source['retained_members']} members  "
        f"{source['retained_source_bytes']} bytes",
    ]


def navigation_table(packet: dict[str, object]) -> str:
    """Summarize selected targets without adding a score or extrapolating totals."""
    if packet.get("schema") == operation_schema("navigation_profile", "diagnostics"):
        profile = cast("dict[str, object]", packet["profile"])
        return "\n".join(
            [navigation_table(profile), "", *_diagnostic_rows(packet["diagnostics"])]
        )
    selection = cast("dict[str, object]", packet["selection"])
    summary = cast("dict[str, int]", packet["summary"])
    freshness = cast("dict[str, object]", packet["freshness"])
    rows = cast("list[dict[str, object]]", packet["targets"])
    if not rows:
        return "\n".join(
            [
                "No eligible indexed functions or methods observed in this scope.",
                *_scope_rows(packet),
                "An empty sample does not establish complete call or test relationships.",
                *_overlap_rows(packet),
            ]
        )
    files = "file" if summary["file_count"] == 1 else "files"
    lines = "line" if summary["context_lines"] == 1 else "lines"
    hint = []
    if any(_limits(row) for row in rows):
        hint.append(
            "For detail use structural-locality TARGET --max-depth 1 --call-limit 1024 --ref-limit 1024. "
            "These options raise only the call and reference row limits."
        )
    return "\n".join(
        [
            f"{selection['selected_count']} of {selection['eligible_count']} targets "
            f"({selection['basis']}, one hop, {freshness['state']})",
            *_scope_rows(packet),
            "FileLen   Span  Context  Files  Symbols Unresolved External  Tests Direct  Target",
            *(line for row in rows for line in [_row(row), *_unresolved_rows(row)]),
            f"Selected targets span {summary['context_lines']} distinct {lines} "
            f"in {summary['file_count']} {files} including resolved direct calls.",
            "External includes unindexed calls. Tests = related files, Direct = exact test caller files. Test association is incomplete. ? = unknown.",
            *hint,
            *_overlap_rows(packet),
        ]
    )
