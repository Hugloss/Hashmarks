from __future__ import annotations

import threading
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, cast

from hashmarks.observation import ChangeTracker, ObservationState
from hashmarks.watcher import create_default_watcher

from .watch_continuity import (
    WATCH_CONTINUITY_META,
    WatchContinuityRecord,
    watch_record_from_snapshot,
)

if TYPE_CHECKING:
    from hashmarks.observation import ChangeSnapshot

    from .indexing_lifecycle import RepositoryIndex
    from .model import SyncResult


class WatchLeaseHeldError(RuntimeError):
    """Raised when another live watcher already owns continuity authority."""


class WatchLeaseLostError(RuntimeError):
    """Raised when a watcher tries to publish after losing its fence."""


@dataclass(slots=True)
class _IndexWatchSession:
    """Mutable reconciliation state shared by watcher callbacks and the loop."""

    index: RepositoryIndex
    on_update: Callable[[SyncResult, list[str]], None] | None
    tracker: ChangeTracker = field(default_factory=ChangeTracker)
    update_lock: threading.RLock = field(default_factory=threading.RLock)
    owner: str = field(default_factory=lambda: uuid.uuid4().hex)
    fence: int | None = None
    covered_generation: int | None = None
    synchronize: Callable[[], bool] | None = None
    _barrier_in_progress: bool = False

    def _record(
        self, *, fence: int, active: bool, snapshot: ChangeSnapshot | None = None
    ) -> WatchContinuityRecord:
        return watch_record_from_snapshot(
            self.tracker.snapshot() if snapshot is None else snapshot,
            owner=self.owner,
            fence=fence,
            heartbeat_unix=time.time(),
            active=active,
            codemap_generation=(
                self.index.store.generation()
                if self.covered_generation is None
                else self.covered_generation
            ),
        )

    def acquire(self) -> None:
        with self.update_lock:
            # A new claim cannot inherit any previous watcher's continuity.
            self.covered_generation = None
            self.tracker.mark_unknown("watcher lease acquired")
            for _ in range(8):
                raw = self.index.store.meta(WATCH_CONTINUITY_META)
                current = WatchContinuityRecord.from_json(raw)
                if current is not None and current.lease_live():
                    raise WatchLeaseHeldError(
                        "CodeMap watch continuity is already owned by "
                        f"{current.owner} (fence {current.fence})"
                    )
                fence = 1 if current is None else current.fence + 1
                record = self._record(fence=fence, active=True)
                if self.index.store.compare_and_set_meta(
                    WATCH_CONTINUITY_META,
                    expected=raw,
                    value=record.to_json(),
                ):
                    self.fence = fence
                    return
            raise RuntimeError("CodeMap watch continuity authority changed repeatedly")

    def _owned_record(
        self, *, active: bool = True
    ) -> tuple[str | None, WatchContinuityRecord]:
        if self.fence is None:
            raise RuntimeError("CodeMap watch continuity lease is not acquired")
        raw = self.index.store.meta(WATCH_CONTINUITY_META)
        current = WatchContinuityRecord.from_json(raw)
        if (
            current is None
            or current.owner != self.owner
            or current.fence != self.fence
            or (active and not current.active)
        ):
            raise WatchLeaseLostError(
                "CodeMap watch continuity lease was replaced by another owner"
            )
        return raw, current

    def _covers_generation(self, current: WatchContinuityRecord) -> bool:
        return (
            current.lease_live()
            and self.covered_generation is not None
            and current.codemap_generation == self.covered_generation
            and self.index.store.generation() == self.covered_generation
            and current.observation.state is not ObservationState.UNKNOWN
            and current.observation.has_complete_path_set
        )

    def publish(
        self, *, active: bool = True, reconciled: bool = False
    ) -> WatchContinuityRecord:
        with self.update_lock:
            raw, current = self._owned_record(active=active)
            generation_covered = (
                self.covered_generation is not None
                and self.index.store.generation() == self.covered_generation
            )
            with self.tracker.publication_snapshot() as snapshot:
                if (
                    active
                    and snapshot.state is ObservationState.CLEAN
                    and (
                        not generation_covered
                        or not (reconciled or current.lease_live())
                    )
                ):
                    self.tracker.mark_unknown("CodeMap continuity is not covered")
                    snapshot = self.tracker.snapshot()
                record = self._record(
                    fence=current.fence, active=active, snapshot=snapshot
                )
                if not self.index.store.compare_and_set_meta(
                    WATCH_CONTINUITY_META, expected=raw, value=record.to_json()
                ):
                    raise WatchLeaseLostError(
                        "CodeMap watch continuity changed while publishing"
                    )
                return record

    def release(self) -> None:
        if self.fence is None:
            return
        try:
            self.publish(active=False)
        except WatchLeaseLostError:
            pass

    def _publish_after_barrier(self, *, reconciled: bool = False) -> None:
        # Native barrier draining can synchronously invoke another reconciliation.
        # That callback may update the generation, but the outer barrier alone
        # publishes the resulting clean observation after draining finishes.
        if self._barrier_in_progress:
            return
        if self.synchronize is not None:
            self._barrier_in_progress = True
            try:
                available = self.synchronize()
            finally:
                self._barrier_in_progress = False
            if not available:
                self.tracker.mark_unknown("watcher request barrier unavailable")
        self.publish(reconciled=reconciled)

    def reconcile(self, paths: list[str]) -> None:
        with self.update_lock:
            _, current = self._owned_record()
            snapshot = self.tracker.snapshot()
            observation = self._record(
                fence=current.fence, active=True, snapshot=snapshot
            ).observation
            incremental = (
                self._covers_generation(current)
                and observation.can_incrementally_reconcile
                and set(paths) == set(observation.dirty_paths)
                and len(paths) == observation.dirty_path_count
            )
            if not incremental and snapshot.state is not ObservationState.UNKNOWN:
                self.tracker.mark_unknown("watcher path coverage not proven")
                snapshot = self.tracker.snapshot()
            # Publish the untrusted/dirty state before discovery so failed syncs
            # cannot leave the previous clean watch record authorizing freshness.
            record = self.publish()
            result = self.index.sync(
                paths if incremental else None, _expected_watch=record
            )
            if result.skipped:
                self.covered_generation = None
                self.tracker.mark_unknown("CodeMap reconciliation skipped inputs")
                self._publish_after_barrier()
            else:
                self.covered_generation = result.generation
                self.tracker.mark_reconciled(expected_generation=snapshot.generation)
                self._publish_after_barrier(reconciled=True)
            if self.on_update is not None:
                self.on_update(result, paths)

    def refresh_state(self) -> None:
        with self.update_lock:
            _, current = self._owned_record()
            snapshot = self.tracker.snapshot()
            if (
                not self._covers_generation(current)
                or snapshot.state is not ObservationState.CLEAN
            ):
                self.reconcile(list(snapshot.paths))
                return
            self._publish_after_barrier()


