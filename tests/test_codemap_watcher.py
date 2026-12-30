from __future__ import annotations

import os
import subprocess
import sys
import threading
import time
from dataclasses import replace
from pathlib import Path
from typing import TYPE_CHECKING, Protocol
from unittest.mock import Mock, patch

import pytest
from contract_assertions import assert_object

from hashmarks.codemap import CodeMap
from hashmarks.codemap.index_watch import (
    WatchLeaseHeldError,
    WatchLeaseLostError,
    _IndexWatchSession,
)
from hashmarks.codemap.watch_continuity import (
    WATCH_CONTINUITY_META,
    WatchContinuityRecord,
)
from hashmarks.observation import ObservationState
from hashmarks.watcher import (
    _IN_IGNORED,
    _IN_Q_OVERFLOW,
    _INOTIFY_EVENT,
    NativeLinuxBatchWatcher,
)

if TYPE_CHECKING:
    from collections.abc import Iterable

    from hashmarks.codemap.model import SyncResult


def _write_repo(root: Path) -> None:
    (root / "src").mkdir(parents=True, exist_ok=True)
    (root / "tests").mkdir(parents=True, exist_ok=True)
    (root / "src" / "auth.py").write_text(
        """from src.users import User

class AuthService:
    def login(self, name: str) -> User:
        return User(name)
""",
        encoding="utf-8",
    )
    (root / "src" / "users.py").write_text(
        """class User:
    def __init__(self, name: str):
        self.name = name
""",
        encoding="utf-8",
    )
    (root / "tests" / "test_auth.py").write_text(
        """from src.auth import AuthService

def test_login():
    assert AuthService().login('a').name == 'a'
""",
        encoding="utf-8",
    )


def _wait_for_clean_map(workspace: Path, *, symbol: str | None = None) -> bool:
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        with CodeMap(workspace) as reader:
            status = reader.views.status()
            symbol_ready = symbol is None or bool(reader.store.symbol(symbol))
            files_ready = symbol is not None or status["files"] == 3
            if (
                assert_object(status["watcher"])["state"] == "clean"
                and symbol_ready
                and files_ready
            ):
                return True
        time.sleep(0.03)
    return False


class _WatcherProcess(Protocol):
    def poll(self) -> int | None: ...
    def send_signal(self, signal: int, /) -> None: ...
    def wait(self, timeout: float) -> int: ...
    def kill(self) -> None: ...


def _stop_watcher(proc: _WatcherProcess) -> None:
    if proc.poll() is not None:
        return
    proc.send_signal(2)
    try:
        proc.wait(timeout=3)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait(timeout=3)


class _TimeoutProcess:
    def __init__(self) -> None:
        self.calls: list[tuple[object, ...]] = []
        self.wait_count = 0

    def poll(self) -> int | None:
        self.calls.append(("poll",))
        return None

    def send_signal(self, signal: int) -> None:
        self.calls.append(("send_signal", signal))

    def wait(self, timeout: float) -> int:
        self.calls.append(("wait", timeout))
        self.wait_count += 1
        if self.wait_count == 1:
            raise subprocess.TimeoutExpired("watcher", timeout)
        return 0

    def kill(self) -> None:
        self.calls.append(("kill",))


class _ExitedProcess(_TimeoutProcess):
    def poll(self) -> int | None:
        self.calls.append(("poll",))
        return 0


def test_watcher_shutdown_is_bounded_and_kills_after_timeout() -> None:
    proc = _TimeoutProcess()

    _stop_watcher(proc)

    assert proc.calls == [
        ("poll",),
        ("send_signal", 2),
        ("wait", 3),
        ("kill",),
        ("wait", 3),
    ]


def test_watcher_shutdown_does_nothing_after_process_exit() -> None:
    proc = _ExitedProcess()

    _stop_watcher(proc)

    assert proc.calls == [("poll",)]


