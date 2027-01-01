"""Small display views over native observations, without additional repository reads."""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Sequence
from copy import deepcopy
from typing import Any

from .codemap.option_literals import validate_option_witnesses
from .codemap.task_candidate_call_contract import validate_candidate_call_witnesses
from .codemap.task_evidence_contract import (
    decode_initial_collection,
    read_initial_projection,
    read_post_change_delta,
    read_task_evidence,
)
from .codemap.task_evidence_initial import decode_initial_packet, initial_field_context
from .codemap.verification_ownership import verification_qualification
from .evidence_presentation_task import (
    _task_owner_display_qualified,
    candidate_reference_samples,
    factor_record_qualifiers,
    task_local_ambiguity_witnesses,
    unresolved_edit_candidate,
)
from .evidence_presentation_text import encode_record
from .operation_contract import operation_schema, validate_operation_response

_DISPLAY_ROWS = 3
_FIELD_SYNTAX_BYTES = 512


def _locator(row: Mapping[str, object] | None) -> dict[str, object] | None:
    if not row:
        return None
    result = {"path": row.get("path")}
    symbol = row.get("qualname") or row.get("symbol") or row.get("name")
    if symbol:
        result["symbol"] = symbol
    if row.get("start_line") is not None:
        result["lines"] = [row["start_line"], row.get("end_line")]
    elif row.get("lines") is not None:
        result["lines"] = row["lines"]
    for key in (
        "test_symbol",
        "verification_test_symbol",
        "reference_strength",
        "reason",
        "estimated_tokens",
        "authority",
        "selection_basis",
    ):
        if row.get(key) is not None:
            result[key] = row[key]
    return result


def _sample(rows: list[Any]) -> dict[str, object]:
    return {"shown": rows[:_DISPLAY_ROWS], "omitted": max(0, len(rows) - _DISPLAY_ROWS)}


def _ownership_view(
    ownership: Mapping[str, Any], freshness: Mapping[str, Any]
) -> dict[str, object]:
    owner = _locator(ownership["owner"])
    ambiguity = ownership["ambiguity"]
    result: dict[str, object] = {
        "ownership": {
            "owner": owner,
            "status": ownership["status"],
            "basis": ownership["basis"],
            "proof_scope": ownership["proof_scope"],
            "proof_scope_complete": ownership["proof_scope_complete"],
            "display_qualified": _task_owner_display_qualified(
                ownership, owner and owner["path"], freshness
            ),
            "ambiguous": ambiguity["ambiguous"],
            "reason": ambiguity["reason"],
            **(
                {"reason_scope": "action-ambiguity"}
                if owner is None and not ambiguity["ambiguous"]
                else {}
            ),
        },
    }
    result.update(task_local_ambiguity_witnesses(ambiguity))
    if (owner is None or ambiguity["ambiguous"]) and (
        "structural_owners" in result or "verification_origins" in result
    ):
        result["structural_path_authority"] = (
            "navigation-only; not edit or test selection"
        )
    if candidate := unresolved_edit_candidate(ownership):
        result["unresolved_edit_candidate"] = candidate
    if owner is None or ambiguity["ambiguous"]:
        for key in ("candidates", "alternatives"):
            if rows := ambiguity[key]:
                result[key] = _sample([_locator(item) for item in rows])
    if ownership["next_read"]:
        result["next_read"] = _locator(ownership["next_read"])
    return result


def _retain_verification_qualification(
    selected: Mapping[str, Any] | None,
    locator: dict[str, object] | None,
    *,
    include_reference_names: bool = True,
) -> None:
    if selected is None or locator is None:
        return
    for key in (
        "edit_relationship",
        "verification_selection_authority",
        "negative_evidence_admissible",
    ):
        if key in selected:
            locator[key] = selected[key]
    if include_reference_names and selected.get("edit_relationship") == "unestablished":
        for key in ("reference_symbols", "indirect_reference_symbols"):
            if key in selected:
                locator[key] = _sample(selected[key])


