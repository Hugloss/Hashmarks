"""An explicit synchronization cut is distinct from live observer freshness."""

from pathlib import Path

import pytest
from contract_assertions import assert_array, assert_object, assert_records
from test_structural_locality import _codemap, _write

from hashmarks.codemap.model import SyncResult
from hashmarks.codemap.structural_locality_delta import structural_locality_delta
from hashmarks.codemap.structural_locality_model import locality_identity
from hashmarks.digest import Digest
from hashmarks.file_store import UnstableFileError
from hashmarks.observation import ObservationState, RepositoryObservation


def _fixture(root: Path) -> None:
    _write(root, "api.py", "def price(x): return x + 1\n")
    _write(root, "use.py", "from api import price\n\ndef total(x): return price(x)\n")
    _write(root, "other.py", "def unrelated(x): return x - 1\n")


def assert_navigation_retry_freshness(
    retried: dict[str, object], refreshed: dict[str, object]
) -> None:
    """The accepted retry may have identical facts but no matching full sync."""
    fresh_status = assert_object(refreshed["freshness"])
    assert fresh_status["state"] == "current"
    assert fresh_status["reason"] == "generation-bound-full-sync"
    expected_status = {
        **fresh_status,
        "state": "unknown",
        "reason": "explicit-sync-generation-changed",
        "evidence_needed": "full CodeMap sync bound to the measured generation",
    }
    assert retried["freshness"] == expected_status
    expected = {**refreshed, "freshness": expected_status}
    del expected["evidence_identity"]
    expected["evidence_identity"] = locality_identity(expected)
    assert retried == expected


def test_locality_sync_cut_does_not_certify_find_continuity(tmp_path: Path) -> None:
    _fixture(tmp_path)
    with _codemap(tmp_path) as cm:
        locality = cm.structure.locality("api.py::price")
        dependents = cm.structure.locality("api.py::price", result_mode="dependents")
        found = cm.search.packet("price")
        freshness = assert_object(locality["freshness"])
        assert freshness["generation"] == found["generation"]
        assert freshness["state"] == "current"
        assert freshness["basis"] == "explicit-sync"
        assert freshness["reason"] == "generation-bound-full-sync"
        assert freshness["stale"] is None
        assert dependents["freshness"] == freshness
        mentions = assert_object(dependents["possible_references"])
        assert mentions["source_freshness"] == "unknown"
        assert (
            mentions["source_freshness_evidence_needed"]
            == found["freshness_evidence_needed"]
        )
        assert found["freshness"] == "unknown"
        assert found["uniqueness_evidence"] == "not-admissible"
        assert found["freshness_evidence_needed"] == (
            "complete generation-bound identity or live watcher observation"
        )
        diagnostic = cm.structure.locality("api.py::price", refresh=False)
        observed = assert_object(diagnostic["freshness"])
        assert observed["basis"] == "observer-status"
        assert observed["state"] == "unknown"
        assert observed["evidence_needed"] == found["freshness_evidence_needed"]


def test_locality_skip_is_not_current_and_recovers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _fixture(tmp_path)
    with _codemap(tmp_path) as cm:
        before = cm.structure.locality("api.py::price")
        _write(tmp_path, "other.py", "def unrelated(x): return x - 2\n")
        original = cm.file_store.read_bytes_stable

        def unavailable(
            path: str | Path, *, max_attempts: int = 3, max_bytes: int | None = None
        ) -> tuple[bytes, Digest]:
            if Path(path).name == "other.py":
                raise UnstableFileError("controlled unreadable discovered file")
            return original(path, max_attempts=max_attempts, max_bytes=max_bytes)

        with monkeypatch.context() as scoped:
            scoped.setattr(cm.file_store, "read_bytes_stable", unavailable)
            incomplete = cm.structure.locality("api.py::price")
            profile = cm.structure.navigation_profile(["api.py::price"])
            dependents = cm.structure.locality(
                "api.py::price", result_mode="dependents"
            )
        assert not cm.index.has_discovery_baseline()
        status = assert_object(incomplete["freshness"])
        assert status["state"] == "unknown"
        assert status["reason"] == "explicit-sync-skipped-inputs"
        assert status["evidence_needed"] == "full CodeMap sync with no skipped inputs"
        assert profile["freshness"] == status
        assert dependents["freshness"] == status
        assert dependents["negative_evidence_admissible"] is False
        assert assert_records(incomplete["nodes"])[0]["exact_caller_count"] == 1
        assert structural_locality_delta(before, incomplete)["comparable"] is False
        after = cm.structure.locality("api.py::price")
        assert cm.index.has_discovery_baseline()
        assert assert_object(after["freshness"])["state"] == "current"
        assert structural_locality_delta(before, after)["comparable"] is True


