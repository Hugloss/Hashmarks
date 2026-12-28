from __future__ import annotations

from pathlib import Path

import pytest
from contract_assertions import assert_object

from hashmarks.client import RepositoryObservation
from hashmarks.codemap import CodeMap
from hashmarks.observation import ObservationState


def _write_repo(root: Path) -> None:
    (root / "src").mkdir(parents=True, exist_ok=True)
    (root / "tests").mkdir(parents=True, exist_ok=True)
    (root / "src" / "auth.py").write_text(
        "from src.users import User\n\nclass AuthService:\n    pass\n",
        encoding="utf-8",
    )
    (root / "src" / "users.py").write_text(
        "class User:\n    pass\n",
        encoding="utf-8",
    )
    (root / "tests" / "test_auth.py").write_text(
        "from src.auth import AuthService\n\ndef test_login():\n    assert AuthService\n",
        encoding="utf-8",
    )


def test_codemap_sync_does_not_claim_daemon_generation_if_generation_moves(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _write_repo(tmp_path)
    with CodeMap(tmp_path, artifact_db=tmp_path / "artifacts.sqlite3") as codemap:
        generations = iter((10, 11))

        def sample() -> RepositoryObservation:
            return RepositoryObservation(
                state=ObservationState.CLEAN,
                generation=next(generations),
                dirty_paths=(),
                paths_complete=True,
                dirty_path_count=0,
            )

        monkeypatch.setattr(codemap._observation_source, "observe", sample)
        result = codemap.index.sync()
        assert result.identity_generation is None
        assert any("generation changed" in warning for warning in result.warnings)
        assert codemap.store.meta("identity_generation") == ""


def test_codemap_never_follows_source_symlinks_outside_workspace(
    tmp_path: Path,
) -> None:
    outside = tmp_path.parent / f"{tmp_path.name}-outside-secret.py"
    outside.write_text(
        "def outside_secret():\n    return 'DO_NOT_LEAK'\n",
        encoding="utf-8",
    )
    link = tmp_path / "leak.py"
    try:
        link.symlink_to(outside)
    except (OSError, NotImplementedError):
        pytest.skip("symlinks unavailable")
    with CodeMap(tmp_path, artifact_db=tmp_path / "artifacts.sqlite3") as codemap:
        result = codemap.index.sync()
        assert result.discovered == 0
        assert codemap.store.file_row("leak.py") is None
        assert not codemap.search.find("outside_secret")


def test_incremental_file_to_symlink_removes_old_codemap_row(tmp_path: Path) -> None:
    target = tmp_path / "real.py"
    target.write_text("def original():\n    return 1\n", encoding="utf-8")
    with CodeMap(tmp_path, artifact_db=tmp_path / "artifacts.sqlite3") as codemap:
        codemap.index.sync()
        assert codemap.store.file_row("real.py") is not None
        outside = tmp_path.parent / f"{tmp_path.name}-replacement.py"
        outside.write_text("def outside():\n    return 2\n", encoding="utf-8")
        target.unlink()
        try:
            target.symlink_to(outside)
        except (OSError, NotImplementedError):
            pytest.skip("symlinks unavailable")
        result = codemap.index.sync(["real.py"])
        assert result.removed == 1
        assert codemap.store.file_row("real.py") is None


def test_custom_state_dir_inside_workspace_is_never_indexed(tmp_path: Path) -> None:
    _write_repo(tmp_path)
    custom = tmp_path / "control-state"
    custom.mkdir()
    (custom / "should_not_exist.py").write_text(
        "def hidden_control():\n    pass\n",
        encoding="utf-8",
    )
    with CodeMap(
        tmp_path,
        state_dir=custom,
        artifact_db=tmp_path / "artifacts.sqlite3",
    ) as codemap:
        result = codemap.index.sync()
        assert result.discovered == 3
        assert codemap.store.file_row("control-state/should_not_exist.py") is None


def test_index_denial_policy_purges_previous_shared_artifact(tmp_path: Path) -> None:
    source = tmp_path / "private.py"
    source.write_text("def previously_allowed():\n    return 1\n", encoding="utf-8")
    artifact_db = tmp_path / "shared.sqlite3"
    with CodeMap(tmp_path, artifact_db=artifact_db) as codemap:
        codemap.index.sync()
        row = codemap.store.file_row("private.py")
        assert row is not None
        key = str(row["artifact_key"])
        assert codemap.artifacts.get(key) is not None

    (tmp_path / ".hashmarks-context.toml").write_text(
        "[[rule]]\npattern='private.py'\nindex=false\nvisibility='deny'\n",
        encoding="utf-8",
    )
    with CodeMap(tmp_path, artifact_db=artifact_db) as codemap:
        codemap.index.sync()
        assert codemap.store.file_row("private.py") is None
        assert codemap.artifacts.get(key) is None


def test_interrupted_sync_rolls_back_candidate_generation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "src").mkdir()
    (tmp_path / "src/app.py").write_text(
        "def run(value):\n    return value + 1\n",
        encoding="utf-8",
    )
    artifact_db = tmp_path / "artifacts.sqlite3"
    with CodeMap(tmp_path, artifact_db=artifact_db) as codemap:

        def explode(*args, **kwargs) -> None:
            raise RuntimeError("synthetic interruption")

        monkeypatch.setattr(codemap.index, "_parse_or_reuse", explode)
        with pytest.raises(RuntimeError, match="synthetic interruption"):
            codemap.index.sync()
        assert assert_object(codemap.views.status()["build"])["state"] == "NEVER_SYNCED"
        assert codemap.store.generation() == 0
        assert codemap.store.paths() == set()

    with CodeMap(tmp_path, artifact_db=artifact_db) as reopened:
        assert (
            assert_object(reopened.views.status()["build"])["state"] == "NEVER_SYNCED"
        )
        assert reopened.search.find("run")[0].path == "src/app.py"
        assert assert_object(reopened.views.status()["build"])["complete"] is True


