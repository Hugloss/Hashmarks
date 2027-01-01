"""Bounded incoming structural evidence and independent lexical witnesses."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from pathlib import PurePosixPath
from typing import TYPE_CHECKING, Literal, cast

from hashmarks.freshness import CONTINUITY_EVIDENCE_NEEDED
from hashmarks.operation_contract import operation_schema

from .python_attribute_keys import PythonAttributeKeys, attribute_key_candidates
from .scoped_source_anchors import MAX_SCOPED_ANCHORS
from .structural_caller_context import attach_external_caller_context
from .structural_caller_preview import caller_preview, displayed_caller_lines
from .structural_caller_witnesses import grouped_caller_witnesses
from .structural_locality_measurement import LocalityReadReuse
from .structural_locality_model import locality_freshness, locality_identity

if TYPE_CHECKING:
    from .model import SyncResult
    from .structural_locality import RepositoryStructure
    from .structural_locality_model import LocalityNode

DEPENDENTS_MODES = ("dependents", "dependents-context", "dependents-witnesses")

_PATH_LIMIT = 12
_CANDIDATE_LIMIT = 256
_MEMBER_BYTES = 131_072
_TOTAL_BYTES = 524_288
_OCCURRENCE_LIMIT = 64
_DISPLAY_LIMIT = 4
_ALIAS_LIMIT = 7
_CALL_SITE_PATH_LIMIT = 4
_CALL_SITE_DISPLAY_LIMIT = 3


def _sample(rows: Sequence[object], limit: int = _DISPLAY_LIMIT) -> dict[str, object]:
    return {"shown": list(rows[:limit]), "omitted": max(0, len(rows) - limit)}


def _mention_context(
    row: Mapping[str, object],
    *,
    adjacent_call_line: bool = False,
    bind_revision: bool = False,
) -> dict[str, object]:
    raw = row.get("context_excerpt")
    if not isinstance(raw, list):
        return {}
    shown = [
        item
        for item in raw
        if isinstance(item, Mapping) and item.get("role") == "match"
    ]
    if bind_revision and row.get("split_alias_line"):
        shown = [
            item
            for item in raw
            if isinstance(item, Mapping)
            and item.get("line") in (cast("int", row["line"]) - 1, row["line"])
        ]
    elif adjacent_call_line and any(
        not item["truncated_right"] and str(item["text"]).rstrip().endswith("(")
        for item in shown
    ):
        shown.extend(
            item
            for item in raw
            if isinstance(item, Mapping)
            and item.get("line") == cast("int", row["line"]) + 1
        )
    if bind_revision:
        return {
            "line_context": {
                "member_revision": row["member_revision"],
                "lines": [
                    {
                        "line": item["line"],
                        "text": item["text"],
                        **(
                            {
                                "start_column": item["start_column"],
                                "truncated_left": True,
                            }
                            if item["truncated_left"]
                            else {}
                        ),
                        **(
                            {"truncated_right": True} if item["truncated_right"] else {}
                        ),
                    }
                    for item in shown
                ],
            }
        }
    return {"context_excerpt": shown, "context_rows_omitted": len(raw) - len(shown)}


def _mention_rows(
    occurrences: Sequence[Mapping[str, object]],
    node: LocalityNode,
    aliases: Mapping[str, set[str]],
    candidate_sites: set[tuple[object, object]],
    *,
    adjacent_context: bool = False,
) -> tuple[list[dict[str, object]], set[tuple[object, object, object]]]:
    confirmed = {
        (row["path"], line)
        for row in node["exact_callers"]
        for line in displayed_caller_lines(row)
    }
    declaration = (node["path"], node["lines"][0])
    # A module-level use may have no enclosing symbol, while each of
    # hundreds of simple assignments may have its own indexed binding.
    sampled = {
        (row["path"], row["line"], row["literal"])
        for row in occurrences
        if row.get("sampled_alias_line")
    }
    rows = []
    for row in occurrences:
        literal = str(row["literal"])
        if literal != node["name"] and str(row["path"]) not in aliases.get(
            literal, set()
        ):
            continue
        site = (row["path"], row["line"])
        # A confirmed caller and a separate literal may share a line. Keep
        # the lexical witness, with the overlap disclosed rather than filtered.
        relation = (
            "shares-confirmed-call-line"
            if site in confirmed
            else "shares-target-declaration-line"
            if site == declaration
            else "shares-indexed-call-candidate-line"
            if site in candidate_sites and row["occurrence_kind"] == "identifier"
            else "other-name-mention"
        )
        rows.append(
            {
                "path": row["path"],
                "line": row["line"],
                "column": row["column"],
                "kind": row["occurrence_kind"],
                "enclosing_symbol": row["enclosing_symbol"],
                **(
                    _mention_context(
                        row,
                        adjacent_call_line=adjacent_context
                        and relation == "shares-indexed-call-candidate-line",
                        bind_revision=adjacent_context,
                    )
                    if not adjacent_context
                    or relation
                    not in {
                        "shares-confirmed-call-line",
                        "shares-target-declaration-line",
                    }
                    else {}
                ),
                **(
                    {"location_relation": relation}
                    if relation != "other-name-mention"
                    else {}
                ),
                **(
                    {"source_spelling": row["source_spelling"]}
                    if relation == "shares-indexed-call-candidate-line"
                    and "source_spelling" in row
                    else {}
                ),
                **({"import_spelling": literal} if literal != node["name"] else {}),
            }
        )
    # A witness per observed lexical kind before filling the bounded display.
    # This is presentation order, not a binding or confidence ranking.
    rows.sort(
        key=lambda row: (
            "location_relation" in row,
            row.get("source_spelling") != "dotted-call-spelling",
            row["enclosing_symbol"] is None
            and (row["path"], row["line"], row.get("import_spelling")) not in sampled,
        )
    )
    first: dict[object, int] = {}
    kinds: dict[object, int] = {}
    paths: dict[object, int] = {}
    call_paths: dict[object, int] = {}
    for index, row in enumerate(rows):
        kinds.setdefault(row["kind"], index)
        if row.get("location_relation") == "shares-indexed-call-candidate-line":
            call_paths.setdefault(row["path"], index)
        if row["path"] != node["path"]:
            paths.setdefault(row["path"], index)
        first.setdefault((row["kind"], row.get("import_spelling")), index)
    independent_kinds = (
        [index for kind, index in kinds.items() if kind != "identifier"]
        if call_paths
        else []
    )
    return [
        rows[index]
        for index in dict.fromkeys(
            [
                *list(call_paths.values())[:_CALL_SITE_DISPLAY_LIMIT],
                *independent_kinds,
                *call_paths.values(),
                *kinds.values(),
                *first.values(),
                *paths.values(),
                *range(len(rows)),
            ]
        )
    ], sampled


def _alias_preview(
    rows: Sequence[dict[str, object]],
    limit: int,
    sampled: set[tuple[object, object, object]],
) -> tuple[Sequence[dict[str, object]], dict[str, list[int]]]:
    """Keep distinct arguments visible and offer physical anchors for overflow."""
    sites: dict[tuple[str, int], dict[str, object]] = {}
    for row in rows:
        key = (row["path"], row["line"], row.get("import_spelling"))
        if key in sampled and row["kind"] == "identifier":
            sites.setdefault((str(row["path"]), cast("int", row["line"])), row)
    preview = rows[:limit]
    # Only replace the repeated import in a single-spelling preview.
    # Preserve the ordinary diversity of paths, kinds and competing aliases.
    if (
        limit == _DISPLAY_LIMIT
        and len(sites) >= limit
        and len({(path, name) for path, _, name in sampled}) == 1
        and all(
            row["kind"] == "identifier"
            and row["path"] == rows[0]["path"]
            and "location_relation" not in row
            and row.get("import_spelling") in (None, rows[0].get("import_spelling"))
            for row in preview
        )
    ):
        # The sampler puts diverse examples first. Keep both ends even if
        # several syntax lines collapsed onto the same physical locator.
        choices = sorted(sites)
        interior = next(key for key in sites if key in choices[2:-1])
        preview = [sites[key] for key in (*choices[:2], interior, choices[-1])]
    for row in preview:
        sites.pop((str(row["path"]), cast("int", row["line"])), None)
    anchors: dict[str, list[int]] = {}
    for path, line in sorted(sites)[:MAX_SCOPED_ANCHORS]:
        anchors.setdefault(path, []).append(line)
    return preview, anchors


def _possible_sample(
    rows: Sequence[dict[str, object]],
    limit: int,
    sampled: set[tuple[object, object, object]],
) -> dict[str, object]:
    """One displayed source context per observed physical location."""
    preview, anchors = (
        _alias_preview(rows, limit, sampled) if sampled else (rows[:limit], {})
    )
    shown = []
    seen: set[tuple[object, object]] = set()
    for row in preview:
        site = (row["path"], row["line"])
        if "line_context" in row:
            if site in seen:
                row = {
                    key: value for key, value in row.items() if key != "line_context"
                }
            else:
                seen.add(site)
        shown.append(row)
    result: dict[str, object] = {"shown": shown, "omitted": max(0, len(rows) - limit)}
    if anchors:
        result["unshown_alias_locations"] = anchors
    represented = {
        row["path"]
        for row in shown
        if row.get("location_relation") == "shares-indexed-call-candidate-line"
    }
    hidden: dict[object, dict[str, object]] = {}
    for row in rows[limit:]:
        if (
            row.get("location_relation") == "shares-indexed-call-candidate-line"
            and row["path"] not in represented
        ):
            hidden.setdefault(
                row["path"],
                {
                    "path": row["path"],
                    "line": row["line"],
                    **(
                        {
                            "column": row["column"],
                            "source_spelling": row["source_spelling"],
                        }
                        if row.get("source_spelling") == "dotted-call-spelling"
                        else {}
                    ),
                },
            )
    if hidden:
        result["unshown_call_candidate_locations"] = list(hidden.values())
        result["unshown_call_candidate_location_basis"] = (
            "source name match on indexed candidate line; not binding proof"
        )
    return result


def _direct_alias_spellings(
    structure: RepositoryStructure,
    node: LocalityNode,
    paths: Sequence[str],
    ref_limit: int,
    refs: Sequence[Mapping[str, object]],
) -> tuple[dict[str, set[str]], list[str]]:
    """Reuse the existing import-identity owner; no inference about each use."""
    name = node["name"]
    if not node["path"].endswith(".py"):
        return {}, []
    reasons = {"alias-reference-limit"} if len(refs) > ref_limit else set()
    imports: dict[str, bool] = {}
    for ref in refs[:ref_limit]:
        path = str(ref["path"])
        if ref["kind"] == "import" and path in paths:
            imports[path] = imports.get(path, False) or bool(ref.get("source"))
    aliases: dict[str, set[str]] = {}
    for path, local in imports.items():
        names, gaps = structure.imports._python_reverse_import_aliases(
            path, name, (node["path"], node["qualname"]), include_local=local
        )
        reasons.update(gaps)
        for alias in names:
            if alias == name or not alias.isidentifier() or len(alias) > 256:
                continue
            if alias not in aliases and len(aliases) >= _ALIAS_LIMIT:
                reasons.add("alias-spelling-limit")
                continue
            aliases.setdefault(alias, set()).add(path)
    return aliases, sorted(reasons)


def _include_reexports(
    name: str,
    observed: Sequence[tuple[str, str]],
    paths: list[str],
    aliases: dict[str, set[str]],
    gaps: list[str],
) -> bool:
    """Add qualified file spellings in unused slots, preserving direct evidence."""
    clipped = False
    for path, alias in observed:
        if alias == name or not alias.isidentifier() or len(alias) > 256:
            continue
        if alias not in aliases and len(aliases) >= _ALIAS_LIMIT:
            if "alias-spelling-limit" not in gaps:
                gaps.append("alias-spelling-limit")
            continue
        if path not in paths:
            if len(paths) >= _PATH_LIMIT:
                clipped = True
                continue
            paths.append(path)
        aliases.setdefault(alias, set()).add(path)
    return clipped


def _member_call_sites(
    node: LocalityNode, refs: Sequence[Mapping[str, object]]
) -> tuple[list[str], set[tuple[object, object]]]:
    """Positive same-spelling index nominations, not qualified receiver bindings."""
    dotted = "." + node["name"]
    candidates = [
        row
        for row in refs
        if row["kind"] == "call"
        and row["evidence_visibility"] == "source"
        and row["path"] != node["path"]
        and str(row["target"]).endswith(dotted)
    ]
    paths = list(dict.fromkeys(str(row["path"]) for row in candidates))
    return paths, {(row["path"], row["line"]) for row in candidates}


def _method_nomination(
    node: LocalityNode,
    refs: Sequence[Mapping[str, object]],
    limit: int,
    *,
    expand: bool,
) -> tuple[list[str], set[tuple[object, object]], dict[str, object]]:
    """Count distinct paths only within the observed reference prefix."""
    if node["kind"] != "method" or any(
        row["path"] != node["path"] for row in node["exact_callers"]
    ):
        return [], set(), {}
    paths, sites = _member_call_sites(node, refs[:limit])
    cap = _CALL_SITE_PATH_LIMIT * (2 if expand else 1)
    selected = paths[:cap]
    coverage: dict[str, object] = {}
    if selected:
        coverage["indexed_call_candidate_path_count"] = len(selected)
    if len(paths) > cap:
        coverage["additional_indexed_call_candidate_paths"] = len(paths) - cap
        if not expand:
            coverage["expanded_result_mode"] = "dependents-context"
    if len(refs) > limit:
        coverage["indexed_call_candidate_tail_unknown"] = True
    return selected, {site for site in sites if site[0] in selected}, coverage


def _lexical_paths(
    structure: RepositoryStructure, name: str
) -> tuple[list[str] | None, bool, bool]:
    """None means unsupported. An empty list means no indexed candidates."""
    if not 2 <= len(name) <= 256 or not name.isidentifier():
        return None, False, False
    candidates = structure.store.lexical_candidates(
        [name], limit=_CANDIDATE_LIMIT + 1, source_only=True
    )
    paths = list(
        dict.fromkeys(str(row["path"]) for row in candidates[:_CANDIDATE_LIMIT])
    )
    diverse_nomination = len(candidates) > _CANDIDATE_LIMIT and len(paths) < _PATH_LIMIT
    if diverse_nomination:
        file_paths = [
            str(row["path"])
            for row in structure.store.lexical_file_candidates(
                [name], limit=_PATH_LIMIT + 1, source_only=True
            )
        ]
        diverse_nomination = file_paths != paths
        paths = file_paths
    bounded = len(candidates) > _CANDIDATE_LIMIT or len(paths) > _PATH_LIMIT
    return paths, bounded, diverse_nomination


def _source_coverage_reasons(observed: Mapping[str, object]) -> dict[str, object]:
    """Explain incomplete reads without forwarding paths or arbitrary diagnostics."""
    if observed["source_coverage"] == "complete":
        return {}
    public = {
        "source-size-bound",
        "scope-byte-budget-exhausted",
        "invalid-utf8",
        "null-byte-text",
        "member-not-present",
        "member-read-unstable-or-unavailable",
        "repository-evidence-denied",
    }
    members = cast("Sequence[Mapping[str, object]]", observed["member_observations"])
    reasons = {
        reason if (reason := str(row.get("reason"))) in public else "source-unavailable"
        for row in members
        if row["availability"] != "observed"
    }
    return {"source_coverage_reasons": sorted(reasons) or ["coverage-unknown"]}


def _preferred_candidate_lines(
    sites: set[tuple[object, object]],
) -> dict[str, frozenset[int]]:
    lines: dict[str, set[int]] = {}
    for path, line in sites:
        if type(line) is int and line > 0:
            lines.setdefault(str(path), set()).add(line)
    return {path: frozenset(values) for path, values in lines.items()}


def _include_key_paths(keys: PythonAttributeKeys | None, paths: list[str]) -> bool:
    """Only unused lexical slots may nominate more source-visible paths."""
    if keys is None:
        return False
    for path in keys.sites:
        if path not in paths:
            if len(paths) == _PATH_LIMIT:
                keys.bounded = True
                break
            paths.append(path)
            keys.additional.add(path)
    return keys.bounded


def bounded_possible_references(  # noqa: PLR0913 - explicit caller and source observation limits
    structure: RepositoryStructure,
    node: LocalityNode,
    ref_limit: int,
    *,
    display_limit: int = _DISPLAY_LIMIT,
    context_mode: Literal["none", "match", "call-line", "witnesses"] = "none",
    require_call_sites: bool = False,
    reexports: Sequence[tuple[str, str]] = (),
    attribute_keys: PythonAttributeKeys | None = None,
) -> dict[str, object]:
    """Nominate bounded indexed paths, then reuse the existing source observer."""
    name = node["name"]
    # The lexical index skips short tokens. Do not turn unsupported nomination
    # or unobserved files into a negative claim.
    paths, bounded, diverse_nomination = _lexical_paths(structure, name)
    if not paths:
        return (
            {}
            if require_call_sites
            else {
                "scope": "no-indexed-source-candidates"
                if paths is not None
                else "unsupported-name-nomination",
                "unobserved_match_count": "unknown",
                "shown": [],
                "omitted": 0,
            }
        )
    refs = (
        structure.reads.refs_many([name], limit_per_target=ref_limit + 1)[name]
        if node["path"].endswith(".py")
        else []
    )
    call_paths, sites, method_coverage = (
        _method_nomination(
            node, refs, ref_limit, expand=context_mode in {"call-line", "witnesses"}
        )
        if bounded
        else ([], set(), {})
    )
    if require_call_sites and not sites:
        return {}
    if context_mode == "witnesses" and bounded:
        paths.sort(
            key=lambda path: (
                PurePosixPath(path).suffix != PurePosixPath(node["path"]).suffix
            )
        )
    selected = list(dict.fromkeys([*call_paths, *paths]))[:_PATH_LIMIT]
    aliases, alias_gaps = _direct_alias_spellings(
        structure, node, selected, ref_limit, refs
    )
    if context_mode == "match":
        # Member previews scan direct aliases only. Disclose the extra
        # spelling without publishing its path or expanding the source read.
        if any(
            alias != name and path not in aliases.get(alias, ())
            for path, alias in reexports
        ):
            alias_gaps.append("reexport-spelling-not-searched")
            method_coverage.setdefault("expanded_result_mode", "dependents")
    elif reexports and _include_reexports(
        name, reexports, selected, aliases, alias_gaps
    ):
        bounded = True
        alias_gaps.append("alias-path-limit")
    bounded = _include_key_paths(attribute_keys, selected) or bounded
    observed = structure.source.scoped_literals(
        selected,
        [name, *aliases],
        limit=_OCCURRENCE_LIMIT,
        max_total_bytes=_TOTAL_BYTES,
        max_member_bytes=_MEMBER_BYTES,
        context_lines=1 if context_mode in {"match", "call-line"} else 0,
        reuse_member=context_mode in {"call-line", "witnesses"} or require_call_sites,
        balance_paths=True,
        preferred_lines=_preferred_candidate_lines(sites),
        # The alias sample is purely lexical. Keep indexed method line
        # priority intact and never add alias mentions to caller sites.
        alias_paths=aliases if not sites else None,
        attribute_keys=attribute_keys,
    )
    occurrences = cast("list[dict[str, object]]", observed["occurrences"])
    rows, sampled = _mention_rows(
        occurrences, node, aliases, sites, adjacent_context=context_mode == "call-line"
    )
    if require_call_sites and not any(
        row.get("location_relation") == "shares-indexed-call-candidate-line"
        for row in rows
    ):
        return {}
    return {
        "scope": "source-visible-indexed-name-and-getattr-candidates"
        if attribute_keys is not None and attribute_keys.additional
        else "source-visible-indexed-name-candidates",
        **(
            {"line_context_basis": "bounded literal context; not binding proof"}
            if context_mode == "call-line"
            and any("line_context" in row for row in rows[:display_limit])
            else {}
        ),
        "candidate_bound_reached": bounded,
        "candidate_path_count": len(selected),
        **(
            {"source_path_order": "same-suffix-candidates-first"}
            if context_mode == "witnesses" and bounded
            else {}
        ),
        **(
            {
                "candidate_path_nomination": "source-visible-file-matches-after-line-bound"
            }
            if diverse_nomination
            else {}
        ),
        **method_coverage,
        **_source_coverage_reasons(observed),
        **(
            {"unobserved_match_count": "unknown"}
            if bounded
            or alias_gaps
            or not node["caller_reference_bound_complete"]
            or observed["source_coverage"] != "complete"
            else {}
        ),
        "source_observation_identity": observed["observation_identity"],
        "source_coverage": observed["source_coverage"],
        **({"alias_gaps": sorted(alias_gaps)} if alias_gaps else {}),
        **(
            {"other_path_alias_occurrences": len(occurrences) - len(rows)}
            if len(occurrences) != len(rows)
            else {}
        ),
        "source_freshness": observed["freshness"],
        **(
            {"source_freshness_evidence_needed": CONTINUITY_EVIDENCE_NEEDED}
            if observed["freshness"] == "unknown"
            else {}
        ),
        "source_occurrences_not_examined": (
            cast("int", observed["observed_match_count"]) - len(occurrences)
        ),
        **_possible_sample(rows, display_limit, sampled),
    }


def _unresolved_rows(node: LocalityNode) -> list[dict[str, object]]:
    return [
        {
            **{key: row[key] for key in ("path", "line", "source", "target")},
            "candidate_search": row["candidate_search"],
            **(
                {"binding_limitation": row["binding_limitation"]}
                if "binding_limitation" in row
                else {}
            ),
        }
        for row in node["unresolved_caller_candidates"]
    ]


def structural_dependents(
    structure: RepositoryStructure,
    target: str,
    *,
    ref_limit: int,
    sync: SyncResult | None,
    result_mode: str = "dependents",
) -> dict[str, object]:
    """One exact declaration, bounded incoming calls, name mentions and test paths."""
    structure.reads.ready()
    target_row = structure._exact_locality_target(target)
    reexports: list[tuple[str, str]] = []
    node = structure._locality_node(
        target_row,
        navigation_depth=0,
        ref_limit=ref_limit,
        reuse=LocalityReadReuse(reexports=reexports),
    )
    verification = structure._locality_verification(node)
    paths = verification.paths()
    tests = [
        {"path": path, "basis": basis}
        for path, basis in zip(
            paths,
            verification.reasons(paths),
            strict=True,
        )
    ]
    tests.sort(key=lambda row: ("exact-caller" not in row["basis"], row["path"]))
    keys = (
        attribute_key_candidates(
            structure,
            node,
            ref_limit,
            context=result_mode == "dependents-context",
            limit=_DISPLAY_LIMIT,
        )
        if result_mode != "dependents-witnesses"
        else None
    )
    mentions = bounded_possible_references(
        structure,
        node,
        ref_limit,
        reexports=reexports,
        attribute_keys=keys,
        display_limit=_OCCURRENCE_LIMIT
        if result_mode == "dependents-witnesses"
        else _DISPLAY_LIMIT,
        context_mode=(
            "witnesses"
            if result_mode == "dependents-witnesses"
            else "call-line"
            if result_mode == "dependents-context"
            else "none"
        ),
    )
    exact_callers = caller_preview(
        node["exact_callers"], node["path"], limit=_DISPLAY_LIMIT
    )
    if result_mode == "dependents-context":
        attach_external_caller_context(structure.source, exact_callers, node["path"])
    result: dict[str, object] = {
        "schema": operation_schema("structural_locality", result_mode),
        "target": node["symbol_id"],
        "target_source_identity": node["symbol_source_identity"],
        "lines": node["lines"],
        "limits": {
            "indexed_call_candidates": ref_limit,
            "lexical_candidate_lines": _CANDIDATE_LIMIT,
            "lexical_candidate_paths": _PATH_LIMIT,
            "literal_occurrences": _OCCURRENCE_LIMIT,
            "direct_alias_spellings": _ALIAS_LIMIT,
            "source_bytes": _TOTAL_BYTES,
            "member_bytes": _MEMBER_BYTES,
            "per_group": _DISPLAY_LIMIT,
        },
        "coverage": "bounded-static-calls-and-literal-mentions-not-all-uses",
        "negative_evidence_admissible": False,
        "freshness": locality_freshness(
            structure.reads.generation_status_detail(), sync
        ),
        "indexed_call_candidate_bound_complete": node[
            "caller_reference_bound_complete"
        ],
        **(
            {
                "caller_bound_reasons": node.get(
                    "caller_reference_incomplete_reasons", []
                )
            }
            if node.get("caller_reference_incomplete_reasons")
            else {}
        ),
        "exact_callers": exact_callers,
        "unresolved_caller_candidates": caller_preview(
            _unresolved_rows(node), node["path"], limit=_DISPLAY_LIMIT
        ),
        "possible_references": mentions,
        **({"possible_attribute_keys": keys.group()} if keys and keys.shown else {}),
        "related_tests": _sample(tests),
        "test_basis": "exact-caller-or-file-impact; not sufficient test selection",
        "reference_basis": "literal matches (name or qualified import spelling), possibly substrings or unrelated uses; not calls or binding proof",
        "full_call_result_mode": "default",
    }
    if result_mode == "dependents-witnesses":
        result = grouped_caller_witnesses(
            structure.source,
            result,
            target_path=node["path"],
            exact=node["exact_callers"],
            unresolved=_unresolved_rows(node),
        )
    return {**result, "evidence_identity": locality_identity(result)}