class IndexWatchMixin:
    """Foreground CodeMap watch orchestration over repository sync authority."""

    def watch_forever(
        self,
        *,
        debounce_seconds: float = 0.05,
        on_update: Callable[[SyncResult, list[str]], None] | None = None,
    ) -> None:
        """Maintain CodeMap incrementally in a separate foreground process.

        Watcher loss/overflow is fail-safe: the control loop observes UNKNOWN
        and performs a full reconciliation. Parser work stays outside the
        identity daemon and therefore outside identity's latency-critical path.
        """

        if TYPE_CHECKING:
            self = cast("RepositoryIndex", self)
        session = _IndexWatchSession(self, on_update)
        session.acquire()
        watcher = None
        try:
            exclude = []
            try:
                state_rel = self.state_dir.relative_to(self.workspace).as_posix()
            except ValueError:
                pass
            else:
                exclude.append(state_rel)
            exclude.append(".git")
            watcher = create_default_watcher(
                self.workspace,
                session.reconcile,
                debounce_seconds=debounce_seconds,
                change_tracker=session.tracker,
                exclude_relative_paths=exclude,
            )
            session.synchronize = watcher.synchronize
            watcher.start()
            # Observer starts first so the cold scan has no uncovered gap.
            session.reconcile([])

            while True:
                time.sleep(0.5)
                session.refresh_state()
        except KeyboardInterrupt:
            return
        finally:
            if watcher is not None:
                watcher.stop()
            session.tracker.mark_unknown("watcher stopped")
            session.release()