def test_watcher_continuity_is_one_atomic_freshness_authority(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _write_repo(tmp_path)
    state = tmp_path / ".state"
    with CodeMap(
        tmp_path,
        state_dir=state,
        artifact_db=tmp_path / "artifacts.sqlite3",
    ) as codemap:
        codemap.index.sync()
        monkeypatch.setattr(codemap._observation_source, "observe", lambda: None)
        session = _IndexWatchSession(codemap.index, None)
        session.acquire()
        session.reconcile([])

        items = dict(codemap.store.meta_items(prefix="watcher"))
        assert set(items) == {WATCH_CONTINUITY_META}
        record = WatchContinuityRecord.from_json(items[WATCH_CONTINUITY_META])
        assert record is not None
        assert record.fence == session.fence
        assert record.observation.state.value == "clean"
        assert record.codemap_generation == codemap.store.generation()

        codemap.store.set_meta("watcher_pid", "999999")
        codemap.store.set_meta("watcher_state", "dirty")
        codemap.store.set_meta("watcher_heartbeat_unix", "0")
        status = codemap.views.status()
        assert status["daemon_generation_changed"] is False
        assert assert_object(status["watcher"])["state"] == "clean"
        assert assert_object(status["watcher"])["fence"] == session.fence

        session.tracker.mark_dirty(["src/auth.py"])
        session.publish()
        assert codemap.views.status()["daemon_generation_changed"] is True

        session.tracker.mark_unknown("synthetic overflow")
        session.publish()
        status = codemap.views.status()
        assert status["daemon_generation_changed"] is None
        assert assert_object(status["watcher"])["state"] == "unknown"
        assert assert_object(status["watcher"])["reason"] == "synthetic overflow"


def test_clean_watcher_observation_only_covers_its_published_codemap_generation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _write_repo(tmp_path)
    with CodeMap(
        tmp_path,
        state_dir=tmp_path / ".state",
        artifact_db=tmp_path / "artifacts.sqlite3",
    ) as codemap:
        codemap.index.sync()
        monkeypatch.setattr(codemap._observation_source, "observe", lambda: None)
        session = _IndexWatchSession(codemap.index, None)
        session.acquire()
        session.reconcile([])
        assert codemap.views.status()["daemon_generation_changed"] is False

        with codemap.store.publication_transaction():
            codemap.store.bump_generation()

        status = codemap.views.status()
        assert status["daemon_generation_changed"] is None
        assert (
            assert_object(status["watcher"])["codemap_generation"]
            != status["generation"]
        )


def test_inactive_watcher_observation_cannot_authorize_current_state(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _write_repo(tmp_path)
    with CodeMap(
        tmp_path,
        state_dir=tmp_path / ".state",
        artifact_db=tmp_path / "artifacts.sqlite3",
    ) as codemap:
        codemap.index.sync()
        monkeypatch.setattr(codemap._observation_source, "observe", lambda: None)
        session = _IndexWatchSession(codemap.index, None)
        session.acquire()
        session.reconcile([])
        session.publish(active=False)

        status = codemap.views.status()
        assert status["daemon_generation_changed"] is None
        assert assert_object(status["watcher"])["active"] is False
        assert assert_object(status["watcher"])["pid"] is None


def test_second_live_watcher_cannot_claim_continuity_authority(
    tmp_path: Path,
) -> None:
    _write_repo(tmp_path)
    with CodeMap(
        tmp_path,
        state_dir=tmp_path / ".state",
        artifact_db=tmp_path / "artifacts.sqlite3",
    ) as codemap:
        codemap.index.sync()
        first = _IndexWatchSession(codemap.index, None)
        first.acquire()
        second = _IndexWatchSession(codemap.index, None)

        with pytest.raises(WatchLeaseHeldError, match="already owned"):
            second.acquire()

        record = WatchContinuityRecord.from_json(
            codemap.store.meta(WATCH_CONTINUITY_META)
        )
        assert record is not None
        assert record.owner == first.owner
        assert record.fence == first.fence
        first.release()


def test_replacement_fence_blocks_stale_clean_overwrite(
    tmp_path: Path,
) -> None:
    _write_repo(tmp_path)
    with CodeMap(
        tmp_path,
        state_dir=tmp_path / ".state",
        artifact_db=tmp_path / "artifacts.sqlite3",
    ) as codemap:
        codemap.index.sync()
        first = _IndexWatchSession(codemap.index, None)
        first.acquire()
        first.reconcile([])

        first_record = WatchContinuityRecord.from_json(
            codemap.store.meta(WATCH_CONTINUITY_META)
        )
        assert first_record is not None
        expired = WatchContinuityRecord(
            owner=first_record.owner,
            fence=first_record.fence,
            pid=first_record.pid,
            heartbeat_unix=0.0,
            active=True,
            codemap_generation=first_record.codemap_generation,
            observation=first_record.observation,
        )
        codemap.store.set_meta(WATCH_CONTINUITY_META, expired.to_json())

        replacement = _IndexWatchSession(codemap.index, None)
        assert replacement.tracker.mark_reconciled(expected_generation=0)
        replacement.tracker.mark_dirty(["src/auth.py"])
        replacement.acquire()

        replacement_record = WatchContinuityRecord.from_json(
            codemap.store.meta(WATCH_CONTINUITY_META)
        )
        assert replacement_record is not None
        assert replacement_record.owner == replacement.owner
        assert replacement_record.fence == first_record.fence + 1
        assert replacement_record.observation.state is ObservationState.UNKNOWN

        with pytest.raises(WatchLeaseLostError, match="replaced"):
            first.publish()

        first.release()
        final_record = WatchContinuityRecord.from_json(
            codemap.store.meta(WATCH_CONTINUITY_META)
        )
        assert final_record == replacement_record
        replacement.release()


def test_released_watcher_advances_fence_on_next_claim(tmp_path: Path) -> None:
    _write_repo(tmp_path)
    with CodeMap(
        tmp_path,
        state_dir=tmp_path / ".state",
        artifact_db=tmp_path / "artifacts.sqlite3",
    ) as codemap:
        codemap.index.sync()
        first = _IndexWatchSession(codemap.index, None)
        first.acquire()
        first_fence = first.fence
        first.release()

        second = _IndexWatchSession(codemap.index, None)
        second.acquire()
        assert first_fence is not None
        assert second.fence == first_fence + 1
        second.release()


def test_codemap_watcher_keeps_map_hot_without_identity_daemon(tmp_path: Path) -> None:
    if not sys.platform.startswith("linux"):
        pytest.skip("native watcher regression is Linux-specific")
    _write_repo(tmp_path)
    source_root = Path(__file__).parents[1]
    proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "hashmarks.cli",
            "--workspace",
            str(tmp_path),
            "map",
            "watch",
            "--debounce",
            "0.01",
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        text=True,
        env={**os.environ, "PYTHONPATH": str(source_root)},
    )
    try:
        if not _wait_for_clean_map(tmp_path):
            pytest.fail(
                f"CodeMap watcher did not become ready (returncode={proc.returncode})"
            )

        auth = tmp_path / "src" / "auth.py"
        auth.write_text(
            auth.read_text(encoding="utf-8")
            + "\ndef watcher_added():\n    return True\n",
            encoding="utf-8",
        )
        if not _wait_for_clean_map(tmp_path, symbol="watcher_added"):
            pytest.fail("CodeMap watcher did not incrementally index the changed file")
    finally:
        _stop_watcher(proc)


@pytest.mark.parametrize(
    "gap", ["unknown", "incomplete", "over-bound", "expired", "generation"]
)
def test_watcher_reconciles_missed_edit_and_deletion(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, gap: str
) -> None:
    workspace = tmp_path / "repo"
    workspace.mkdir()
    _write_repo(workspace)
    with CodeMap(workspace, state_dir=tmp_path / "state") as cm:
        monkeypatch.setattr(cm._observation_source, "observe", lambda: None)
        session = _IndexWatchSession(cm.index, None)
        session.acquire()
        session.reconcile([])
        (workspace / "src/auth.py").write_text("def replaced(): return 1\n")
        (workspace / "src/users.py").unlink()
        if gap == "unknown":
            observer = NativeLinuxBatchWatcher(
                workspace, session.reconcile, change_tracker=session.tracker
            )
            observer._process_data(_INOTIFY_EVENT.pack(1, _IN_Q_OVERFLOW, 0, 0))
        elif gap == "incomplete":
            session.tracker.mark_dirty(["src/auth.py", "src/users.py"])
        elif gap == "over-bound":
            session.tracker.mark_dirty(
                ["src/auth.py", *(f"unused{i}.py" for i in range(1000))]
            )
        elif gap == "expired":
            record = cm.index.watch_continuity()
            assert record is not None
            cm.store.set_meta(
                WATCH_CONTINUITY_META, replace(record, heartbeat_unix=0.0).to_json()
            )
            session.tracker.mark_dirty(["src/auth.py"])
        else:
            with cm.store.publication_transaction():
                cm.store.bump_generation()
            session.tracker.mark_dirty(["src/auth.py"])
        with patch.object(cm.index, "sync", wraps=cm.index.sync) as sync:
            session.reconcile(["src/auth.py"])
            assert sync.call_count == 1
            assert sync.call_args.args[0] is None
        _assert_reconciled_repository(cm, workspace, tmp_path / "clean")
        session.release()


def _assert_reconciled_repository(
    cm: CodeMap, workspace: Path, clean_state: Path
) -> None:
    record = cm.index.watch_continuity()
    assert record is not None and record.observation.state is ObservationState.CLEAN
    assert cm.store.file_row("src/users.py") is None
    assert cm.store.symbol("replaced")
    with CodeMap(workspace, state_dir=clean_state) as clean:
        clean.index.sync()
        assert cm.store.meta("workspace_fingerprint") == clean.store.meta(
            "workspace_fingerprint"
        )
        assert cm.store.symbols_for_path("src/auth.py") == clean.store.symbols_for_path(
            "src/auth.py"
        )


@pytest.mark.parametrize("gap", ["missing", "malformed", "nonfinite", "superseded"])
def test_restart_after_lost_fence_requires_full_scan(tmp_path: Path, gap: str) -> None:
    workspace = tmp_path / "repo"
    workspace.mkdir()
    _write_repo(workspace)
    state = tmp_path / "state"
    with CodeMap(workspace, state_dir=state) as cm:
        old = _IndexWatchSession(cm.index, None)
        old.acquire()
        old.reconcile([])
        assert cm.store.symbol("AuthService")
        (workspace / "src/auth.py").write_text("def replaced(): return 1\n")
        (workspace / "src/users.py").unlink()
        record = cm.index.watch_continuity()
        assert record is not None
        if gap == "missing":
            cm.store.set_meta(WATCH_CONTINUITY_META, "")
        elif gap == "malformed":
            cm.store.set_meta(WATCH_CONTINUITY_META, "not-json")
        elif gap == "nonfinite":
            cm.store.set_meta(
                WATCH_CONTINUITY_META,
                replace(record, heartbeat_unix=float("nan")).to_json(),
            )
        else:
            cm.store.set_meta(
                WATCH_CONTINUITY_META,
                replace(record, owner="replacement", heartbeat_unix=0.0).to_json(),
            )
        old.tracker.mark_dirty(["src/auth.py"])
        with patch.object(cm.index, "sync", wraps=cm.index.sync) as sync:
            with pytest.raises(WatchLeaseLostError):
                old.reconcile(["src/auth.py"])
            sync.assert_not_called()
        old.release()
    with CodeMap(workspace, state_dir=state) as cm:
        new = _IndexWatchSession(cm.index, None)
        new.acquire()
        assert new.tracker.snapshot().state is ObservationState.UNKNOWN
        with patch.object(cm.index, "sync", wraps=cm.index.sync) as sync:
            new.reconcile(["src/auth.py"])
            assert sync.call_count == 1 and sync.call_args.args[0] is None
        _assert_reconciled_repository(cm, workspace, tmp_path / "clean")
        new.release()


def test_failed_full_sync_never_renews_clean_continuity(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    workspace = tmp_path / "repo"
    workspace.mkdir()
    _write_repo(workspace)
    with CodeMap(workspace, state_dir=tmp_path / "state") as cm:
        monkeypatch.setattr(cm._observation_source, "observe", lambda: None)
        session = _IndexWatchSession(cm.index, None)
        session.acquire()
        session.reconcile([])
        generation = cm.store.generation()
        (workspace / "src/auth.py").write_text("def replaced(): return 1\n")
        (workspace / "src/users.py").unlink()
        session.tracker.mark_unknown("missed events")
        with patch.object(
            cm.index,
            "_sync_index_discovered",
            side_effect=RuntimeError("scan interrupted"),
        ):
            with pytest.raises(RuntimeError, match="scan interrupted"):
                session.refresh_state()
        assert cm.store.generation() == generation
        assert cm.store.symbol("AuthService")
        assert cm.store.file_row("src/users.py") is not None
        assert cm.views.status()["daemon_generation_changed"] is None
        session.refresh_state()
        _assert_reconciled_repository(cm, workspace, tmp_path / "clean")
        session.release()


def test_full_scan_cannot_absorb_newer_unknown_observation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    workspace = tmp_path / "repo"
    workspace.mkdir()
    _write_repo(workspace)
    with CodeMap(workspace, state_dir=tmp_path / "state") as cm:
        monkeypatch.setattr(cm._observation_source, "observe", lambda: None)
        session = _IndexWatchSession(cm.index, None)
        session.acquire()
        real_sync = cm.index.sync

        def interrupted_scan(
            paths: list[str] | None = None,
            *,
            _expected_watch: WatchContinuityRecord | None = None,
        ) -> SyncResult:
            result = real_sync(paths, _expected_watch=_expected_watch)
            (workspace / "src/auth.py").write_text("def replaced(): return 1\n")
            (workspace / "src/users.py").unlink()
            session.tracker.mark_unknown("newer interrupted tracking")
            return result

        with patch.object(cm.index, "sync", side_effect=interrupted_scan):
            session.reconcile([])
        assert cm.views.status()["daemon_generation_changed"] is None
        assert session.tracker.snapshot().state is ObservationState.UNKNOWN
        session.refresh_state()
        _assert_reconciled_repository(cm, workspace, tmp_path / "clean")
        session.release()


def test_watcher_heartbeat_does_not_transfer_generation_coverage(
    tmp_path: Path,
) -> None:
    workspace = tmp_path / "repo"
    workspace.mkdir()
    _write_repo(workspace)
    with CodeMap(workspace, state_dir=tmp_path / "state") as cm:
        session = _IndexWatchSession(cm.index, None)
        session.acquire()
        session.reconcile([])
        (workspace / "src/auth.py").write_text("def replaced(): return 1\n")
        (workspace / "src/users.py").unlink()
        # Explicit caller paths retain their bounded meaning, even when the
        # watch process did not observe the edit or deletion.
        with patch.object(
            cm.index, "_sync_discovery", wraps=cm.index._sync_discovery
        ) as scan:
            cm.index.sync(["src/auth.py"])
            assert scan.call_args.args[0] == ["src/auth.py"]
        assert cm.store.file_row("src/users.py") is not None
        with patch.object(cm.index, "sync", wraps=cm.index.sync) as sync:
            session.refresh_state()
            assert sync.call_count == 1 and sync.call_args.args[0] is None
        _assert_reconciled_repository(cm, workspace, tmp_path / "clean")
        session.release()


def test_unavailable_barrier_cannot_publish_current_after_full_scan(
    tmp_path: Path,
) -> None:
    _write_repo(tmp_path)
    with CodeMap(tmp_path) as cm:
        session = _IndexWatchSession(cm.index, None, synchronize=lambda: False)
        session.acquire()
        session.reconcile([])
        assert session.tracker.snapshot().state is ObservationState.UNKNOWN
        record = cm.index.watch_continuity()
        assert (
            record is not None and record.observation.state is ObservationState.UNKNOWN
        )
        with patch.object(cm.index, "sync", wraps=cm.index.sync) as sync:
            session.refresh_state()
            assert sync.call_count == 1 and sync.call_args.args[0] is None
        assert session.tracker.snapshot().state is ObservationState.UNKNOWN
        session.release()


@pytest.mark.parametrize("race", ["fence", "generation"])
def test_watcher_admission_rechecks_lease_inside_publication(
    tmp_path: Path, race: str
) -> None:
    workspace = tmp_path / "repo"
    workspace.mkdir()
    _write_repo(workspace)
    with CodeMap(workspace, state_dir=tmp_path / "state") as cm:
        session = _IndexWatchSession(cm.index, None)
        session.acquire()
        session.reconcile([])
        (workspace / "src/auth.py").write_text("def replaced(): return 1\n")
        (workspace / "src/users.py").unlink()
        session.tracker.mark_dirty(["src/auth.py"])
        real_sync = cm.index.sync

        def raced_sync(
            paths: list[str] | None = None,
            *,
            _expected_watch: WatchContinuityRecord | None = None,
        ) -> SyncResult:
            assert paths == ["src/auth.py"] and _expected_watch is not None
            if race == "fence":
                cm.store.set_meta(
                    WATCH_CONTINUITY_META,
                    replace(
                        _expected_watch, owner="replacement", heartbeat_unix=0.0
                    ).to_json(),
                )
            else:
                with cm.store.publication_transaction():
                    cm.store.bump_generation()
            return real_sync(paths, _expected_watch=_expected_watch)

        with (
            patch.object(cm.index, "sync", side_effect=raced_sync),
            patch.object(
                cm.index, "_sync_discovery", wraps=cm.index._sync_discovery
            ) as discover,
        ):
            if race == "fence":
                with pytest.raises(WatchLeaseLostError):
                    session.reconcile(["src/auth.py"])
                discover.assert_not_called()
                assert cm.store.file_row("src/users.py") is not None
            else:
                session.reconcile(["src/auth.py"])
                assert discover.call_count == 1 and discover.call_args.args[0] is None
        if race == "fence":
            session.release()
            session = _IndexWatchSession(cm.index, None)
            session.acquire()
            session.reconcile([])
        _assert_reconciled_repository(cm, workspace, tmp_path / "clean")
        session.release()


def test_native_lost_root_requires_restart_before_current_publication(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    workspace = tmp_path / "repo"
    workspace.mkdir()
    _write_repo(workspace)
    state = tmp_path / "state"
    with CodeMap(workspace, state_dir=state) as cm:
        monkeypatch.setattr(cm._observation_source, "observe", lambda: None)
        session = _IndexWatchSession(cm.index, None)
        session.acquire()
        session.reconcile([])
        native = NativeLinuxBatchWatcher(
            workspace, session.reconcile, change_tracker=session.tracker
        )
        native._wd_to_rel[1] = ""
        native._rel_to_wd[""] = 1
        native._process_data(_INOTIFY_EVENT.pack(1, _IN_IGNORED, 0, 0))
        monkeypatch.setattr(native, "_fd", 1)
        monkeypatch.setattr(native, "_thread", Mock(is_alive=Mock(return_value=True)))
        monkeypatch.setattr(native, "_drain_ready", lambda: None)
        session.synchronize = native.synchronize
        (workspace / "src/auth.py").write_text("def replaced(): return 1\n")
        (workspace / "src/users.py").unlink()
        with patch.object(cm.index, "sync", wraps=cm.index.sync) as sync:
            session.refresh_state()
            assert sync.call_count == 1 and sync.call_args.args[0] is None
        assert cm.store.symbol("replaced") and cm.store.file_row("src/users.py") is None
        assert cm.views.status()["daemon_generation_changed"] is None
        session.release()
    with CodeMap(workspace, state_dir=state) as cm:
        replacement = _IndexWatchSession(cm.index, None)
        replacement.acquire()
        with patch.object(cm.index, "sync", wraps=cm.index.sync) as sync:
            replacement.reconcile([])
            assert sync.call_count == 1 and sync.call_args.args[0] is None
        _assert_reconciled_repository(cm, workspace, tmp_path / "clean")
        replacement.release()


def test_expired_clean_lease_cannot_be_renewed_by_publication_alone(
    tmp_path: Path,
) -> None:
    _write_repo(tmp_path)
    with CodeMap(tmp_path) as cm:
        session = _IndexWatchSession(cm.index, None)
        session.acquire()
        session.reconcile([])
        record = cm.index.watch_continuity()
        assert record is not None
        cm.store.set_meta(
            WATCH_CONTINUITY_META, replace(record, heartbeat_unix=0.0).to_json()
        )
        session.publish()
        record = cm.index.watch_continuity()
        assert (
            record is not None and record.observation.state is ObservationState.UNKNOWN
        )
        with patch.object(cm.index, "sync", wraps=cm.index.sync) as sync:
            session.refresh_state()
            assert sync.call_count == 1 and sync.call_args.args[0] is None
        session.release()


def _native_barrier_for_session(
    workspace: Path, session: _IndexWatchSession, monkeypatch: pytest.MonkeyPatch
) -> NativeLinuxBatchWatcher:
    native = NativeLinuxBatchWatcher(
        workspace, lambda _paths: None, change_tracker=session.tracker
    )
    monkeypatch.setattr(native, "_fd", 1)
    monkeypatch.setattr(native, "_thread", Mock(is_alive=Mock(return_value=True)))
    monkeypatch.setattr(native, "_drain_ready", lambda: None)
    return native


def test_native_flush_handoff_cannot_hide_dirty_paths_at_heartbeat(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _write_repo(tmp_path)
    with CodeMap(tmp_path) as cm:
        monkeypatch.setattr(cm._observation_source, "observe", lambda: None)
        session = _IndexWatchSession(cm.index, None)
        session.acquire()
        session.reconcile([])
        native = _native_barrier_for_session(tmp_path, session, monkeypatch)
        marking, finish_mark, barrier_started, refresh_done = (
            threading.Event() for _ in range(4)
        )
        real_mark = session.tracker.mark_dirty

        def pause_mark(paths: Iterable[str | Path]) -> None:
            marking.set()
            assert finish_mark.wait(5)
            real_mark(paths)

        def barrier() -> bool:
            barrier_started.set()
            return native.synchronize()

        def refresh() -> None:
            session.refresh_state()
            observed.append(cm.views.status()["daemon_generation_changed"])
            refresh_done.set()

        observed: list[object] = []
        monkeypatch.setattr(session.tracker, "mark_dirty", pause_mark)
        session.synchronize = barrier
        (tmp_path / "src/auth.py").write_text("def changed(): pass\n")
        native._batch.add("src/auth.py")
        flush = threading.Thread(target=native._flush_now)
        heartbeat = threading.Thread(target=refresh)
        flush.start()
        try:
            assert marking.wait(5)
            heartbeat.start()
            assert barrier_started.wait(5)
            # With the dirty mark paused, the earlier implementation could
            # complete its native barrier on an empty batch and publish CLEAN.
            refresh_done.wait(0.5)
        finally:
            finish_mark.set()
            flush.join(5)
            heartbeat.join(5)
        assert not flush.is_alive() and not heartbeat.is_alive()
        assert observed == [True]
        session.release()


def test_heartbeat_serializes_clean_snapshot_with_tracker_publication(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _write_repo(tmp_path)
    with CodeMap(tmp_path) as cm:
        session = _IndexWatchSession(cm.index, None)
        session.acquire()
        session.reconcile([])
        at_cas, finish_cas, dirty_started, dirty_done = (
            threading.Event() for _ in range(4)
        )
        real_cas = cm.store.compare_and_set_meta
        states: list[ObservationState] = []

        def paused_cas(key: str, *, expected: str | None, value: str) -> bool:
            at_cas.set()
            assert finish_cas.wait(5)
            states.append(session.tracker.snapshot().state)
            return real_cas(key, expected=expected, value=value)

        def mark_dirty() -> None:
            dirty_started.set()
            session.tracker.mark_dirty(["src/auth.py"])
            dirty_done.set()

        with monkeypatch.context() as scoped:
            scoped.setattr(cm.store, "compare_and_set_meta", paused_cas)
            heartbeat = threading.Thread(target=session.refresh_state)
            event = threading.Thread(target=mark_dirty)
            heartbeat.start()
            try:
                assert at_cas.wait(5)
                event.start()
                assert dirty_started.wait(5)
                dirty_done.wait(0.5)
            finally:
                finish_cas.set()
                heartbeat.join(5)
                event.join(5)
            assert not heartbeat.is_alive() and not event.is_alive()
        # If dirty publication completed before the clean CAS, the persisted
        # watch record would strengthen an already dirty tracker observation.
        assert states == [ObservationState.CLEAN]
        assert session.tracker.snapshot().state is ObservationState.DIRTY
        session.release()
