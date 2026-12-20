"""Restoration belongs to the task, even across differently bounded results."""

from pathlib import Path
from unittest.mock import patch

import pytest
from contract_assertions import assert_present

from hashmarks import CodeMap

_TASK = "Change Écharge_fee"
_SOURCE = "def Écharge_fee(): pass\n"


def _owners(root: Path) -> None:
    for name in ("a.py", "b.py"):
        (root / name).write_text(_SOURCE, encoding="utf-8")


@pytest.mark.parametrize(("first", "next_limit"), [(1, 20), (20, 1)])
@pytest.mark.parametrize("removed", ["a.py", "b.py"])
def test_returning_competitor_revokes_unique_owner_across_limits(
    tmp_path: Path, first: int, next_limit: int, removed: str
) -> None:
    _owners(tmp_path)
    path = tmp_path / removed
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        assert cm.tasks.action_map(_TASK, limit=first)["admitted_edit"] is None
        path.unlink()
        during = cm.tasks.action_map(_TASK, limit=first)
        assert assert_present(during["admitted_edit"])["path"] != removed

        with patch.object(cm.index, "sync", wraps=cm.index.sync) as sync:
            path.write_text(_SOURCE, encoding="utf-8")
            restored = cm.tasks.action_map(_TASK, limit=next_limit, per_role=1)
            sync.assert_called_once_with((removed,))
        assert restored["admitted_edit"] is None
        assert (
            restored["ambiguity"]["reason"] == "multiple-exact-identifier-edit-owners"
        )
        assert restored["exact_identifier_search"]["completeness"] == "complete"
        cm.index.sync()
        current = cm.tasks.action_map(_TASK, limit=next_limit, per_role=1)
        assert restored["ownership_authority"] == current["ownership_authority"]


@pytest.mark.parametrize(("first", "next_limit"), [(1, 20), (20, 1)])
def test_evidence_rechecks_a_previous_window_without_reusing_its_results(
    tmp_path: Path, first: int, next_limit: int
) -> None:
    _owners(tmp_path)
    path = tmp_path / "b.py"
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        initial = cm.tasks.evidence(_TASK, limit=first)
        assert initial["ownership"]["status"] == "ambiguous"
        path.unlink()
        during = cm.tasks.evidence(_TASK, limit=next_limit)
        assert assert_present(during["ownership"]["owner"])["path"] == "a.py"
        path.write_text(_SOURCE, encoding="utf-8")
        restored = cm.tasks.evidence(_TASK, limit=first)
        assert restored["ownership"]["status"] == "ambiguous"
        assert restored["ownership"]["owner"] is None
        assert len(restored["retrieval"]["results"]) <= first


@pytest.mark.parametrize(("first", "next_limit"), [(1, 20), (20, 1)])
def test_search_reconciles_omitted_hits_before_the_next_projection(
    tmp_path: Path, first: int, next_limit: int
) -> None:
    _owners(tmp_path)
    path = tmp_path / "b.py"
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        before = cm.search.observe_task(_TASK, limit=first)
        if first == 1:
            assert [hit.path for hit in before.omitted_hits] == ["b.py"]
        path.unlink()
        cm.search.prepare_task(_TASK, first)
        assert cm.store.file_row("b.py") is None
        path.write_text(_SOURCE, encoding="utf-8")
        cm.search.prepare_task(_TASK, next_limit)
        assert cm.index.is_current("b.py")
        hits = cm.search.find_task(_TASK, limit=next_limit)
        assert [hit.path for hit in hits] == ["a.py", "b.py"][:next_limit]


def test_cross_limit_recheck_stays_task_local_and_skips_unavailable_paths(
    tmp_path: Path,
) -> None:
    root = tmp_path / "repo"
    root.mkdir()
    _owners(root)
    path = root / "b.py"
    outside = tmp_path / "outside.py"
    outside.write_text(_SOURCE, encoding="utf-8")
    with CodeMap(root, state_dir=tmp_path / "state") as cm:
        cm.index.sync()
        cm.tasks.action_map(_TASK)
        path.unlink()
        cm.tasks.action_map(_TASK)
        with patch.object(cm.index, "sync", wraps=cm.index.sync) as sync:
            cm.tasks.action_map(_TASK, limit=1)
            try:
                path.symlink_to(outside)
            except (OSError, NotImplementedError):
                pytest.skip("symlinks unavailable")
            cm.tasks.action_map(_TASK, limit=3)
            assert cm.store.file_row("b.py") is None
            sync.assert_not_called()
            path.unlink()
            path.write_text("def replacement(): pass\n", encoding="utf-8")
            # A directory change can independently reveal the file even to a
            # different task. The original task must not sync it a second time.
            cm.tasks.action_map("Change another_fee", limit=1)
            sync.assert_called_once_with(("b.py",))
            observed = cm.tasks.action_map(_TASK, limit=2)
            assert assert_present(observed["admitted_edit"])["path"] == "a.py"
            assert cm.index.is_current("b.py")
            sync.assert_called_once_with(("b.py",))


def test_task_evidence_can_recheck_a_path_retired_by_search(tmp_path: Path) -> None:
    _owners(tmp_path)
    path = tmp_path / "a.py"
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        cm.search.find_task(_TASK, limit=20)
        path.unlink()
        cm.search.prepare_task(_TASK, 20)
        assert cm.store.file_row("a.py") is None
        path.write_text(_SOURCE, encoding="utf-8")
        with patch.object(cm.index, "sync", wraps=cm.index.sync) as sync:
            with cm.reads.session():
                cm.tasks.prepare(_TASK, 1)
                cm.search.prepare_task(_TASK, 1)
            sync.assert_not_called()
            evidence = cm.tasks.evidence(_TASK, limit=1)
            sync.assert_called_once_with(("a.py",))
        assert evidence["ownership"]["status"] == "ambiguous"
        assert evidence["ownership"]["owner"] is None
