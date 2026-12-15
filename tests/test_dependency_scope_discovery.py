from pathlib import Path
from typing import Any

import pytest
from contract_assertions import assert_object, assert_records

from hashmarks.codemap import CodeMap


def _write_scope_fixture(root: Path) -> dict[str, Path]:
    owned = root / "src" / "app.py"
    venv_dep = (
        root / ".venv" / "lib" / "python3.13" / "site-packages" / "demo_dep" / "core.py"
    )
    plain_venv_dep = (
        root / "venv" / "lib" / "python3.13" / "site-packages" / "other_dep.py"
    )
    node_dep = root / "frontend" / "node_modules" / "demo_pkg" / "index.js"
    lexical_neighbor = root / "src" / "node_modules_adapter.py"

    for path in (owned, venv_dep, plain_venv_dep, node_dep, lexical_neighbor):
        path.parent.mkdir(parents=True, exist_ok=True)
    owned.write_text("def owned():\n    return 1\n", encoding="utf-8")
    venv_dep.write_text("def dependency_impl():\n    return 2\n", encoding="utf-8")
    plain_venv_dep.write_text(
        "def other_dependency():\n    return 3\n", encoding="utf-8"
    )
    node_dep.write_text("export const dependencyImpl = () => 4;\n", encoding="utf-8")
    lexical_neighbor.write_text("def adapter():\n    return 5\n", encoding="utf-8")
    return {
        "owned": owned,
        "venv_dep": venv_dep,
        "plain_venv_dep": plain_venv_dep,
        "node_dep": node_dep,
        "lexical_neighbor": lexical_neighbor,
    }


def test_full_and_incremental_sync_share_dependency_scope_boundary(
    tmp_path: Path,
) -> None:
    paths = _write_scope_fixture(tmp_path)
    with CodeMap(tmp_path, artifact_db=tmp_path / "artifacts.sqlite3") as codemap:
        cold = codemap.index.sync()
        assert cold.discovered == 2
        assert codemap.store.paths() == {"src/app.py", "src/node_modules_adapter.py"}

        for rel in (
            paths["venv_dep"].relative_to(tmp_path).as_posix(),
            paths["plain_venv_dep"].relative_to(tmp_path).as_posix(),
            paths["node_dep"].relative_to(tmp_path).as_posix(),
            ".venv",
            "venv",
            "frontend/node_modules",
        ):
            result = codemap.index.sync(paths=[rel])
            assert result.discovered == 0
            assert codemap.store.paths() == {
                "src/app.py",
                "src/node_modules_adapter.py",
            }


def test_incremental_scope_pruning_is_segment_aware(tmp_path: Path) -> None:
    paths = _write_scope_fixture(tmp_path)
    rel = paths["lexical_neighbor"].relative_to(tmp_path).as_posix()
    with CodeMap(tmp_path, artifact_db=tmp_path / "artifacts.sqlite3") as codemap:
        result = codemap.index.sync(paths=[rel])
        assert result.discovered == 1
        assert codemap.store.paths() == {rel}