def _candidate_reference_view(relevance: Mapping[str, Any]) -> dict[str, object]:
    """Expose bounded existing source-reference witnesses, not a verifier decision."""
    rows = relevance["candidates"]
    if "candidates_encoding" in relevance:
        rows = decode_initial_collection(rows, relevance["candidates_encoding"])
    shown: list[dict[str, object]] = []
    for index, sample in candidate_reference_samples(rows).items():
        row = rows[index]
        locator = _locator(row)
        assert locator is not None
        _retain_verification_qualification(row, locator, include_reference_names=False)
        locator["source_candidate_basis"] = sample
        shown.append(locator)
    return (
        {
            "candidate_reference_witnesses": shown,
            "candidate_rows_omitted": len(rows) - len(shown),
        }
        if shown
        else {}
    )


def _relevance_view(
    relevance: Mapping[str, Any],
    *,
    include_reference_flags: bool = False,
    include_references: bool = False,
    include_candidate_references: bool = False,
) -> dict[str, object]:
    selected = relevance["selected"]
    locator = _locator(selected)
    _retain_verification_qualification(selected, locator)
    if include_reference_flags and locator is not None:
        for key in ("direct_reference", "indirect_reference"):
            if key in selected:
                locator[key] = selected[key]
        if include_references:
            for key in (
                "reference_symbols",
                "indirect_reference_symbols",
                "indirect_via_paths",
            ):
                if key in selected:
                    locator[key] = _sample(selected[key])
    return {
        "selected": locator,
        **verification_qualification(relevance, compact=True),
        "candidate_rows_omitted": len(relevance["candidates"]),
        **(
            _candidate_reference_view(relevance) if include_candidate_references else {}
        ),
    }


def _unresolved_locators(data: Mapping[str, Any]) -> dict[str, object]:
    """Keep lexical alternatives separate from ownership and match the exact occurrence."""
    ownership = data["ownership"]
    candidate = _locator(ownership["candidate"])
    if ownership["owner"] is not None or not candidate:
        return {}
    extra: dict[str, object] = {}
    if not ownership["ambiguity"]["candidates"]:
        extra["candidates"] = _sample([candidate])
    for row in data["retrieval"]["results"]:
        scope = row.get("same_name_declarations")
        if not scope or _locator(row) != candidate:
            continue
        declarations = scope.get("declarations", [])
        if "declarations_encoding" in scope:
            declarations = decode_initial_collection(
                declarations, scope["declarations_encoding"]
            )
        extra["same_name_declarations"] = {
            "authority": scope.get("authority"),
            "ownership_authority": scope.get("ownership_authority"),
            "runtime_members": scope.get("runtime_members"),
            "producer_omitted": scope.get("omitted"),
            **_sample([_locator(item) for item in declarations]),
        }
        break
    return extra


def _field_syntax(value: Mapping[str, Any]) -> Mapping[str, Any]:
    """Keep the original syntax state when its detail exceeds the first look."""
    if len(encode_record(value).encode("utf-8")) <= _FIELD_SYNTAX_BYTES:
        return value
    return {"state": value.get("state"), "details_omitted": True}


def _field_locators(group: Mapping[str, Any]) -> list[dict[str, object]]:
    value = group["value"]
    return [
        {
            **group["scope"],
            "authority": value["authority"],
            "runtime_binding": value["runtime_binding"],
            "name": field["name"],
            "line": field["line"],
            "end_line": field["end_line"],
            "annotation": _field_syntax(field["annotation"]),
            "default": _field_syntax(field["default"]),
        }
        for field in value["fields"]
    ]


def _field_view(rows: Sequence[Mapping[str, Any]]) -> dict[str, object]:
    """Show explicitly matched syntax, never a fallback group or a runtime binding."""
    for index, row in enumerate(rows):
        context = row.get("field_declarations")
        if not isinstance(context, dict):
            continue
        selection = context.get("initial_field_selection", {})
        if context.get("state") != "unavailable" and not selection.get("matched"):
            continue
        disclosed = initial_field_context(context, index=index)
        summary = {
            key: disclosed[key]
            for key in (
                "scope",
                "state",
                "reason",
                "declaration_path",
                "selector",
                "coverage",
                "ownership_authority",
                "negative_evidence_admissible",
                "source_revision",
            )
            if key in disclosed
        }
        summary["requested_path"] = row["path"]
        if "groups" in disclosed:
            summary["selection_basis"] = selection.get("basis")
            summary["shown"] = [
                item for group in disclosed["groups"] for item in _field_locators(group)
            ]
            factor_record_qualifiers(
                summary,
                "shown",
                "shared",
                fields=frozenset(
                    {"authority", "runtime_binding", "annotation", "default"}
                ),
            )
            summary["omitted_groups"] = disclosed["omitted"]
            summary["omitted_fields"] = disclosed.get(
                "initial_field_projection", {}
            ).get("omitted_fields", 0)
        return {"field_declarations": summary}
    return {}


