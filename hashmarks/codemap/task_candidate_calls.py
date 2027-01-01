"""Small positive cross-file call witnesses for an unresolved exact task candidate."""

from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any

from hashmarks.records import EvidenceVisibility

from .providers import source_grammar
from .structural_direct_calls import observe_direct_calls
from .structural_locality_model import locality_symbol_id
from .task_candidate_call_contract import (
    CALL_LIMIT,
    CANDIDATE_LIMIT,
    COVERAGE,
    DISPLAY_LIMIT,
    validate_candidate_call_witnesses,
)

if TYPE_CHECKING:
    from .repository_tasks import RepositoryTasks


def _admitted_revision(tasks: RepositoryTasks, path: str) -> str | None:
    if (
        tasks.files.decide(path).evidence_visibility is not EvidenceVisibility.SOURCE
        or not tasks.index.is_current(path)
    ):
        return None
    member = tasks.reads.file_row(path)
    return str(member["file_digest"]) if member is not None else None


def _candidate_declaration(
    tasks: RepositoryTasks, candidate: Mapping[str, object]
) -> dict[str, object] | None:
    path, name = candidate.get("path"), candidate.get("qualname")
    if (
        not isinstance(path, str)
        or not isinstance(name, str)
        or source_grammar(path) != "python"
    ):
        return None
    row = tasks.store.symbol_at(path, name)
    if (
        row is None
        or row.get("kind") not in {"function", "method"}
        or tasks.files.decide(path).evidence_visibility is not EvidenceVisibility.SOURCE
    ):
        return None
    if (row["start_line"], row["end_line"]) != (
        candidate.get("start_line"),
        candidate.get("end_line"),
    ):
        return None
    return dict(row)


def _qualified_target_row(
    tasks: RepositoryTasks,
    call: Mapping[str, Any],
    targets: Mapping[str, Mapping[str, object]],
    root_path: str,
) -> dict[str, object] | None:
    target_id = call.get("resolved_symbol_id")
    if (
        not isinstance(target_id, str)
        or call["candidate_search"]["completeness"] != "complete"
    ):
        return None
    target = targets.get(target_id)
    if target is None or target.get("kind") not in {"function", "method"}:
        return None
    path = str(target["path"])
    if path == root_path or not (revision := _admitted_revision(tasks, path)):
        return None
    return {
        "path": path,
        "symbol": str(target["qualname"]),
        "start_line": target["start_line"],
        "end_line": target["end_line"],
        "call_line": call["line"],
        "call_spelling": call["target_text"],
        "confidence": call["confidence"],
        "member_revision": revision,
    }


def candidate_call_witnesses(
    tasks: RepositoryTasks, ownership: Mapping[str, Any]
) -> dict[str, object] | None:
    """Reuse the direct-call owner for one exact preliminary structural candidate."""
    if (
        ownership.get("owner") is not None
        or ownership.get("candidate_basis") != "structural-owner"
        or not isinstance(candidate := ownership.get("candidate"), Mapping)
    ):
        return None
    row = _candidate_declaration(tasks, candidate)
    if row is None:
        return None
    path = str(row["path"])
    observations = observe_direct_calls(
        tasks.structure, row, limit=CALL_LIMIT, candidate_limit=CANDIDATE_LIMIT
    )
    targets = {locality_symbol_id(target): target for target in observations.resolved}
    shown = []
    observed = 0
    for call in observations.edges:
        if witness := _qualified_target_row(tasks, call, targets, path):
            observed += 1
            if len(shown) < DISPLAY_LIMIT:
                shown.append(witness)
    if not shown or (revision := _admitted_revision(tasks, path)) is None:
        return None
    result = {
        "coverage": COVERAGE,
        "root": {
            "path": path,
            "symbol": str(row["qualname"]),
            "start_line": row["start_line"],
            "end_line": row["end_line"],
            "member_revision": revision,
        },
        "source_basis": "indexed-current-member-revision",
        "generation": tasks.store.generation(),
        "call_limit": CALL_LIMIT,
        "candidate_limit": CANDIDATE_LIMIT,
        "observed_indexed_calls": observations.observed_count,
        "examined_calls": len(observations.edges),
        "observed_qualified_call_rows": observed,
        "shown": shown,
        "omitted_qualified_call_rows": observed - len(shown),
        "ownership_authority": False,
        "runtime_binding": "unestablished",
        "negative_evidence_admissible": False,
        "test_selection_authority": False,
    }
    validate_candidate_call_witnesses(result)
    return result
