"""Small display views over native observations, without additional repository reads."""

from __future__ import annotations

from collections.abc import Mapping
from copy import deepcopy
from typing import Any

from .codemap.task_evidence_contract import read_initial_projection, read_task_evidence
from .codemap.task_evidence_initial import decode_initial_packet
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


def task_first_look(packet: Mapping[str, Any]) -> dict[str, object]:
    """Project a v5 packet or its encoded initial disclosure. Never select an owner."""
    data: Mapping[str, Any]
    if packet.get("schema") == operation_schema("task_evidence", "initial"):
        data = read_initial_projection(decode_initial_packet(packet))
        identity = data["source_evidence_identity"]
    else:
        data = read_task_evidence(packet)
        identity = data["evidence_packet_identity"]
    ownership = data["ownership"]
    owner = _locator(ownership["owner"])
    ambiguity = ownership["ambiguity"]
    relevance = data["verification"]["relevance"]
    bounds = data["retrieval"]["bounds"]
    result: dict[str, object] = {
        "source_evidence_identity": identity,
        "freshness": data["freshness"],
        "ownership": {
            "owner": owner,
            "status": ownership["status"],
            "basis": ownership["basis"],
            "proof_scope": ownership["proof_scope"],
            "proof_scope_complete": ownership["proof_scope_complete"],
            "display_qualified": _task_owner_display_qualified(
                ownership, owner and owner["path"], data["freshness"]
            ),
            "ambiguous": ambiguity["ambiguous"],
            "reason": ambiguity["reason"],
        },
        "verification_relevance": {
            "selected": _locator(relevance["selected"]),
            **verification_qualification(relevance, compact=True),
            "candidate_rows_omitted": len(relevance["candidates"]),
        },
        "retrieval": {
            "completeness": bounds["canonical_completeness"],
            "truncation": bounds["canonical_truncation"],
        },
        "coverage": "locators-only",
        "negative_evidence_admissible": False,
    }
    if ambiguity["task_local_structural_owners"]:
        result["structural_owners"] = _sample(ambiguity["task_local_structural_owners"])
    if owner is None or ambiguity["ambiguous"]:
        for key in ("candidates", "alternatives"):
            if rows := ambiguity[key]:
                result[key] = _sample([_locator(item) for item in rows])
    if ownership["next_read"]:
        result["next_read"] = _locator(ownership["next_read"])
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