def task_first_look(packet: Mapping[str, Any]) -> dict[str, object]:
    """Project a v5 packet or its encoded initial disclosure. Never select an owner."""
    data: Mapping[str, Any]
    if packet.get("schema") == operation_schema("task_evidence", "initial"):
        data = read_initial_projection(decode_initial_packet(packet))
        identity = data["source_evidence_identity"]
    else:
        data = read_task_evidence(packet)
        identity = data["evidence_packet_identity"]
    return _task_first_look_data(data, identity)


def task_first_look_initial_projection(packet: Mapping[str, Any]) -> dict[str, object]:
    """Project the already-produced semantic initial view without an encode/decode."""
    data = read_initial_projection(packet)
    return _task_first_look_data(data, data["source_evidence_identity"])


def _task_first_look_data(data: Mapping[str, Any], identity: str) -> dict[str, object]:
    bounds = data["retrieval"]["bounds"]
    direct_calls = data["retrieval"].get("candidate_call_witnesses")
    return deepcopy(
        {
            "source_evidence_identity": identity,
            "freshness": data["freshness"],
            **_ownership_view(data["ownership"], data["freshness"]),
            **_unresolved_locators(data),
            **_field_view(data["retrieval"]["results"]),
            "verification_relevance": _relevance_view(
                data["verification"]["relevance"],
                include_candidate_references=data["ownership"]["owner"] is None,
            ),
            **(
                {"candidate_call_witnesses": _brief_candidate_calls(direct_calls)}
                if direct_calls
                else {}
            ),
            "retrieval": {
                "completeness": bounds["canonical_completeness"],
                "truncation": bounds["canonical_truncation"],
            },
            "coverage": "locators-only",
            "negative_evidence_admissible": False,
        }
    )


_BRIEF_DETAIL_BYTES = 768
_BRIEF_SOURCE_BYTES = 2048
_BRIEF_OPTION_BYTES = 3584  # retain two source/test pairs with syntax context
_BRIEF_CANDIDATE_CALL_BYTES = 1536


def _brief_bounded_detail(
    value: Mapping[str, Any], byte_limit: int = _BRIEF_DETAIL_BYTES
) -> dict[str, object]:
    """Never clip an argv or admitted source body into a different fact."""
    if len(encode_record(value).encode("utf-8")) <= byte_limit:
        return deepcopy(dict(value))
    return {"details_omitted": True, "byte_limit": byte_limit}


def _brief_candidate_calls(group: Mapping[str, Any]) -> dict[str, object]:
    """Keep the first complete qualified locator if both do not fit."""
    for count in range(len(group["shown"]), 0, -1):
        projected = {
            **group,
            "shown": group["shown"][:count],
            "omitted_qualified_call_rows": group["observed_qualified_call_rows"]
            - count,
        }
        if len(encode_record(projected).encode("utf-8")) <= _BRIEF_CANDIDATE_CALL_BYTES:
            return deepcopy(projected)
    return {"details_omitted": True, "byte_limit": _BRIEF_CANDIDATE_CALL_BYTES}


