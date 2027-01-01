"""One direct-call observer shared by locality graph and bounded member views."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING

from .structural_locality_measurement import calls_with_candidates
from .structural_locality_model import locality_edge_record, locality_symbol_id

if TYPE_CHECKING:
    from .structural_locality import RepositoryStructure


@dataclass(frozen=True)
class LocalityDirectCalls:
    edges: list[dict[str, object]]
    resolved: list[dict[str, object]]
    unresolved: list[dict[str, object]]
    external: list[dict[str, object]]
    observed_count: int


def observe_direct_calls(
    structure: RepositoryStructure,
    row: Mapping[str, object],
    *,
    limit: int,
    candidate_limit: int,
) -> LocalityDirectCalls:
    """Resolve exactly the existing root edge scope, without traversing callees."""
    symbol_id = locality_symbol_id(row)
    outgoing = [
        dict(edge)
        for edge in structure.store.edges_from(str(row["path"]), str(row["qualname"]))
        if edge.get("kind") == "call" and edge.get("source") == row["qualname"]
    ]
    edges: list[dict[str, object]] = []
    resolved_rows: list[dict[str, object]] = []
    unresolved: list[dict[str, object]] = []
    external: list[dict[str, object]] = []
    for edge in calls_with_candidates(structure, outgoing[:limit], candidate_limit + 1):
        resolved, candidates, uncertain, search = structure._resolve_call_target(edge)
        record = locality_edge_record(
            symbol_id, edge, resolved, candidates, search=search
        )
        edges.append(record)
        if resolved is not None:
            resolved_rows.append(resolved)
        elif uncertain:
            unresolved.append(record)
        else:
            external.append(record)
    if len(outgoing) > limit:
        unresolved.append(
            {
                "source_symbol_id": symbol_id,
                "reason": "call-limit-reached",
                "limit": limit,
                "truncated": len(outgoing) - limit,
            }
        )
    return LocalityDirectCalls(
        edges, resolved_rows, unresolved, external, len(outgoing)
    )
