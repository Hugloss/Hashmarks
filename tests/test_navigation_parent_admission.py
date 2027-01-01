"""Navigation, direct reads and scoped sync agree when a parent becomes a link."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import DEFAULT, patch

import pytest
from contract_assertions import assert_object
from test_structural_locality_freshness import assert_navigation_retry_freshness

from hashmarks import CodeMap
from hashmarks.codemap import navigation_overlap
from hashmarks.codemap.decision_session import DecisionRefreshRequired
from hashmarks.codemap.indexing_lifecycle import _DIRECTORY_STAMPS
from hashmarks.codemap.source_member_reuse import source_member_once

_MEMBER = "src/pkg/fees.py"
_SOURCE = "def charge_fee(amount):\n    subtotal = amount * 2\n    return subtotal\n"


def _workspace(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    file = root / _MEMBER
    file.parent.mkdir(parents=True)
    file.write_text(_SOURCE)
    return root


def _swap(root: Path, mode: str = "same") -> None:
    parent = root / "src"
    target = root.parent / "moved"
    parent.rename(target if mode == "same" else root.parent / "original")
    if mode in {"copy", "changed"}:
        (target / "pkg").mkdir(parents=True)
        text = _SOURCE if mode == "copy" else _SOURCE.replace("2", "3")
        (target / "pkg/fees.py").write_text(text)
    try:
        parent.symlink_to(target, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("directory symlinks unavailable")


@pytest.mark.parametrize("warm", [False, True])
def test_parent_swap_between_target_and_overlap_restarts_navigation(
    tmp_path: Path, warm: bool
) -> None:
    root = _workspace(tmp_path)
    original = navigation_overlap.navigation_overlap

    def swap_once(*_args: object, **_kwargs: object) -> object:
        if not (root / "src").is_symlink():
            _swap(root)
        return DEFAULT

    with CodeMap(root, state_dir=tmp_path / "state") as cm:
        if warm:
            assert cm.structure.navigation_profile(overlap=True)["targets"]
        with patch.object(
            navigation_overlap,
            "navigation_overlap",
            wraps=original,
            side_effect=swap_once,
        ):
            observed = cm.structure.navigation_profile(overlap=True)
        assert_navigation_retry_freshness(
            observed, cm.structure.navigation_profile(overlap=True)
        )
        assert observed["targets"] == []
        assert assert_object(observed["overlap"])["files_observed"] == 0
        assert _MEMBER not in json.dumps(observed)


@pytest.mark.parametrize("mode", ["same", "copy", "changed", "broken"])
def test_scoped_reads_and_sync_cannot_follow_a_replaced_parent(
    tmp_path: Path, mode: str
) -> None:
    root = _workspace(tmp_path)
    with CodeMap(root, state_dir=tmp_path / "state") as cm:
        initial = cm.index.sync()
        with cm.reads.session():
            _, original = source_member_once(cm.source, _MEMBER)
            assert original is not None
            _swap(root, mode)
            with patch.object(cm.file_store, "digest", side_effect=AssertionError):
                assert not cm.index.is_current(_MEMBER)
                assert cm.index.needs_reconcile(_MEMBER)
                with pytest.raises(DecisionRefreshRequired):
                    source_member_once(cm.source, _MEMBER)
            meta, raw = cm.source.member(_MEMBER, include_bytes=True)
            assert meta["reason"] == "symlink-evidence-not-observed"
            assert raw is None
            assert not cm.files.is_admitted(_MEMBER)
            assert cm.files.visible_file(_MEMBER) is None
            assert list(cm.files.iter_files("src/pkg")) == []
            assert cm.store.generation() == initial.generation

        scoped = cm.index.sync([_MEMBER])
        assert scoped.removed == 1
        assert scoped.indexed == 0
        assert cm.index.sync().workspace_fingerprint == scoped.workspace_fingerprint


@pytest.mark.parametrize("reopen", [False, True])
def test_search_reconciles_replaced_subtree_and_rediscovers_restored_members(
    tmp_path: Path, reopen: bool
) -> None:
    root = _workspace(tmp_path)
    state = tmp_path / "state"
    (root / "src-copy").mkdir()
    (root / "src-copy/stable.py").write_text("def stable(): pass\n")
    with CodeMap(root, state_dir=state) as cm:
        cm.index.sync()
        if reopen:
            _swap(root)
    with CodeMap(root, state_dir=state) as cm:
        if not reopen:
            assert cm.search.find("charge_fee")
            _swap(root)
        with patch.object(cm.index, "_discover", side_effect=AssertionError):
            assert not cm.search.find("charge_fee")
            assert cm.store.paths() == {"src-copy/stable.py"}
            generation = cm.store.generation()
            assert not cm.search.find("charge_fee")
            assert cm.store.generation() == generation
            (root / "src").unlink()
            (tmp_path / "moved").rename(root / "src")
            assert any(row.path == _MEMBER for row in cm.search.find("charge_fee"))
        restored = cm.index.publication_binding()
        cm.index.sync()
        assert cm.index.publication_binding() == restored


def test_older_map_rechecks_admission_even_after_consuming_the_directory_change(
    tmp_path: Path,
) -> None:
    root = _workspace(tmp_path)
    state = tmp_path / "state"
    (root / "stable.py").write_text("def stable(): pass\n")
    with CodeMap(root, state_dir=state) as cm:
        old = cm.index._analysis_scope_conformance_payload()
        old.pop("member_symlinks")
        with patch.object(
            cm.index, "_analysis_scope_conformance_payload", return_value=old
        ):
            cm.index.sync()
        _swap(root)
        # Older discovery consumed the change without retiring the subtree.
        stamps = cm.files.directory_stamps(cm.store.meta(_DIRECTORY_STAMPS))
        assert stamps is not None
        updated, _ = cm.files.changed_directory_members(stamps)
        cm.store.set_meta(_DIRECTORY_STAMPS, json.dumps(updated))
        assert _MEMBER in cm.store.paths()
    with CodeMap(root, state_dir=state) as cm:
        with patch.object(cm.index, "_discover", wraps=cm.index._discover) as full:
            assert not cm.search.find("charge_fee")
            assert cm.store.paths() == {"stable.py"}
            assert cm.search.find("stable")
            full.assert_called_once()
