import hashlib
import json
import tomllib
from pathlib import Path
from unittest.mock import patch

import pytest
from contract_assertions import assert_records

from hashmarks.codemap import CodeMap
from hashmarks.codemap import repository_file_discovery as discovery


def _write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def _dependency_path(root: Path) -> Path:
    return (
        root / ".venv" / "lib" / "python3.13" / "site-packages" / "demo_dep" / "core.py"
    )


def _simulate_historical_dependency_row(
    codemap: CodeMap, rel: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Simulate the older pruning policy while still checking the real file.
    with monkeypatch.context() as previous:
        previous.setattr(discovery, "_PRUNE_DIRS", discovery._PRUNE_DIRS - {".venv"})
        assert codemap.source.outline(rel)["path"] == rel
    codemap.store.set_meta(
        "analysis_scope_conformance_identity", "historical-pre-hm303"
    )


def test_global_queries_retire_historical_pruned_rows_before_returning_evidence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    owned = tmp_path / "src" / "app.py"
    dependency = _dependency_path(tmp_path)
    _write(owned, "def owned():\n    return 1\n")
    _write(dependency, "def dependency_impl():\n    return 2\n")
    rel = dependency.relative_to(tmp_path).as_posix()

    with CodeMap(tmp_path, artifact_db=tmp_path / "artifacts.sqlite3") as codemap:
        codemap.index.sync()
        _simulate_historical_dependency_row(codemap, rel, monkeypatch)
        assert rel in codemap.store.paths()

        assert codemap.search.find("dependency_impl") == ()
        assert rel not in codemap.store.paths()
        with pytest.raises(KeyError, match="symbol not found"):
            codemap.source.symbol("dependency_impl")
        assert codemap.index.derived_graph(rel)["nodes"] == []
        assert {hit.path for hit in codemap.search.find("owned")} == {"src/app.py"}


def test_stable_scope_identity_avoids_repeated_repository_map_scan(
    tmp_path: Path,
) -> None:
    _write(tmp_path / "src" / "app.py", "def owned():\n    return 1\n")
    with CodeMap(tmp_path, artifact_db=tmp_path / "artifacts.sqlite3") as codemap:
        codemap.index.sync()
        identity = codemap.store.meta("analysis_scope_conformance_identity")
        assert identity and identity.startswith("sha256:")
        with patch.object(
            codemap.store,
            "paths",
            side_effect=AssertionError("stable scope must not rescan persisted paths"),
        ):
            assert {hit.path for hit in codemap.search.find("owned")} == {"src/app.py"}
            assert (
                assert_records(codemap.source.symbol("owned")["matches"])[0]["path"]
                == "src/app.py"
            )


@pytest.mark.parametrize("paths", [None, ["src/app.py"]])
def test_scope_reconciliation_persists_one_complete_conformance_snapshot(
    tmp_path: Path, paths: list[str] | None
) -> None:
    _write(tmp_path / "src/app.py", "def owned():\n    return 1\n")
    _write(tmp_path / "src/other.py", "def other():\n    return 2\n")
    with CodeMap(tmp_path, artifact_db=tmp_path / "artifacts.sqlite3") as codemap:
        codemap.index.sync()
        codemap.store.set_meta("analysis_scope_conformance_identity", "old-scope")
        with patch.object(
            codemap.index,
            "_analysis_scope_conformance_payload",
            wraps=codemap.index._analysis_scope_conformance_payload,
        ) as observe:
            result = codemap.index.sync(paths)
        assert observe.call_count == 1
        assert result.discovered == 2
        encoded = codemap.store.meta("analysis_scope_conformance_payload")
        assert encoded is not None
        assert "pruned_segments" in json.loads(encoded)
        assert (
            codemap.store.meta("analysis_scope_conformance_identity")
            == "sha256:" + hashlib.sha256(encoded.encode("utf-8")).hexdigest()
        )


def test_context_policy_change_retires_historical_rows_on_reopen(
    tmp_path: Path,
) -> None:
    hidden = tmp_path / "private" / "hidden.py"
    owned = tmp_path / "src" / "node_modules_adapter.py"
    _write(hidden, "def hidden():\n    return 2\n")
    _write(owned, "def adapter():\n    return 3\n")
    state_dir = tmp_path / ".state"
    artifact_db = tmp_path / "artifacts.sqlite3"

    with CodeMap(tmp_path, state_dir=state_dir, artifact_db=artifact_db) as codemap:
        codemap.index.sync()
        assert "private/hidden.py" in codemap.store.paths()
        assert "src/node_modules_adapter.py" in codemap.store.paths()

    (tmp_path / ".hashmarks-context.toml").write_text(
        '[[rule]]\npattern = "private/**"\nindex = false\n',
        encoding="utf-8",
    )

    with CodeMap(tmp_path, state_dir=state_dir, artifact_db=artifact_db) as codemap:
        assert codemap.search.find("hidden") == ()
        assert "private/hidden.py" not in codemap.store.paths()
        assert {hit.path for hit in codemap.search.find("adapter")} == {
            "src/node_modules_adapter.py"
        }


def test_unrelated_partial_sync_retires_environment_rows_on_scope_upgrade(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "repo"
    state = tmp_path / "state"
    env = root / "tools"
    (env / "bin").mkdir(parents=True)
    _write(env / "pyvenv.cfg", "home = /external/python\n")
    _write(env / "pyproject.toml", '[tool.setuptools.package-dir]\n"" = "src"\n')
    _write(env / "src/worker.py", "def worker(): pass\n")
    _write(root / "tools-copy.py", "def copy(): pass\n")
    _write(root / "kept.py", "def kept(): pass\n")

    # Persist a genuine map with a discovery rule that admitted this layout.
    with monkeypatch.context() as previous:
        previous.setattr(discovery, "_VENV_SCRIPT_DIRS", ())
        with CodeMap(root, state_dir=state) as old:
            old.index.sync()
            assert "tools/src/worker.py" in old.store.paths()
            assert old.index.python_import_roots == ("tools/src",)

    with CodeMap(root, state_dir=state) as cm:
        cm.index.sync(paths=["kept.py"])
        # Inspect the rows before a navigation request can trigger full sync.
        assert cm.store.paths() == {"kept.py", "tools-copy.py"}
        assert cm.index.python_import_roots == ()
        assert cm.index.sync(paths=["kept.py"]).discovered == 1

    with CodeMap(env, state_dir=tmp_path / "selected") as selected:
        selected.index.sync()
        row = selected.store.file_row("src/worker.py")
        assert row is not None and row["module_name"] == "worker"


def test_live_context_policy_deny_converges_without_reopening_codemap(
    tmp_path: Path,
) -> None:
    hidden = tmp_path / "private" / "hidden.py"
    _write(hidden, "def hidden_owner():\n    return 2\n")

    with CodeMap(tmp_path, artifact_db=tmp_path / "artifacts.sqlite3") as codemap:
        codemap.index.sync()
        assert (
            assert_records(codemap.source.symbol("hidden_owner")["matches"])[0]["path"]
            == "private/hidden.py"
        )
        (tmp_path / ".hashmarks-context.toml").write_text(
            '[[rule]]\npattern = "private/**"\nindex = false\n',
            encoding="utf-8",
        )
        with pytest.raises(KeyError, match="symbol not found"):
            codemap.source.symbol("hidden_owner")
        assert "private/hidden.py" not in codemap.store.paths()


def test_live_context_policy_reallow_discovers_newly_admitted_paths(
    tmp_path: Path,
) -> None:
    hidden = tmp_path / "private" / "hidden.py"
    _write(hidden, "def hidden_owner():\n    return 2\n")
    policy = tmp_path / ".hashmarks-context.toml"
    policy.write_text(
        '[[rule]]\npattern = "private/**"\nindex = false\n',
        encoding="utf-8",
    )

    with CodeMap(tmp_path, artifact_db=tmp_path / "artifacts.sqlite3") as codemap:
        codemap.index.sync()
        with pytest.raises(KeyError, match="symbol not found"):
            codemap.source.symbol("hidden_owner")
        policy.unlink()
        assert (
            assert_records(codemap.source.symbol("hidden_owner")["matches"])[0]["path"]
            == "private/hidden.py"
        )


def test_live_custom_context_policy_path_is_authority_not_construction_snapshot(
    tmp_path: Path,
) -> None:
    hidden = tmp_path / "private" / "hidden.py"
    policy = tmp_path / "config" / "context.toml"
    _write(hidden, "def hidden_owner():\n    return 2\n")
    _write(policy, "")

    with CodeMap(
        tmp_path,
        policy_path=policy,
        artifact_db=tmp_path / "artifacts.sqlite3",
    ) as codemap:
        codemap.index.sync()
        assert codemap.source.symbol("hidden_owner")["matches"]
        policy.write_text(
            '[[rule]]\npattern = "private/**"\nindex = false\n',
            encoding="utf-8",
        )
        with pytest.raises(KeyError, match="symbol not found"):
            codemap.source.symbol("hidden_owner")


def test_invalid_live_context_policy_fails_closed_before_persisted_evidence(
    tmp_path: Path,
) -> None:
    _write(tmp_path / "src" / "app.py", "def owned():\n    return 1\n")
    policy = tmp_path / ".hashmarks-context.toml"
    with CodeMap(tmp_path, artifact_db=tmp_path / "artifacts.sqlite3") as codemap:
        codemap.index.sync()
        assert codemap.source.symbol("owned")["matches"]
        policy.write_text("[[rule]\n", encoding="utf-8")
        with pytest.raises(tomllib.TOMLDecodeError):
            codemap.source.symbol("owned")