def validate_brief_details(value: object) -> None:
    """Check the bounded descriptive groups, not the omitted native packet."""
    validators = {
        "verification_plan": _validate_brief_plan,
        "source_observation": _validate_brief_source,
        "verification_candidates": _validate_brief_candidates,
        "retrieval_candidates": _validate_brief_retrieval_candidates,
        "option_witnesses": validate_option_witnesses,
        "candidate_call_witnesses": validate_candidate_call_witnesses,
    }
    if not isinstance(value, dict) or not value.keys() <= validators.keys():
        raise RuntimeError("agent brief details shape drift")
    for key, detail in value.items():
        byte_limit = {
            "source_observation": _BRIEF_SOURCE_BYTES,
            "option_witnesses": _BRIEF_OPTION_BYTES,
            "candidate_call_witnesses": _BRIEF_CANDIDATE_CALL_BYTES,
        }.get(key, _BRIEF_DETAIL_BYTES)
        if (
            not isinstance(detail, dict)
            or len(encode_record(detail).encode("utf-8")) > byte_limit
        ):
            raise RuntimeError("agent brief details bound drift")
        if detail.get("details_omitted") is True:
            if detail != {"details_omitted": True, "byte_limit": byte_limit}:
                raise RuntimeError("agent brief omitted detail drift")
            continue
        validators[key](detail)


def _validate_brief_source(detail: Mapping[str, object]) -> None:
    if type(detail.get("display_qualified")) is not bool or not isinstance(
        detail.get("source_evidence"), dict
    ):
        raise RuntimeError("agent brief source qualification drift")


def _validate_brief_candidates(detail: Mapping[str, object]) -> None:
    omitted = detail.get("omitted_candidate_rows")
    if (
        detail.get("negative_evidence_admissible") is not False
        or detail.get("coverage") != "bounded-positive-alternate-reference-witnesses"
        or not isinstance(detail.get("shown"), list)
        or type(omitted) is not int
        or omitted < 0
    ):
        raise RuntimeError("agent brief candidate qualification drift")


def _validate_brief_retrieval_candidates(detail: Mapping[str, object]) -> None:
    shown, observed, omitted = (
        detail.get("shown"),
        detail.get("observed_candidate_rows"),
        detail.get("omitted_candidate_rows"),
    )
    if (
        detail.get("coverage") != "bounded-positive-retrieval-locators"
        or detail.get("ownership_authority") is not False
        or detail.get("negative_evidence_admissible") is not False
    ):
        raise RuntimeError("agent brief retrieval qualification drift")
    if (
        not isinstance(shown, list)
        or len(shown) > _DISPLAY_ROWS
        or type(observed) is not int
        or type(omitted) is not int
    ):
        raise RuntimeError("agent brief retrieval locator bound drift")
    if omitted < 0 or observed != len(shown) + omitted:
        raise RuntimeError("agent brief retrieval count drift")
    for row in shown:
        if (
            not isinstance(row, dict)
            or not isinstance(row.get("path"), str)
            or not row["path"]
            or not isinstance(row.get("basis"), str)
        ):
            raise RuntimeError("agent brief retrieval locator drift")


def _validate_brief_plan(detail: Mapping[str, object]) -> None:
    plan = detail.get("plan")
    if (
        not isinstance(plan, dict)
        or type(plan.get("available")) is not bool
        or type(detail.get("selection_authority")) is not bool
        or not isinstance(detail.get("authority"), str)
    ):
        raise RuntimeError("agent brief verification qualification drift")
    if (
        plan.get("execution_authority", "external") != "external"
        or plan.get("command_intent_authority", "advisory-only") != "advisory-only"
    ):
        raise RuntimeError("agent brief verification authority drift")


def _brief_ownership_source(
    ownership: Mapping[str, Any],
    freshness: Mapping[str, Any],
) -> dict[str, object] | None:
    source = ownership.get("source_evidence")
    if not isinstance(source, Mapping):
        return None
    owner = _locator(ownership["owner"])
    budget = ownership["source_budget"]
    metadata = {k: v for k, v in source.items() if k != "content"}
    result = {
        "owner": owner,
        "display_qualified": _task_owner_display_qualified(
            ownership, owner and owner["path"], freshness
        ),
        "source_budget": budget,
        "source_evidence": metadata,
    }
    # Expose only an already admitted complete range under the small display
    # cap. Unknown continuity stays unknown; this is not edit authorization.
    if (
        isinstance(source.get("content"), str)
        and isinstance(budget, Mapping)
        and budget.get("complete") is True
        and len(encode_record({**result, "source_evidence": source}).encode("utf-8"))
        <= _BRIEF_SOURCE_BYTES
    ):
        result["source_evidence"] = dict(source)
    elif "content" in source:
        result["content_omitted"] = True
    return _brief_bounded_detail(result, _BRIEF_SOURCE_BYTES)


