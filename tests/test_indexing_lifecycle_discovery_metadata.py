from pathlib import Path
from unittest.mock import patch

import pytest

import hashmarks.codemap.indexing_lifecycle as lifecycle
from hashmarks.codemap.engine import CodeMap


def test_preflight_reuses_discovery_size_without_restating_files(
    tmp_path: Path,
) -> None:
    source = tmp_path / "src" / "module.py"
    source.parent.mkdir(parents=True)
    source.write_text("value = 1\n", encoding="utf-8")
    codemap = CodeMap(tmp_path, artifact_db=tmp_path / "artifacts.sqlite3")
    try:
        discovered, warnings = codemap.index._discover()
        assert warnings == []
        item = next(item for item in discovered if item.rel == "src/module.py")
        assert item.size == source.stat().st_size
        with patch.object(
            Path,
            "stat",
            side_effect=AssertionError("preflight must not restat discovered files"),
        ):
            preflight = codemap.index._preflight_from_discovered(discovered)
        assert preflight["source_bytes"] == item.size
        assert preflight["measured_files"] == 1
    finally:
        codemap.close()


def test_incremental_subtree_carries_measured_size_into_preflight(
    tmp_path: Path,
) -> None:
    source = tmp_path / "src" / "module.py"
    source.parent.mkdir(parents=True)
    source.write_text("value = 123\n", encoding="utf-8")
    codemap = CodeMap(tmp_path, artifact_db=tmp_path / "artifacts.sqlite3")
    try:
        discovered = codemap.index._discover_subtree("src")
        item = next(item for item in discovered if item.rel == "src/module.py")
        assert item.size == source.stat().st_size
        preflight = codemap.index._preflight_from_discovered(discovered)
        assert preflight["source_bytes"] == item.size
    finally:
        codemap.close()


@pytest.mark.parametrize("mode", ["cold", "warm", "incremental"])
def test_sync_projects_module_identity_once_per_file(tmp_path: Path, mode: str) -> None:
    source = tmp_path / "src" / "pkg" / "module.py"
    source.parent.mkdir(parents=True)
    source.write_text("value = 1\n", encoding="utf-8")
    (tmp_path / "pyproject.toml").write_text(
        '[tool.setuptools.package-dir]\n"" = "src"\n', encoding="utf-8"
    )

    with CodeMap(tmp_path, artifact_db=tmp_path / "artifacts.sqlite3") as codemap:
        if mode != "cold":
            codemap.index.sync()
        with patch.object(
            lifecycle, "_module_name", wraps=lifecycle._module_name
        ) as project:
            codemap.index.sync(["src/pkg/module.py"] if mode == "incremental" else None)
        assert (
            sum(call.args[0] == "src/pkg/module.py" for call in project.call_args_list)
            == 1
        )
        row = codemap.store.file_row("src/pkg/module.py")
        assert row is not None
        assert row["module_name"] == "pkg.module"


def test_full_discovery_measures_each_regular_leaf_once(tmp_path: Path) -> None:
    import os

    root = tmp_path / "repo"
    root.mkdir()
    source = root / "module.py"
    source.write_bytes(b"")
    with CodeMap(root, state_dir=tmp_path / "state", max_index_bytes=10) as cm:
        with (
            patch.object(os, "stat", wraps=os.stat) as followed,
            patch.object(os, "lstat", wraps=os.lstat) as direct,
        ):
            discovered, warnings = cm.index._discover()
        assert warnings == []
        assert [(item.rel, item.size) for item in discovered] == [("module.py", 0)]
        # pathlib can implement lstat via stat(follow_symlinks=False).
        probes = [
            call
            for query in (direct, followed)
            for call in query.call_args_list
            if str(call.args[0]) == str(source)
        ]
        assert len(probes) == 1
        assert (
            probes[0] in direct.call_args_list
            or probes[0].kwargs["follow_symlinks"] is False
        )
        source.write_bytes(b"x" * 11)
        discovered, warnings = cm.index._discover()
        assert not discovered
        assert warnings == ["skipped oversized source module.py (11 bytes)"]
        source.write_bytes(b"x" * 10)
        assert cm.index._discover_subtree("module.py")[0].size == 10


def test_replacement_during_admission_cannot_supply_a_symlink_target(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from hashmarks.codemap.policy import PolicyDecision

    root = tmp_path / "repo"
    root.mkdir()
    source = root / "module.py"
    source.write_text("pass\n")
    outside = tmp_path / "outside.py"
    outside.write_text("def external(): pass\n")
    with CodeMap(root, state_dir=tmp_path / "state") as cm:
        original = cm.files.decide

        def replace_leaf(rel: str) -> PolicyDecision:
            decision = original(rel)
            if rel == "module.py" and not source.is_symlink():
                source.unlink()
                try:
                    source.symlink_to(outside)
                except (OSError, NotImplementedError):
                    pytest.skip("symlinks unavailable")
            return decision

        monkeypatch.setattr(cm.files, "decide", replace_leaf)
        assert cm.index.sync().indexed == 0
        assert cm.store.file_row("module.py") is None