@pytest.mark.parametrize("external_state", [False, True])
def test_disposable_workspace_reuses_artifacts_without_leaving_shared_keys(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, external_state: bool
) -> None:
    from tempfile import TemporaryDirectory

    cache = tmp_path / "cache"
    monkeypatch.setenv("XDG_CACHE_HOME", str(cache))
    monkeypatch.setenv("LOCALAPPDATA", str(cache))
    for _ in range(3):
        with TemporaryDirectory(dir=tmp_path) as directory:
            workspace = Path(directory) / "project"
            workspace.mkdir()
            state = Path(directory) / "state" if external_state else None
            (workspace / "price.py").write_text("def price(value): return value + 1\n")
            with CodeMap(workspace, state_dir=state) as cm:
                db = cm.artifacts.db_path
                assert not db.exists()
                assert cm.index.sync().parsed_artifacts == 1
                assert db.is_file() and db.parent == cm.state_dir
                cm.index.clean()
            with CodeMap(workspace, state_dir=state) as cm:
                assert cm.artifacts.count() == 1
                assert cm.index.sync().reused_artifacts == 1
                assert cm.source.symbol("price")["matches"]
            assert (workspace / ".hashmarks").exists() is not external_state
        assert not db.exists()
        assert not cache.exists()


def test_local_artifacts_expire_and_rebuild_in_bound_state(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import sqlite3
    from contextlib import closing

    monkeypatch.delenv("HASHMARKS_DISABLE_AUTO_PRUNE", raising=False)
    (tmp_path / "cost.py").write_text("def total(): return 42\n")
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        db = cm.artifacts.db_path
    with closing(sqlite3.connect(db)) as writer:
        writer.execute("UPDATE artifact SET created=0")
        writer.commit()
    with CodeMap(tmp_path) as cm:
        assert cm.artifacts.count() == 0
        assert cm.source.symbol("total")["matches"]
        cm.index.clean()
        assert cm.index.sync().parsed_artifacts == 1
        assert cm.artifacts.count() == 1
        assert cm.source.symbol("total")["matches"]


def test_local_artifact_store_rejects_link_to_existing_data(tmp_path: Path) -> None:
    with CodeMap(tmp_path) as cm:
        db = cm.artifacts.db_path
    outside = tmp_path / "outside.sqlite3"
    outside.write_bytes(b"keep")
    db.symlink_to(outside)
    with pytest.raises(ValueError, match="unsafe artifact store"):
        CodeMap(tmp_path)
    assert outside.read_bytes() == b"keep"