def _brief_verification_plan(verification: Mapping[str, Any]) -> dict[str, object]:
    return _brief_bounded_detail(
        {
            "authority": verification["authority"],
            "selection_authority": (
                verification["relevance"]["selected"].get(
                    "verification_selection_authority", False
                )
                if isinstance(verification["relevance"]["selected"], Mapping)
                else False
            ),
            "plan": verification["plan"],
        }
    )


def _brief_alternate_verifiers(
    verification: Mapping[str, Any],
) -> dict[str, object] | None:
    relevance = verification["relevance"]
    selected = relevance["selected"]
    alternatives = [
        row
        for row in relevance["candidates"]
        if selected is None
        or (row["path"], row.get("test_symbol"))
        != (selected["path"], selected.get("test_symbol"))
    ]
    witnesses = _candidate_reference_view({"candidates": alternatives})
    shown = witnesses.get("candidate_reference_witnesses")
    if not isinstance(shown, list) or not shown:
        return None
    # Retain the producer's positive witness order and exact omission count.
    for count in range(len(shown), 0, -1):
        group = {
            "coverage": "bounded-positive-alternate-reference-witnesses",
            "negative_evidence_admissible": False,
            "shown": shown[:count],
            "omitted_candidate_rows": len(alternatives) - count,
        }
        if len(encode_record(group).encode("utf-8")) <= _BRIEF_DETAIL_BYTES:
            return deepcopy(group)
    return {"details_omitted": True, "byte_limit": _BRIEF_DETAIL_BYTES}


def _brief_retrieval_candidates(
    retrieval: Mapping[str, Any],
) -> dict[str, object]:
    """Retain the producer's positive locator order when no owner resolved."""
    rows = retrieval["results"]
    locators = []
    for row in rows[:_DISPLAY_ROWS]:
        locator = _locator(row)
        assert locator is not None
        locator["basis"] = row.get("supplement", "canonical-retrieval")
        for key in ("roles", "evidence_visibility"):
            if key in row:
                locator[key] = row[key]
        locators.append(locator)
    # Omit whole locators rather than clip paths, symbols or qualification.
    for count in range(len(locators), -1, -1):
        group = {
            "coverage": "bounded-positive-retrieval-locators",
            "ownership_authority": False,
            "negative_evidence_admissible": False,
            "shown": locators[:count],
            "observed_candidate_rows": len(rows),
            "omitted_candidate_rows": len(rows) - count,
        }
        if len(encode_record(group).encode("utf-8")) <= _BRIEF_DETAIL_BYTES:
            return deepcopy(group)
    raise RuntimeError("agent brief empty retrieval group exceeds its bound")


def _option_witness_without_excerpt(row: Mapping[str, Any]) -> dict[str, object]:
    return {
        **row,
        "context_rows_omitted": row["context_rows_omitted"]
        + len(row["context_excerpt"]),
        "context_excerpt": [],
    }


def _brief_option_witnesses(group: Mapping[str, Any]) -> dict[str, object]:
    shown = group["shown"]
    # Preserve the first source/test locators together before sacrificing a
    # whole witness to display size. Excerpt omission remains explicit.
    primary = min(len(shown), 2 * len(group["anchors"]))
    byte_limit = (
        _BRIEF_SOURCE_BYTES if len(group["anchors"]) == 1 else _BRIEF_OPTION_BYTES
    )
    candidates = [shown[:primary]]
    for retained_excerpts in range(primary - 1, -1, -1):
        candidates.append(
            [
                row
                if index < retained_excerpts
                else _option_witness_without_excerpt(row)
                for index, row in enumerate(shown[:primary])
            ]
        )
    candidates.extend(shown[:count] for count in range(primary - 1, -1, -1))
    for rows in candidates:
        projected = {
            **group,
            "shown": rows,
            "omitted_observed_matches": group["observed_boundary_matches"] - len(rows),
        }
        if len(encode_record(projected).encode("utf-8")) <= byte_limit:
            return deepcopy(projected)
    return {"details_omitted": True, "byte_limit": _BRIEF_OPTION_BYTES}


