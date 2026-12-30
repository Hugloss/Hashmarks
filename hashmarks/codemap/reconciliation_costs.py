"""Aggregate live reconciliation work and project bounded indexing economics."""

from __future__ import annotations

from collections import Counter
from contextlib import contextmanager, suppress
from contextvars import ContextVar
from dataclasses import dataclass
from pathlib import Path
from time import perf_counter
from typing import TYPE_CHECKING

from .parsers import classify_parse_error

if TYPE_CHECKING:
    from collections.abc import Iterator

    from hashmarks.store import WorkspaceMapStore

    from .indexing_lifecycle import _SyncDiscovery
    from .model import _SyncIndexState


@dataclass(slots=True)
class ReconciliationCosts:
    checks: int = 0
    digests: int = 0
    admission_ns: int = 0
    digest_ns: int = 0
    artifact_ns: int = 0

    def record(self) -> dict[str, int | float]:
        return {
            "checks": self.checks,
            "digests": self.digests,
            "admission_seconds": self.admission_ns / 1e9,
            "digest_seconds": self.digest_ns / 1e9,
            "artifact_seconds": self.artifact_ns / 1e9,
        }


current_reconciliation_costs: ContextVar[ReconciliationCosts | None] = ContextVar(
    "reconciliation_costs", default=None
)


@contextmanager
def observe_reconciliation_costs() -> Iterator[ReconciliationCosts]:
    costs = ReconciliationCosts()
    token = current_reconciliation_costs.set(costs)
    try:
        yield costs
    finally:
        current_reconciliation_costs.reset(token)


# This pass-local context is distinct from accepted-read single-member costs.
# Only disjoint spans within the file reconciliation parent are aggregated.
_INDEX_PHASES = (
    "artifact_lookup",
    "source_read",
    "parse",
    "artifact_write",
    "map_projection_write",
)
_current_index_costs: ContextVar[dict[str, float] | None] = ContextVar(
    "index_reconciliation_costs", default=None
)


@contextmanager
def observe_index_reconciliation(costs: dict[str, float]) -> Iterator[None]:
    token = _current_index_costs.set(costs)
    try:
        yield
    finally:
        _current_index_costs.reset(token)


@contextmanager
def index_reconciliation_span(phase: str) -> Iterator[None]:
    costs = _current_index_costs.get()
    if costs is None:
        yield
        return
    started = perf_counter()
    try:
        yield
    finally:
        costs[phase] = costs.get(phase, 0.0) + (perf_counter() - started)


def index_reconciliation_work_record(
    costs: dict[str, float], parent_seconds: float
) -> dict[str, float]:
    """Monotonic wall seconds nested in file_reconciliation, not another total."""
    result = {phase: costs.get(phase, 0.0) for phase in _INDEX_PHASES}
    result["unattributed"] = max(0.0, parent_seconds - sum(result.values()))
    return result


def index_economics(
    store: WorkspaceMapStore,
    *,
    cache_state: str,
    elapsed: float,
    discovery: _SyncDiscovery,
    source_bytes: int,
    state: _SyncIndexState,
) -> dict[str, object]:
    """Project existing measured indexing economics, never execution policy."""
    store_stats = store.economics_counts_by_surface()
    # The economics count covers the current map, including unchanged rows.
    causes: Counter[str] = Counter()
    if store_stats["parse_errors"]:
        for error, count in store.parse_error_counts().items():
            causes[classify_parse_error(error)] += count
    workspace_map_bytes = _workspace_map_bytes(store)
    surface_economics = store_stats["surfaces"]
    return {
        "schema": "hashmarks.codemap-index-economics.v1",
        "cache_state": cache_state,
        "seconds": elapsed,
        "phase_seconds": {
            "discovery": discovery.seconds,
            "digest_batches": state.digest_seconds,
            "reuse_rows": state.reuse_row_seconds,
            "file_reconciliation": state.reconciliation_seconds,
        },
        "file_reconciliation_work_seconds": index_reconciliation_work_record(
            state.reconciliation_work_seconds, state.reconciliation_seconds
        ),
        "digest_batches": {
            "attempted": state.digest_batches,
            "failed": state.failed_digest_batches,
            "fallback_files": state.digest_fallback_files,
        },
        "files_per_second": (len(discovery.files) / elapsed) if elapsed > 0 else None,
        "source_bytes_per_second": (source_bytes / elapsed) if elapsed > 0 else None,
        "source_bytes": source_bytes,
        "workspace_map_bytes": workspace_map_bytes,
        "workspace_map_to_source_ratio": (workspace_map_bytes / source_bytes)
        if source_bytes
        else None,
        "lexical_occurrences": store_stats["lexical_occurrences"],
        "files": store_stats["files"],
        "parse_errors": store_stats["parse_errors"],
        "parse_error_causes": dict(sorted(causes.items())),
        "persistence_batch_files": 32,
        "persisted_file_writes": state.persisted_file_writes,
        "surfaces": {key: surface_economics[key] for key in sorted(surface_economics)},
        "deadline_policy": None,
        "retry_policy": None,
    }


def _workspace_map_bytes(store: WorkspaceMapStore) -> int:
    total = 0
    for suffix in ("", "-wal"):
        path = Path(str(store.db_path) + suffix)
        with suppress(OSError):
            total += int(path.stat().st_size)
    return total
