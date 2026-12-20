"""Bounded contributing-path freshness for task authority observations."""

from __future__ import annotations

from collections.abc import Iterable
from typing import TYPE_CHECKING, cast

if TYPE_CHECKING:
    from .repository_tasks import RepositoryTasks


class TaskFreshnessMixin:
    def prepare(
        self, task: str, limit: int, *, probe_on_miss: bool = True
    ) -> tuple[str, ...]:
        if TYPE_CHECKING:
            self = cast("RepositoryTasks", self)
        if not isinstance(task, str) or type(limit) is not int or limit < 1:
            return ()
        if self.reads.depth > 0 or self.store.meta("sync.build_state") == "BUILDING":
            return ()
        self.index.reconcile_partial_discovery()
        generation = self.store.generation()
        key = (generation, task, int(limit))
        cached, retrieval_recent = self.search.retrieval_freshness_inputs(task, limit)
        authority_paths = self._task_authority_paths_cache.get(key, ())
        # Results remain limit-specific. A previously observed contributor
        # can return under any projection of the same task.
        recent = self._task_recent_authority_paths.get(task, ())
        if cached is None and not authority_paths and probe_on_miss:
            # Cache/history pressure must not make an old task permanently weaker
            # than cold truth. Authority-producing decisions may probe canonical
            # retrieval before their decision session opens; this remains read-only
            # evidence selection. Task evidence deliberately does not use this path:
            # it owns an independent closing freshness fence and must preserve the
            # selected stale evidence rather than silently reselect it.
            cached = self.search._find_task_evidence_impl(
                task, limit=limit, ensure_ready=False
            )

        active_paths = cached.contributor_paths() if cached else set()
        active_paths.update(authority_paths)
        # A previous window can include an indexed file that disappeared
        # outside this one. Already retired paths must not trigger discovery.
        active_paths.update(self.store.file_rows(set(recent) - active_paths))
        active_stale = tuple(
            sorted(path for path in active_paths if not self.index.is_current(path))
        )
        if active_stale:
            self._remember_recent_paths(task, active_stale)
        self.source.reconcile_contributors(active_stale)
        restored = self.source.reconcile_restored_contributors(
            sorted({*recent, *retrieval_recent, *active_stale})
        )
        self.index.reconcile_new_files()
        return tuple(sorted({*active_stale, *restored}))

    def _remember_recent_paths(self, task: str, paths: Iterable[str]) -> None:
        if TYPE_CHECKING:
            self = cast("RepositoryTasks", self)
        recent = self._task_recent_authority_paths
        if task not in recent and len(recent) >= 256:
            recent.clear()
        recent[task] = tuple(sorted({*recent.get(task, ()), *paths}))

    def remember_paths(self, task: str, paths: Iterable[str], *, limit: int) -> None:
        """Retain supplied contributing paths for later freshness checks only."""
        if TYPE_CHECKING:
            self = cast("RepositoryTasks", self)
        authority_paths = set(paths)
        generation = self.store.generation()
        if len(self._task_authority_paths_cache) >= 256:
            self._task_authority_paths_cache = {
                key: value
                for key, value in self._task_authority_paths_cache.items()
                if key[0] == generation
            }
            if len(self._task_authority_paths_cache) >= 256:
                self._task_authority_paths_cache.clear()
        self._task_authority_paths_cache[(generation, task, int(limit))] = tuple(
            sorted(authority_paths)
        )
        self._remember_recent_paths(task, authority_paths)