def test_incremental_scope_removes_previously_admitted_dependency_rows(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import hashmarks.codemap.repository_file_discovery as discovery

    paths = _write_scope_fixture(tmp_path)
    dep_rel = paths["venv_dep"].relative_to(tmp_path).as_posix()
    original_prune_dirs = discovery._PRUNE_DIRS
    with CodeMap(tmp_path, artifact_db=tmp_path / "artifacts.sqlite3") as codemap:
        # Simulate a pre-HM299 incremental admission through the same public
        # CodeMap surface, then restore the current scope contract.
        monkeypatch.setattr(discovery, "_PRUNE_DIRS", original_prune_dirs - {".venv"})
        historical = codemap.index.sync(paths=[dep_rel])
        assert historical.discovered == 1
        assert dep_rel in codemap.store.paths()

        monkeypatch.setattr(discovery, "_PRUNE_DIRS", original_prune_dirs)
        result = codemap.index.sync(paths=[dep_rel])
        assert result.discovered == 0
        assert dep_rel not in codemap.store.paths()


def test_nested_repository_marker_removes_parent_scope_without_hiding_untracked_files(
    tmp_path: Path,
) -> None:
    parent = tmp_path / "parent"
    nested = parent / "scratch" / "worker"
    nested.mkdir(parents=True)
    (parent / "draft.py").write_text("def draft():\n    return 1\n")
    (nested / "owner.py").write_text("def owner():\n    return 2\n")
    state = tmp_path / "state"

    with CodeMap(
        parent, state_dir=state, artifact_db=state / "artifacts.sqlite3"
    ) as codemap:
        assert codemap.index.sync().discovered == 2
        assert codemap.store.paths() == {"draft.py", "scratch/worker/owner.py"}

        # A nested Git worktree has a .git file. It is a different repository
        # even when its files are physically below the selected workspace.
        (nested / ".git").write_text("gitdir: /some/other/repository\n")
        assert codemap.index.sync(paths=["scratch/worker/owner.py"]).discovered == 0
        assert codemap.store.paths() == {"draft.py"}
        assert codemap.index.sync().discovered == 1
        assert codemap.store.paths() == {"draft.py"}

    with CodeMap(nested, state_dir=tmp_path / "nested-state") as selected:
        assert selected.index.sync().discovered == 1
        assert selected.store.paths() == {"owner.py"}


@pytest.mark.parametrize("scripts", ["bin", "Scripts"])
def test_named_virtual_environment_cannot_displace_repository_navigation(
    tmp_path: Path, scripts: str
) -> None:
    root = tmp_path / "repo"
    env = root / ".tools" / "local"
    (env / scripts).mkdir(parents=True)
    (env / "pyvenv.cfg").write_text("home = /external/python\n")
    (env / scripts / "activate_this.py").write_text(
        "def activate():\n    value = 2\n    return value\n"
    )
    (root / "owner.py").write_text("def owner(): return 1\n")
    control = root / "templates"
    control.mkdir()
    (control / "pyvenv.cfg").write_text("example\n")
    (control / "sample.py").write_text("def sample(): pass\n")
    rel = f".tools/local/{scripts}/activate_this.py"
    with CodeMap(root, state_dir=tmp_path / "state") as cm:
        packet = cm.structure.navigation_profile(
            limit=1, overlap=True, overlap_file_limit=1
        )
        assert assert_object(packet["selection"])["eligible_count"] == 2
        assert assert_records(packet["targets"])[0]["target"] == "owner.py::owner"
        assert assert_object(packet["overlap"])["scanned_path_range"] == [
            "owner.py",
            "owner.py",
        ]
        assert cm.index.sync(paths=[rel]).discovered == 0
        assert not cm.files.is_admitted(rel)
        assert cm.files.visible_file(rel) is None
        with pytest.raises(KeyError, match="symbol not found"):
            cm.structure.navigation_profile([f"{rel}::activate"])
        assert rel not in cm.store.paths()
        assert "templates/sample.py" in cm.store.paths()
        assert cm.structure.navigation_profile(path=".tools")["targets"] == []


@pytest.mark.parametrize("linked", ["pyvenv.cfg", "bin"])
def test_symlinked_environment_markers_do_not_hide_repository_source(
    tmp_path: Path, linked: str
) -> None:
    from hashmarks.codemap.repository_file_discovery import RepositoryFiles

    root = tmp_path / "repo"
    tools = root / "tools"
    tools.mkdir(parents=True)
    (tools / "owner.py").write_text("def owner(): pass\n")
    config = (tmp_path if linked == "pyvenv.cfg" else tools) / "pyvenv.cfg"
    scripts = (tmp_path if linked == "bin" else tools) / "bin"
    config.write_text("home = /external/python\n")
    scripts.mkdir()
    (tools / linked).symlink_to(tmp_path / linked, target_is_directory=linked == "bin")

    files = RepositoryFiles(root)
    assert files.visible_file("tools/owner.py") is not None
    assert "tools/owner.py" in {item.rel for item in files.iter_files()}


@pytest.mark.parametrize("changed", ["pyvenv.cfg", "bin"])
@pytest.mark.parametrize("request_kind", ["marker", "directory", "reconcile"])
def test_virtual_environment_marker_reconciles_its_directory_on_partial_sync(
    tmp_path: Path,
    changed: str,
    request_kind: str,
) -> None:
    def update(cm: CodeMap, *related: str) -> None:
        rel = f"tools/{changed}"
        if request_kind == "reconcile":
            cm.index.reconcile_path(rel, *related)
        else:
            cm.index.sync(
                paths=["tools" if request_kind == "directory" else rel, *related]
            )

    root = tmp_path / "repo"
    env = root / "tools"
    (env / "src").mkdir(parents=True)
    (env / "src/entry.py").write_text("def entry(): return 1\n")
    (env / "pyproject.toml").write_text('[tool.setuptools.package-dir]\n"" = "src"\n')
    (root / "kept.py").write_text("def kept(): pass\n")
    marker = env / "pyvenv.cfg"
    scripts = env / "bin"
    if changed == "pyvenv.cfg":
        scripts.mkdir()
    else:
        marker.write_text("home = /external/python\n")
    state = tmp_path / "state"
    with CodeMap(root, state_dir=state) as cm:
        cm.index.sync()
        assert cm.index.python_import_roots == ("tools/src",)
        scripts.mkdir(exist_ok=True)
        marker.write_text("home = /external/python\n")
        update(cm)
        assert cm.store.paths() == {"kept.py"}
        assert cm.index.python_import_roots == ()
    with CodeMap(root, state_dir=state) as cm:
        if changed == "pyvenv.cfg":
            marker.unlink()
        else:
            scripts.rmdir()
        # A sibling may sort between the exact directory and its descendants.
        (root / "tools-copy.py").write_text("def copy(): pass\n")
        update(cm, "tools-copy.py")
        assert "tools-copy.py" in cm.store.paths()
        assert cm.index.python_import_roots == ("tools/src",)
        row = cm.store.file_row("tools/src/entry.py")
        assert row is not None and row["module_name"] == "entry"
