"""Bounded runtime measurements for one navigation request, outside its evidence."""

from __future__ import annotations

from typing import TYPE_CHECKING, cast

from hashmarks.operation_contract import operation_schema, validate_operation_response
from hashmarks.python_ast_cache import observe_parse_costs

from .navigation_overlap_costs import observe_overlap_costs
from .python_binding_scope import observe_scope_costs
from .python_call_bindings import observe_call_costs
from .python_exports import observe_export_costs
from .reconciliation_costs import observe_reconciliation_costs

if TYPE_CHECKING:
    from collections.abc import Callable

    from hashmarks.store import ArtifactReads

    from .decision_session import ReadScope
    from .model import SyncResult
    from .structural_locality import RepositoryStructure


def _navigation_phases(receipt: dict[str, object]) -> dict[str, float]:
    # The producer totals survive the bound on detailed spans. Navigation
    # phases are disjoint. Nested component diagnostics stay with DecisionScope.
    producers = cast("dict[str, dict[str, int]]", receipt["producers"])
    return {
        name.removeprefix("navigation."): stats["inclusive_ns"] / 1e9
        for name, stats in producers.items()
        if name.startswith("navigation.")
    }


def _target_work(receipt: dict[str, object]) -> dict[str, dict[str, float | int]]:
    """Inclusive nested costs. These must stay outside the disjoint phase totals."""
    producers = cast("dict[str, dict[str, int]]", receipt["producers"])
    return {
        name.removeprefix("target."): {
            "calls": stats["calls"],
            "seconds": stats["inclusive_ns"] / 1e9,
        }
        for name, stats in producers.items()
        if name.startswith("target.")
    }


def _index_costs(publication: SyncResult, seconds: float) -> dict[str, object]:
    # Keep the request timer distinct from the interval used for sync rates.
    economics = publication.economics
    return {
        **{
            key: economics[key]
            for key in (
                "cache_state",
                "phase_seconds",
                "file_reconciliation_work_seconds",
                "digest_batches",
                "persisted_file_writes",
                "files_per_second",
                "source_bytes_per_second",
                "source_bytes",
                "workspace_map_bytes",
                "workspace_map_to_source_ratio",
                "lexical_occurrences",
                "files",
                "parse_errors",
                "parse_error_causes",
                "surfaces",
                "persistence_batch_files",
            )
        },
        "index_seconds": economics["seconds"],
        "seconds": seconds,
        "generation": publication.generation,
        "indexed": publication.indexed,
        "reused_artifacts": publication.reused_artifacts,
        "parsed_artifacts": publication.parsed_artifacts,
        "skipped": publication.skipped,
    }


def diagnosed_profile(
    structure: RepositoryStructure,
    measure: Callable[[ReadScope], dict[str, object]],
    publication: SyncResult,
    sync_seconds: float,
    sync_reads: ArtifactReads,
) -> dict[str, object]:
    """Pair only the accepted attempt's costs with the exact returned profile."""

    def attempt(
        scope: ReadScope,
    ) -> tuple[dict[str, object], dict[str, object], dict[str, object]]:
        scope._source_member_reads.elapsed_ns = 0
        with (
            structure.index.artifacts.observe_reads() as artifacts,
            structure.store.observe_symbol_sql() as symbol_sql,
            observe_scope_costs() as costs,
            observe_overlap_costs() as overlap,
            observe_call_costs() as calls,
            observe_export_costs() as exports,
            observe_reconciliation_costs() as reconciliation,
            observe_parse_costs() as parsing,
        ):
            profile = measure(scope)
        source: dict[str, object] = dict(scope.source_statistics())
        source.pop("active")
        source["seconds"] = scope._source_member_reads.elapsed_ns / 1e9
        return (
            profile,
            source,
            {
                "artifact_reads": artifacts.record(),
                "overlap_work": overlap.record(),
                "call_candidates": scope.call_candidates,
                "symbol_sql": symbol_sql.record(),
                "python_scopes": costs.record(),
                "python_call_facts": calls.record(),
                "python_exports": exports.record(),
                "python_binding_writes": exports.writes.record(),
                "reconciliation": reconciliation.record(),
                "python_parsing": parsing.record(),
            },
        )

    reads = structure.reads
    profile, source, component_costs = reads.observe(
        attempt, diagnostics=True, expected_generation=publication.generation
    )
    validate_operation_response("navigation_profile", profile)
    receipt = reads.diagnostics()
    assert receipt is not None
    observation = cast("dict[str, int]", receipt["observation"])
    phases = _navigation_phases(receipt)
    read_seconds = observation["wall_time_ns"] / 1e9
    return {
        "schema": operation_schema("navigation_profile", "diagnostics"),
        "profile": profile,
        "diagnostics": {
            "profile_evidence_identity": profile["evidence_identity"],
            "authority": "runtime-diagnostics-only",
            "execution_effect": "none",
            "total_seconds": sync_seconds + read_seconds,
            "sync": {
                **_index_costs(publication, sync_seconds),
                "artifact_reads": sync_reads.record(),
            },
            "observation": {
                "seconds": read_seconds,
                "attempts": observation["attempts"],
                "abandoned_attempts": observation["abandoned_attempts"],
                "reconciliations": observation["reconciliations"],
                "reconciliation_seconds": observation["reconciliation_time_ns"] / 1e9,
            },
            "accepted_read": {
                "generation": receipt["generation"],
                "seconds": cast("int", receipt["wall_time_ns"]) / 1e9,
                "phase_seconds": phases,
                "target_work": _target_work(receipt),
                "reuse": receipt["reuse"],
                "source_reads": source,
                **component_costs,
                "store_reads": receipt["store_reads"],
                "targets_reused": "target_validation" in phases
                and "target_measurement" not in phases,
                "overlap_reused": (
                    "overlap_validation" in phases and "overlap_analysis" not in phases
                    if "overlap" in profile
                    else None
                ),
            },
        },
        "negative_evidence_admissible": False,
        "execution_effect": "none",
    }
