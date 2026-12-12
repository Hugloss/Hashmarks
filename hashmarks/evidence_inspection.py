"""Small display views over native observations, without additional repository reads."""

from __future__ import annotations

from collections.abc import Mapping
from copy import deepcopy
from typing import Any

from .codemap.task_evidence_contract import (
    read_initial_projection,
    read_post_change_delta,
    read_task_evidence,
)
from .codemap.task_evidence_initial import (
    decode_initial_collection,
    decode_initial_packet,
)
from .codemap.verification_ownership import verification_qualification
from .evidence_presentation_task import (
    _task_owner_display_qualified,
    factor_record_qualifiers,
)
from .operation_contract import operation_schema, validate_operation_response

_DISPLAY_ROWS = 3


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
    if ambiguity["task_local_structural_owners"]:
        result["structural_owners"] = _sample(ambiguity["task_local_structural_owners"])
    if owner is None or ambiguity["ambiguous"]:
        for key in ("candidates", "alternatives"):
            if rows := ambiguity[key]:
                result[key] = _sample([_locator(item) for item in rows])
    if ownership["next_read"]:
        result["next_read"] = _locator(ownership["next_read"])
    return result


def _relevance_view(
    relevance: Mapping[str, Any], *, include_reference_flags: bool = False
) -> dict[str, object]:
    selected = relevance["selected"]
    locator = _locator(selected)
    if include_reference_flags and locator is not None:
        for key in ("direct_reference", "indirect_reference"):
            if key in selected:
                locator[key] = selected[key]
    return {
        "selected": locator,
        **verification_qualification(relevance, compact=True),
        "candidate_rows_omitted": len(relevance["candidates"]),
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


def task_first_look(packet: Mapping[str, Any]) -> dict[str, object]:
    """Project a v5 packet or its encoded initial disclosure. Never select an owner."""
    data: Mapping[str, Any]
    if packet.get("schema") == operation_schema("task_evidence", "initial"):
        data = read_initial_projection(decode_initial_packet(packet))
        identity = data["source_evidence_identity"]
    else:
        data = read_task_evidence(packet)
        identity = data["evidence_packet_identity"]
    bounds = data["retrieval"]["bounds"]
    return deepcopy(
        {
            "source_evidence_identity": identity,
            "freshness": data["freshness"],
            **_ownership_view(data["ownership"], data["freshness"]),
            **_unresolved_locators(data),
            "verification_relevance": _relevance_view(
                data["verification"]["relevance"]
            ),
            "retrieval": {
                "completeness": bounds["canonical_completeness"],
                "truncation": bounds["canonical_truncation"],
            },
            "coverage": "locators-only",
            "negative_evidence_admissible": False,
        }
    )


def _replacement_view(
    replacement: Mapping[str, Any], freshness: str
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
                verification["relevance"], include_reference_flags=True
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


def post_change_view(packet: Mapping[str, Any]) -> dict[str, object]:
    """Display bounded path and replacement locators, preserving all invalidations."""
    delta = read_post_change_delta(packet)
    result: dict[str, object] = {
        key: value
        for key, value in delta.items()
        if key not in {"schema", "replacement", "path_changes"}
    }
    paths = delta["path_changes"]
    result["path_changes"] = paths[:_DISPLAY_ROWS]
    if len(paths) > _DISPLAY_ROWS:
        result["path_changes_omitted"] = len(paths) - _DISPLAY_ROWS
    if "replacement" in delta:
        result["replacement"] = _replacement_view(
            delta["replacement"], delta["freshness"]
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
