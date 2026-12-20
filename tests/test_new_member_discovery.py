"""A new file can change ownership before a watcher or explicit full sync."""

import os
from pathlib import Path
from unittest.mock import patch

import pytest
from contract_assertions import assert_present

from hashmarks import CodeMap
from hashmarks.codemap.indexing_lifecycle import _DIRECTORY_STAMPS

_TASK = "Change Écharge_fee"
_SOURCE = "def Écharge_fee(): return 1\n"


def _write(root: Path, rel: str, data: str = _SOURCE) -> Path:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(data, encoding="utf-8")
    return path


@pytest.mark.parametrize("reopen", [False, True])
@pytest.mark.parametrize("rel", ["new.py", "src/b.py", "empty/b.py", "new/nested/b.py"])
def test_new_competitor_invalidates_unique_owner_without_a_walk(
    tmp_path: Path, rel: str, reopen: bool
) -> None:
    root, state = tmp_path / "repo", tmp_path / "state"
    _write(root, "src/a.py")
    _write(root, "other/unrelated.py", "pass\n")
    (root / "empty").mkdir()
    with CodeMap(root, state_dir=state) as cm:
        cm.index.sync()
        owner = cm.tasks.action_map(_TASK, limit=1)
        assert assert_present(owner["admitted_edit"])["path"] == "src/a.py"
        if reopen:
            _write(root, rel)

    with CodeMap(root, state_dir=state) as cm:
        if not reopen:
            assert cm.tasks.action_map(_TASK, limit=1)["admitted_edit"] is not None
            _write(root, rel)
        with (
            patch.object(
                cm.index, "_discover", side_effect=AssertionError("full walk")
            ),
            patch.object(
                cm.files, "_directory_entries", wraps=cm.files._directory_entries
            ) as listed,
            patch.object(cm.index, "sync", wraps=cm.index.sync) as synced,
        ):
            action = cm.tasks.action_map(_TASK, limit=1, per_role=1)
            assert action["admitted_edit"] is None
            assert (
                action["ambiguity"]["reason"] == "multiple-exact-identifier-edit-owners"
            )
            synced.assert_called_once_with((rel,))
            assert {call.args[0] for call in listed.call_args_list} == {
                "" if str(p) == "." else p.as_posix()
                for p in Path(rel).parents
                if str(p) != "." or rel in ("new.py", "new/nested/b.py")
            }
            listed.reset_mock()
            binding = cm.index.publication_binding()
            assert cm.tasks.evidence(_TASK)["ownership"]["status"] == "ambiguous"
            listed.assert_not_called()
            assert synced.call_count == 1
        cm.index.sync()
        assert cm.index.publication_binding() == binding


def test_new_verifier_is_discovered_before_verification_selection(
    tmp_path: Path,
) -> None:
    _write(tmp_path, "fees.py")
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        assert cm.tasks.verification_relevance(_TASK)["selected"] is None
        _write(
            tmp_path,
            "tests/test_fee.py",
            "from fees import Écharge_fee\ndef test_fee(): assert Écharge_fee() == 1\n",
        )
        with patch.object(
            cm.index, "_discover", side_effect=AssertionError("full walk")
        ):
            selected = cm.tasks.verification_relevance(_TASK)["selected"]
            assert assert_present(selected)["path"] == "tests/test_fee.py"


def test_search_checks_additions_outside_pinned_reads(tmp_path: Path) -> None:
    _write(tmp_path, "src/a.py", "pass\n")
    with CodeMap(tmp_path) as cm:
        start = cm.index.sync()
        with cm.reads.session(expected_generation=start.generation):
            _write(tmp_path, "src/b.py")
            assert not cm.search.find("Écharge_fee")
            assert cm.store.generation() == start.generation
        assert any(hit.path == "src/b.py" for hit in cm.search.find("Écharge_fee"))
        _write(tmp_path, "src/c.py", "def return_fee(): pass\n")
        assert any(
            hit.path == "src/c.py" for hit in cm.search.find_task("Change return_fee")
        )


def test_discovery_uses_existing_policy_size_and_tree_boundaries(
    tmp_path: Path,
) -> None:
    root = tmp_path / "repo"
    _write(root, "a.py", "pass\n")
    _write(
        root, ".hashmarks-context.toml", "[[rule]]\npattern='private.py'\nindex=false\n"
    )
    with CodeMap(root, state_dir=root / "cache", max_index_bytes=100) as cm:
        cm.index.sync()
        for rel in (
            "private.py",
            "cache/file.py",
            ".venv/a.py",
            "foreign/a.py",
            "vendor/node_modules/b.py",
            "tools/a.py",
        ):
            _write(root, rel)
        (root / "foreign/.git").mkdir()
        _write(root, "tools/pyvenv.cfg", "home = /external\n")
        (root / "tools/bin").mkdir()
        _write(root, "huge.py", _SOURCE * 100)
        _write(root, "good.py")
        with patch.object(
            cm.files, "_directory_entries", wraps=cm.files._directory_entries
        ) as listed:
            cm.search.prepare_task(_TASK, 1)
        assert {call.args[0] for call in listed.call_args_list} == {"", "vendor"}
        assert cm.store.paths() == {"a.py", "good.py"}


def test_directory_replaced_by_symlink_cannot_supply_new_members(
    tmp_path: Path,
) -> None:
    root = tmp_path / "repo"
    _write(root, "a.py", "pass\n")
    (root / "previous/nested").mkdir(parents=True)
    with CodeMap(root, state_dir=tmp_path / "state") as cm:
        cm.index.sync()
        (root / "previous").rename(tmp_path / "outside")
        _write(tmp_path, "outside/nested/foreign.py")
        try:
            (root / "previous").symlink_to(
                tmp_path / "outside", target_is_directory=True
            )
        except (OSError, NotImplementedError):
            pytest.skip("directory links unavailable")
        assert not cm.search.find("Écharge_fee")
        assert cm.store.paths() == {"a.py"}


def test_failed_publication_does_not_consume_a_directory_change(tmp_path: Path) -> None:
    _write(tmp_path, "src/a.py", "pass\n")
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        previous = cm.store.meta(_DIRECTORY_STAMPS)
        directory = tmp_path / "src"
        before = directory.stat()
        _write(tmp_path, "src/b.py")
        os.utime(directory, ns=(before.st_atime_ns, before.st_mtime_ns))
        with patch.object(cm.index, "sync", side_effect=RuntimeError("interrupted")):
            with pytest.raises(RuntimeError, match="interrupted"):
                cm.search.find("Écharge_fee")
        assert cm.store.meta(_DIRECTORY_STAMPS) == previous
        assert any(hit.path == "src/b.py" for hit in cm.search.find("Écharge_fee"))


def test_invalid_directory_hints_require_one_rebuild(tmp_path: Path) -> None:
    _write(tmp_path, "a.py", "pass\n")
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        cm.store.set_meta(_DIRECTORY_STAMPS, '{"":[1,2,3,4],"../outside":[1,2,3,4]}')
        _write(tmp_path, "b.py")
        with patch.object(cm.index, "_discover", wraps=cm.index._discover) as full:
            assert cm.search.find("Écharge_fee")
            assert cm.search.find("Écharge_fee")
            full.assert_called_once()
