"""A complete search of a partial map cannot prove repository uniqueness."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pytest
from contract_assertions import assert_array

from hashmarks import CodeMap
from hashmarks.codemap.index_watch import _IndexWatchSession
from hashmarks.digest import Digest
from hashmarks.file_store import UnstableFileError
from hashmarks.observation import ObservationState, RepositoryObservation


def _repo(root: Path) -> None:
    root.mkdir()
    (root / "a.py").write_text("def calculate_total(x): return x + 1\n")
    (root / "b.py").write_text("def calculate_total(x): return x + 2\n")


def _current(cm: CodeMap, monkeypatch: pytest.MonkeyPatch) -> None:
    def generation_status() -> tuple[int, int, bool]:
        generation = cm.store.generation()
        return generation, generation, False

    monkeypatch.setattr(cm.reads, "generation_status", generation_status)


def _assert_incomplete(cm: CodeMap) -> None:
    found = cm.search.packet("calculate_total")
    assert found["observed_exact_match_count"] == 1
    assert found["freshness"] == "current"
    assert found["completeness"] == "incomplete"
    assert found["uniqueness_evidence"] == "not-admissible"
    assert found["truncated"] is False
    assert "find-discovery-scope-incomplete" in assert_array(found["omissions"])
    assert found["scope_completion_requirements"] == [
        "unscoped repository indexing with no skipped discoveries"
    ]
    empty = cm.search.packet("not_present")
    assert empty["observed_exact_match_count"] == 0
    assert empty["negative_evidence"] == "not-admissible"


def test_member_only_find_keeps_positive_locator_but_not_uniqueness(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root, state = tmp_path / "repo", tmp_path / "state"
    _repo(root)
    with CodeMap(root, state_dir=state) as cm:
        assert cm.index.sync(["a.py"]).indexed == 1
        assert not cm.index.has_discovery_baseline()
    with CodeMap(root, state_dir=state) as cm:
        _current(cm, monkeypatch)
        with patch.object(cm.index, "_discover", wraps=cm.index._discover) as discover:
            _assert_incomplete(cm)
            discover.assert_not_called()
        before = cm.store.generation()
        assert cm.index.sync().indexed == 2
        assert cm.store.generation() > before
        found = cm.search.packet("calculate_total")
        assert found["observed_exact_match_count"] == 2
        assert found["completeness"] == "complete"
        assert found["uniqueness_evidence"] == "not-applicable"
        assert (
            cm.search.packet("not_present")["negative_evidence"]
            == "admissible-within-declared-scope"
        )
        (root / "b.py").write_text("def other_total(x): return x + 2\n")
        assert cm.index.sync(["b.py"]).indexed == 1
        single = cm.search.packet("calculate_total")
        assert single["observed_exact_match_count"] == 1
        assert single["uniqueness_evidence"] == "admissible-within-declared-scope"


def test_skipped_discovered_input_cannot_publish_full_coverage(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root, state = tmp_path / "repo", tmp_path / "state"
    _repo(root)
    with CodeMap(root, state_dir=state) as cm:
        read = cm.file_store.read_bytes_stable

        def unavailable(
            path: str | Path, *, max_attempts: int = 3
        ) -> tuple[bytes, Digest]:
            if Path(path).name == "b.py":
                raise UnstableFileError("controlled unreadable discovered file")
            return read(path, max_attempts=max_attempts)

        with monkeypatch.context() as scoped:
            scoped.setattr(cm.file_store, "read_bytes_stable", unavailable)
            failed = cm.index.sync()
        assert failed.discovered == 2 and failed.indexed == failed.skipped == 1
        assert not cm.index.has_discovery_baseline()
        _current(cm, monkeypatch)
        _assert_incomplete(cm)
        assert cm.index.sync(["a.py"]).indexed == 1
        assert not cm.index.has_discovery_baseline()
        _assert_incomplete(cm)
        assert cm.index.sync().indexed == 2
        assert cm.index.has_discovery_baseline()
        assert cm.search.packet("calculate_total")["observed_exact_match_count"] == 2


def test_old_discovery_token_cannot_certify_unrecorded_skips(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "repo"
    _repo(root)
    with CodeMap(root, state_dir=tmp_path / "state") as cm:
        assert cm.index.sync(["a.py"]).indexed == 1
        old = cm.store.meta("analysis_scope_conformance_identity")
        assert old
        # Legacy full walks could publish this raw identity even when skipping
        # inputs. Existing rows remain visible but the old proof is insufficient.
        cm.store.set_meta("sync.discovery_scope", old)
        assert not cm.index.has_discovery_baseline()
        _current(cm, monkeypatch)
        _assert_incomplete(cm)


def test_scoped_skip_invalidates_previous_coverage_and_current_generation_binding(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "repo"
    _repo(root)
    with CodeMap(root, state_dir=tmp_path / "state") as cm:
        observation = RepositoryObservation(
            state=ObservationState.CLEAN,
            generation=77,
            dirty_paths=(),
            paths_complete=True,
            dirty_path_count=0,
        )
        monkeypatch.setattr(cm._observation_source, "observe", lambda: observation)
        assert cm.index.sync().identity_generation == 77
        assert cm.index.has_discovery_baseline()
        (root / "b.py").write_text("def replacement(x): return x + 3\n")

        def unavailable(
            path: str | Path, *, max_attempts: int = 3
        ) -> tuple[bytes, Digest]:
            raise UnstableFileError("controlled unreadable discovered file")

        with monkeypatch.context() as scoped:
            scoped.setattr(cm.file_store, "read_bytes_stable", unavailable)
            result = cm.index.sync(["b.py"])
        assert result.skipped == 1 and result.identity_generation is None
        assert cm.store.meta("identity_generation") == ""
        assert not cm.index.has_discovery_baseline()
        assert cm.index.sync().identity_generation == 77
        assert cm.index.has_discovery_baseline()


def test_watcher_cannot_mark_skipped_source_generation_clean(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "repo"
    _repo(root)
    with CodeMap(root, state_dir=tmp_path / "state") as cm:
        monkeypatch.setattr(cm._observation_source, "observe", lambda: None)
        session = _IndexWatchSession(cm.index, None)
        session.acquire()
        try:
            session.reconcile([])
            record = cm.index.watch_continuity()
            assert (
                record is not None
                and record.observation.state is ObservationState.CLEAN
            )
            (root / "b.py").write_text("def replacement(x): return x + 3\n")
            session.tracker.mark_dirty(["b.py"])

            def unavailable(
                path: str | Path, *, max_attempts: int = 3
            ) -> tuple[bytes, Digest]:
                raise UnstableFileError("controlled unreadable discovered file")

            with monkeypatch.context() as scoped:
                scoped.setattr(cm.file_store, "read_bytes_stable", unavailable)
                session.reconcile(["b.py"])
            record = cm.index.watch_continuity()
            assert (
                record is not None
                and record.observation.state is ObservationState.UNKNOWN
            )
            assert cm.reads.generation_status()[2] is None
            assert not cm.index.has_discovery_baseline()
            with patch.object(cm.index, "sync", wraps=cm.index.sync) as sync:
                session.refresh_state()
                assert sync.call_count == 1 and sync.call_args.args[0] is None
            record = cm.index.watch_continuity()
            assert (
                record is not None
                and record.observation.state is ObservationState.CLEAN
            )
            assert cm.index.has_discovery_baseline()
            assert cm.search.packet("replacement")["observed_exact_match_count"] == 1
        finally:
            session.release()
