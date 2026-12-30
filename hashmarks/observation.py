from __future__ import annotations

import threading
from contextlib import contextmanager
from dataclasses import dataclass
from enum import Enum
from typing import TYPE_CHECKING

from .generation_domain import is_valid_generation
from .paths import is_canonical_member_path, normalize_relative_path

if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator
    from pathlib import Path


class UnstableObservationError(RuntimeError):
    """Raised when the filesystem keeps changing through reconciliation."""


class ObservationState(str, Enum):
    """Confidence in the change-observation stream.

    CLEAN means all known filesystem events since the last reconciliation have
    been accounted for. DIRTY means exact changed paths are known. UNKNOWN
    means the observer may have missed changes and cached directory identities
    must not be trusted until a reconciliation scan succeeds.
    """

    CLEAN = "clean"
    DIRTY = "dirty"
    UNKNOWN = "unknown"


@dataclass(frozen=True, slots=True)
class ChangeSnapshot:
    state: ObservationState
    generation: int
    paths: tuple[str, ...]
    reason: str | None = None


@dataclass(frozen=True, slots=True)
class RepositoryObservation:
    """One request-barriered repository freshness observation.

    The generation, state, bounded dirty-path set, and completeness flag are
    one atomic client value. Consumers must not combine fields sampled by
    separate daemon requests into one freshness decision.
    """

    state: ObservationState
    generation: int
    dirty_paths: tuple[str, ...]
    paths_complete: bool
    dirty_path_count: int
    reason: str | None = None

    @property
    def has_complete_path_set(self) -> bool:
        """A complete dirty observation accounts for every distinct member."""
        if (
            self.paths_complete is not True
            or not is_valid_generation(self.generation)
            or type(self.dirty_path_count) is not int
            or self.dirty_path_count != len(self.dirty_paths)
        ):
            return False
        if self.state is ObservationState.CLEAN:
            return self.dirty_path_count == 0
        if self.state is not ObservationState.DIRTY or not self.dirty_paths:
            return False
        if not all(
            isinstance(path, str) and is_canonical_member_path(path)
            for path in self.dirty_paths
        ):
            return False
        return len(set(self.dirty_paths)) == self.dirty_path_count

    @property
    def can_incrementally_reconcile(self) -> bool:
        return self.state is ObservationState.DIRTY and self.has_complete_path_set


class ChangeTracker:
    """Thread-safe watcher/change-journal state.

    A new tracker starts UNKNOWN on purpose: no process may assume that a
    previous observer covered the gap before this process started.
    """

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._state = ObservationState.UNKNOWN
        self._generation = 0
        self._paths: set[str] = set()
        self._reason: str | None = "observer not yet reconciled"

    def mark_dirty(self, paths: Iterable[str | Path]) -> None:
        normalized = {normalize_relative_path(path) for path in paths}
        with self._lock:
            self._paths.update(normalized)
            if self._state is not ObservationState.UNKNOWN:
                self._state = ObservationState.DIRTY
            self._generation += 1

    def mark_unknown(self, reason: str = "observer continuity lost") -> None:
        with self._lock:
            self._state = ObservationState.UNKNOWN
            self._reason = reason
            self._paths.clear()
            self._generation += 1

    def mark_reconciled(self, *, expected_generation: int | None = None) -> bool:
        """Mark CLEAN only if no newer observation arrived during reconciliation.

        Returns True when the transition was committed. A generation mismatch
        leaves the newer DIRTY/UNKNOWN state untouched.
        """
        with self._lock:
            if (
                expected_generation is not None
                and self._generation != expected_generation
            ):
                return False
            if (
                self._state is ObservationState.CLEAN
                and not self._paths
                and self._reason is None
            ):
                # Re-reading an already reconciled world does not create a new
                # observation generation. This keeps hot daemon reads truly
                # read-only while generation changes still represent actual
                # observation transitions.
                return True
            self._state = ObservationState.CLEAN
            self._reason = None
            self._paths.clear()
            self._generation += 1
            return True

    def snapshot(self) -> ChangeSnapshot:
        with self._lock:
            return ChangeSnapshot(
                state=self._state,
                generation=self._generation,
                paths=tuple(sorted(self._paths)),
                reason=self._reason,
            )

    @contextmanager
    def publication_snapshot(self) -> Iterator[ChangeSnapshot]:
        """Linearize a bounded persistence operation with tracker changes.

        The caller must not run a watcher callback or an indexing scan inside
        this guard. Later events remain distinct observations, not part of
        the generation being published.
        """
        with self._lock:
            yield self.snapshot()