def task_brief_details(packet: Mapping[str, Any]) -> dict[str, object]:
    """Reuse already-produced source and advisory verification plan facts."""
    task = read_task_evidence(packet)
    result: dict[str, object] = {
        "verification_plan": _brief_verification_plan(task["verification"]),
    }
    source = _brief_ownership_source(task["ownership"], task["freshness"])
    if source is not None:
        result["source_observation"] = source
    if task["ownership"]["owner"] is None:
        result["retrieval_candidates"] = _brief_retrieval_candidates(task["retrieval"])
    else:
        alternatives = _brief_alternate_verifiers(task["verification"])
        if alternatives is not None:
            result["verification_candidates"] = alternatives
    if group := task["retrieval"].get("option_witnesses"):
        result["option_witnesses"] = _brief_option_witnesses(group)
    if calls := task["retrieval"].get("candidate_call_witnesses"):
        result["candidate_call_witnesses"] = _brief_candidate_calls(calls)
    return result


def task_brief_projection(
    packet: Mapping[str, Any], *, result_mode: str = "initial"
) -> dict[str, object]:
    """The same brief facts for native CLI and MCP, without transport retention."""
    if result_mode == "initial":
        from .codemap.task_evidence_initial import initial_task_evidence

        view = task_first_look_initial_projection(initial_task_evidence(packet))
    elif result_mode == "default":
        view = task_first_look(packet)
    else:
        raise ValueError(f"unsupported task brief mode: {result_mode}")
    # The compact brief has a dedicated qualified details group; do not
    # repeat the same direct-call facts in its first-look section.
    view.pop("candidate_call_witnesses", None)
    details = task_brief_details(packet)
    validate_brief_details(details)
    return {
        "source_schema": operation_schema("task_evidence", result_mode),
        "view": view,
        "details": details,
    }


def post_change_brief_details(packet: Mapping[str, Any]) -> dict[str, object]:
    delta = read_post_change_delta(packet)
    replacement = delta.get("replacement")
    if not isinstance(replacement, Mapping):
        return {}
    result: dict[str, object] = {}
    if isinstance(verification := replacement.get("verification"), Mapping):
        result["verification_plan"] = _brief_verification_plan(verification)
        alternatives = _brief_alternate_verifiers(verification)
        if alternatives is not None:
            result["verification_candidates"] = alternatives
    if isinstance(ownership := replacement.get("ownership"), Mapping):
        source = _brief_ownership_source(ownership, {"state": delta["freshness"]})
        if source is not None:
            result["source_observation"] = source
    return result


def _replacement_view(
    replacement: Mapping[str, Any], freshness: str, invalidated: list[str]
) -> dict[str, object]:
    """Keep the replacement roles distinct from supporting candidates and plan evidence."""
    shown: dict[str, object] = {}
    if "ownership" in replacement:
        ownership = replacement["ownership"]
        shown.update(_ownership_view(ownership, {"state": freshness}))
        candidate = _locator(ownership["candidate"])
        if candidate != _locator(ownership["owner"]):
            shown["candidate"] = candidate
    if "verification" in replacement:
        verification = replacement["verification"]
        plan = verification["plan"]
        shown["verification"] = {
            "selected": _locator(verification["selected"]),
            "authority": verification["authority"],
            "relevance": _relevance_view(
                verification["relevance"],
                include_reference_flags=True,
                include_references="verification-qualification" in invalidated,
            ),
            "plan": {
                key: plan[key]
                for key in (
                    "available",
                    "reason",
                    "runner",
                    "confidence",
                    "evidence",
                    "scope",
                    "verification_target",
                    "execution_authority",
                )
                if key in plan
            },
        }
    if "provenance" in replacement:
        shown["provenance"] = replacement["provenance"]
    return shown


