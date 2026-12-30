from __future__ import annotations

import importlib
from collections.abc import Callable
from types import SimpleNamespace
from typing import TYPE_CHECKING

from hashmarks.codemap import CodeMap
from hashmarks.codemap.watch_continuity import (
    WATCH_CONTINUITY_META,
    WatchContinuityRecord,
)

if TYPE_CHECKING:
    import types
    from pathlib import Path

    import pytest

    from hashmarks.codemap.model import SyncResult
    from hashmarks.observation import ChangeTracker


class _FakeWatcher:
    def __init__(self, events: list[str]) -> None:
        self._events = events

    def start(self) -> None:
        self._events.append("watcher-start")

    def synchronize(self) -> bool:
        self._events.append("watcher-synchronize")
        return True

    def stop(self) -> None:
        self._events.append("watcher-stop")


def _watch_owner(codemap: CodeMap) -> types.ModuleType:
    return importlib.import_module(codemap.index.watch_forever.__module__)


def _watch_record(codemap: CodeMap) -> WatchContinuityRecord:
    record = WatchContinuityRecord.from_json(codemap.store.meta(WATCH_CONTINUITY_META))
    assert record is not None
    return record


def test_watch_forever_starts_observer_before_initial_sync_and_stops_cleanly(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    events: list[str] = []
    updates: list[tuple[SyncResult, list[str]]] = []

    with CodeMap(tmp_path, state_dir=tmp_path / ".codemap-state") as codemap:
        owner = _watch_owner(codemap)

        def fake_factory(
            root: Path,
            callback: Callable[..., object],
            *,
            debounce_seconds: float,
            change_tracker: ChangeTracker,
            exclude_relative_paths: list[str],
        ) -> _FakeWatcher:

            del root, callback, debounce_seconds, change_tracker
            excluded = set(exclude_relative_paths)
            assert ".codemap-state" in excluded
            assert ".git" in excluded
            assert ".fastidentity" not in excluded
            events.append("watcher-factory")
            return _FakeWatcher(events)

        real_sync = codemap.index.sync

        def fake_sync(
            paths: list[str] | None = None,
            *,
            _expected_watch: WatchContinuityRecord | None = None,
        ) -> SyncResult:
            events.append("sync-full" if paths is None else f"sync:{paths}")
            return real_sync(paths, _expected_watch=_expected_watch)

        def stop_after_initial(_seconds: float) -> None:
            raise KeyboardInterrupt

        monkeypatch.setattr(owner, "create_default_watcher", fake_factory)
        monkeypatch.setattr(
            owner,
            "time",
            SimpleNamespace(time=owner.time.time, sleep=stop_after_initial),
        )
        monkeypatch.setattr(codemap.index, "sync", fake_sync)

        codemap.index.watch_forever(
            debounce_seconds=0.01,
            on_update=lambda result, paths: updates.append((result, list(paths))),
        )

        assert events == [
            "watcher-factory",
            "watcher-start",
            "sync-full",
            "watcher-synchronize",
            "watcher-stop",
        ]
        assert [paths for _, paths in updates] == [[]]
        assert updates[0][0].build_state == "COMPLETE"
        record = _watch_record(codemap)
        assert record.active is False
        assert record.observation.state.value == "unknown"
        assert record.observation.reason == "watcher stopped"
        assert codemap.store.meta("watcher_state") is None
        assert codemap.store.meta("watcher_pid") is None


def test_watch_forever_unknown_observation_forces_full_reconciliation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    events: list[str] = []
    updates: list[tuple[SyncResult, list[str]]] = []
    tracker: ChangeTracker | None = None

    with CodeMap(tmp_path, state_dir=tmp_path / ".codemap-state") as codemap:
        owner = _watch_owner(codemap)

        def fake_factory(
            root: Path,
            update_callback: Callable[..., object],
            *,
            debounce_seconds: float,
            change_tracker: ChangeTracker,
            exclude_relative_paths: list[str],
        ) -> _FakeWatcher:
            nonlocal tracker
            del root, update_callback, debounce_seconds, exclude_relative_paths
            tracker = change_tracker
            return _FakeWatcher(events)

        sync_calls: list[object] = []

        real_sync = codemap.index.sync

        def fake_sync(
            paths: list[str] | None = None,
            *,
            _expected_watch: WatchContinuityRecord | None = None,
        ) -> SyncResult:
            sync_calls.append(paths)
            return real_sync(paths, _expected_watch=_expected_watch)

        sleeps = 0

        def drive_unknown_then_stop(_seconds: float) -> None:
            nonlocal sleeps
            sleeps += 1
            assert tracker is not None
            if sleeps == 1:
                tracker.mark_unknown("test observation gap")
                return
            raise KeyboardInterrupt

        monkeypatch.setattr(owner, "create_default_watcher", fake_factory)
        monkeypatch.setattr(
            owner,
            "time",
            SimpleNamespace(time=owner.time.time, sleep=drive_unknown_then_stop),
        )
        monkeypatch.setattr(codemap.index, "sync", fake_sync)

        codemap.index.watch_forever(
            debounce_seconds=0.01,
            on_update=lambda result, paths: updates.append((result, list(paths))),
        )

        assert sync_calls == [None, None]
        assert [paths for _, paths in updates] == [[], []]
        assert all(result.build_state == "COMPLETE" for result, _ in updates)
        record = _watch_record(codemap)
        assert record.active is False
        assert record.observation.state.value == "unknown"
        assert record.observation.reason == "watcher stopped"


def test_watch_forever_incremental_callback_reconciles_observed_paths(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    updates: list[tuple[SyncResult, list[str]]] = []
    captured_callback = None
    tracker: ChangeTracker | None = None
    external_state = tmp_path.parent / f"{tmp_path.name}-state"

    with CodeMap(tmp_path, state_dir=external_state) as codemap:
        owner = _watch_owner(codemap)

        def fake_factory(
            root: Path,
            update_callback: Callable[..., object],
            *,
            debounce_seconds: float,
            change_tracker: ChangeTracker,
            exclude_relative_paths: list[str],
        ) -> _FakeWatcher:

            nonlocal captured_callback, tracker
            del root, debounce_seconds
            captured_callback = update_callback
            tracker = change_tracker
            assert set(exclude_relative_paths) == {".git"}
            return _FakeWatcher([])

        sync_calls: list[object] = []

        real_sync = codemap.index.sync

        def fake_sync(
            paths: list[str] | None = None,
            *,
            _expected_watch: WatchContinuityRecord | None = None,
        ) -> SyncResult:
            sync_calls.append(paths)
            return real_sync(paths, _expected_watch=_expected_watch)

        def drive_update_then_stop(_seconds: float) -> None:
            if len(sync_calls) == 1:
                assert captured_callback is not None and tracker is not None
                (tmp_path / "src").mkdir()
                (tmp_path / "src/owner.py").write_text("def added(): pass\n")
                tracker.mark_dirty(["src/owner.py"])
                captured_callback(["src/owner.py"])
                return
            raise KeyboardInterrupt

        monkeypatch.setattr(owner, "create_default_watcher", fake_factory)
        monkeypatch.setattr(
            owner,
            "time",
            SimpleNamespace(time=owner.time.time, sleep=drive_update_then_stop),
        )
        monkeypatch.setattr(codemap.index, "sync", fake_sync)

        codemap.index.watch_forever(
            on_update=lambda result, paths: updates.append((result, list(paths)))
        )

        assert codemap.store.symbol("added")
    assert sync_calls == [None, ["src/owner.py"]]
    assert [paths for _, paths in updates] == [[], ["src/owner.py"]]
    assert updates[-1][0].discovered == 1