def test_locality_sync_does_not_override_observed_staleness(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _fixture(tmp_path)
    with _codemap(tmp_path) as cm:

        def stale(_observation: object = None) -> tuple[int, None, bool, None]:
            return cm.store.generation(), None, True, None

        monkeypatch.setattr(cm.reads, "generation_status_detail", stale)
        packet = cm.structure.locality("api.py::price")
        status = assert_object(packet["freshness"])
        assert status["stale"] is True
        assert status["state"] == "stale"
        assert status["reason"] == "continuity-reported-change"


def test_locality_sync_cut_is_bound_to_the_measured_generation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _fixture(tmp_path)
    with _codemap(tmp_path) as cm:
        cm.index.sync()
        original = cm.index.sync

        def competing_writer() -> SyncResult:
            first = original()
            _write(tmp_path, "other.py", "def unrelated(x): return x - 3\n")
            second = original(["other.py"])
            assert second.generation > first.generation
            return first

        monkeypatch.setattr(cm.index, "sync", competing_writer)
        status = assert_object(cm.structure.locality("api.py::price")["freshness"])
        assert status["state"] == "unknown"
        assert status["reason"] == "explicit-sync-generation-changed"


def test_live_identity_proof_keeps_find_and_observed_locality_current(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _fixture(tmp_path)
    observation = RepositoryObservation(
        state=ObservationState.CLEAN,
        generation=77,
        dirty_paths=(),
        paths_complete=True,
        dirty_path_count=0,
    )
    with _codemap(tmp_path) as cm:
        monkeypatch.setattr(cm._observation_source, "observe", lambda: observation)
        refreshed = cm.structure.locality("api.py::price")
        observed = cm.structure.locality("api.py::price", refresh=False)
        found = cm.search.packet("price")
        assert assert_object(refreshed["freshness"])["state"] == "current"
        assert assert_object(observed["freshness"])["state"] == "current"
        assert assert_object(observed["freshness"])["basis"] == "observer-status"
        assert found["freshness"] == "current"
        assert "freshness_evidence_needed" not in found
        assert found["uniqueness_evidence"] == "admissible-within-declared-scope"


@pytest.mark.parametrize("reason", [None, "explicit-sync-skipped-inputs"])
def test_delta_rejects_unqualified_explicit_sync_label(
    tmp_path: Path, reason: str | None
) -> None:
    _fixture(tmp_path)
    with _codemap(tmp_path) as cm:
        before = cm.structure.locality("api.py::price")
        _write(tmp_path, "api.py", "def price(x): return x + 2\n")
        after = cm.structure.locality("api.py::price")
    assert structural_locality_delta(before, after)["comparable"] is True
    status = assert_object(after["freshness"])
    if reason is None:
        status.pop("reason")
    else:
        status["reason"] = reason
    after["freshness"] = status
    del after["evidence_identity"]
    after["evidence_identity"] = locality_identity(after)
    delta = structural_locality_delta(before, after)
    assert delta["comparable"] is False
    assert "after-freshness" in assert_array(delta["incomparability_reasons"])