def _path_changes(paths: Sequence[Mapping[str, Any]]) -> dict[str, object]:
    """Keep a witness for each actual edit before unchanged or unindexed paths."""
    if len(paths) <= _DISPLAY_ROWS:
        return {"path_changes": paths}
    edits = [
        i
        for i, row in enumerate(paths)
        if row["state"] in {"added", "removed", "changed"}
    ]
    chosen: dict[str, int] = {}
    for i in edits:
        chosen.setdefault(paths[i]["state"], i)
    indices = set(chosen.values())
    for i in (*edits, *range(len(paths))):
        if len(indices) >= _DISPLAY_ROWS:
            break
        indices.add(i)
    omitted = Counter(row["state"] for i, row in enumerate(paths) if i not in indices)
    return {
        "path_changes": [paths[i] for i in sorted(indices)],
        "path_changes_omitted": sum(omitted.values()),
        "omitted_path_states": dict(omitted),
    }


def _relationship_endpoint(
    endpoint: Mapping[str, Any] | None,
) -> dict[str, object] | None:
    """Keep both count scopes and every producer's own freshness in the focused view."""
    if endpoint is None:
        return None
    view = {
        key: endpoint[key]
        for key in (
            "authority",
            "subject",
            "observation_state",
            "repository_freshness",
            "observed_relationship_count",
            "observed_relationship_count_scope",
            "associated_observed_relationship_count",
            "associated_observed_relationship_count_scope",
            "completeness",
            "truncated",
            "source_equivalence",
            "repository_revision_observation",
            "claims_omitted_from_summary",
            "negative_evidence_admissible",
        )
        if key in endpoint
    }
    evidence = endpoint.get("evidence")
    if isinstance(evidence, Mapping):
        summary = {
            key: evidence[key]
            for key in (
                "authority",
                "observation_identity",
                "coverage",
                "omitted_from_presentation",
                "negative_evidence_admissible",
            )
            if key in evidence
        }
        if "qualifications" in evidence:
            summary["qualifications"] = [
                {
                    key: row[key]
                    for key in (
                        "producer",
                        "collection_state",
                        "freshness",
                        "truncated",
                        "negative_evidence_admissible",
                    )
                    if key in row
                }
                for row in evidence["qualifications"]
            ]
        view["evidence"] = summary
    return view


def _relationship_view(comparison: Mapping[str, Any]) -> dict[str, object]:
    before, after = comparison["before"], comparison["after"]
    # Never infer equivalence from two reduced views. Only share a complete
    # endpoint summary when the producer also reports it unchanged.
    same = (
        comparison.get("changed") is False
        and before is not None
        and encode_record(before, sort_keys=True)
        == encode_record(after, sort_keys=True)
    )
    return {
        **comparison,
        "before": {"value_ref": "/semantic_relationships/after"}
        if same
        else _relationship_endpoint(before),
        "after": _relationship_endpoint(after),
        "details_ref": "/semantic_relationships",
    }


def post_change_view(packet: Mapping[str, Any]) -> dict[str, object]:
    """Display bounded path and replacement locators, preserving all invalidations."""
    delta = read_post_change_delta(packet)
    result: dict[str, object] = {
        key: value
        for key, value in delta.items()
        if key
        not in {"schema", "replacement", "path_changes", "semantic_relationships"}
    }
    result.update(_path_changes(delta["path_changes"]))
    if "semantic_relationships" in delta:
        result["semantic_relationships"] = _relationship_view(
            delta["semantic_relationships"]
        )
    if "replacement" in delta:
        result["replacement"] = _replacement_view(
            delta["replacement"], delta["freshness"], delta["invalidated"]
        )
    result["coverage"] = "changed-role-locators-only"
    result["negative_evidence_admissible"] = False
    return deepcopy(result)


def task_source_view(packet: Mapping[str, Any]) -> dict[str, object]:
    """Display only the already admitted source, with its role and actual budget."""
    task = read_task_evidence(packet)
    ownership = task["ownership"]
    owner = _locator(ownership["owner"])
    return deepcopy(
        {
            "source_evidence_identity": task["evidence_packet_identity"],
            "freshness": task["freshness"],
            "owner": owner,
            "status": ownership["status"],
            "display_qualified": _task_owner_display_qualified(
                ownership, owner and owner["path"], task["freshness"]
            ),
            "source_evidence": ownership["source_evidence"],
            "source_budget": ownership["source_budget"],
            "next_read": _locator(ownership["next_read"]),
            "coverage": "source-only",
            "negative_evidence_admissible": False,
        }
    )


def _call_rows(rows: list[Any]) -> dict[str, object]:
    """Keep uncertainty with the observed call site, without expanding candidate sets."""
    result = _sample(rows)
    shown = []
    for row in rows[:_DISPLAY_ROWS]:
        search = row["candidate_search"]
        shown.append(
            {
                **{
                    key: row[key]
                    for key in (
                        "line",
                        "target_text",
                        "confidence",
                        "resolved_symbol_id",
                        "path",
                        "source",
                        "target",
                        "resolution",
                    )
                    if key in row
                },
                "candidate_ids_omitted": len(row["candidate_symbol_ids"]),
                "candidate_search": {
                    key: search[key] for key in ("completeness", "truncation")
                },
            }
        )
    result["shown"] = shown
    factor_record_qualifiers(
        result,
        "shown",
        "shared",
        fields=frozenset(
            {"candidate_search", "candidate_ids_omitted", "path", "confidence"}
        ),
    )
    return result


def _direct_calls(
    calls: list[dict[str, Any]],
    unresolved: list[dict[str, Any]],
    external: list[dict[str, Any]],
) -> dict[str, object]:
    """Include a witness for each native outcome, retaining source order and multiplicity."""
    first_resolved = next(
        (row for row in calls if row["resolved_symbol_id"] is not None), None
    )
    witnesses = [first_resolved, *unresolved[:1], *external[:1]]
    indices = {calls.index(row) for row in witnesses if row is not None}
    for index in range(min(len(calls), _DISPLAY_ROWS)):
        if len(indices) >= _DISPLAY_ROWS:
            break
        indices.add(index)
    shown = []
    for index in sorted(indices):
        row = calls[index].copy()
        if row["resolved_symbol_id"] is None:
            # Candidate counts cannot distinguish an unresolved import from an
            # external or unindexed reference. Only the producer lists can.
            if row in unresolved:
                row["resolution"] = "unresolved"
            elif row in external:
                row["resolution"] = "external-or-unindexed"
        shown.append(row)
    return {**_call_rows(shown), "omitted": len(calls) - len(shown)}


def call_view(packet: Mapping[str, Any]) -> dict[str, object]:
    """Display direct indexed call observations for the native target only."""
    validate_operation_response("structural_locality", packet)
    target = packet["target_symbol_id"]
    node = next(row for row in packet["nodes"] if row["symbol_id"] == target)
    calls = [row for row in packet["edges"] if row["source_symbol_id"] == target]
    unresolved = [
        row for row in packet["unresolved_calls"] if row["source_symbol_id"] == target
    ]
    limits = [row for row in unresolved if "reason" in row]
    unresolved_calls = [row for row in unresolved if "reason" not in row]
    external = [
        row
        for row in packet["external_or_unindexed_calls"]
        if row["source_symbol_id"] == target
    ]
    return deepcopy(
        {
            "source_evidence_identity": packet["evidence_identity"],
            "freshness": packet["freshness"],
            "target": target,
            "lines": node["lines"],
            "bounds": {
                key: packet["bounds"][key]
                for key in (
                    "call_limit_per_symbol",
                    "ref_limit_per_symbol",
                    "max_depth",
                )
            },
            "caller_reference_bound_complete": node["caller_reference_bound_complete"],
            **(
                {
                    "caller_reference_incomplete_reasons": node[
                        "caller_reference_incomplete_reasons"
                    ]
                }
                if "caller_reference_incomplete_reasons" in node
                else {}
            ),
            "exact_callers": _sample(node["exact_callers"]),
            "unresolved_caller_candidates": _call_rows(
                node["unresolved_caller_candidates"]
            ),
            "calls": _direct_calls(calls, unresolved_calls, external),
            "call_limits": limits,
            "unresolved_calls": len(unresolved_calls),
            "external_or_unindexed_calls": len(external),
            "coverage": "direct-calls-only",
            "negative_evidence_admissible": False,
        }
    )
