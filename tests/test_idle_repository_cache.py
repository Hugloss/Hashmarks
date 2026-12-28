"""Cross-check explicit shared retirement against real, reopenable stores."""

from __future__ import annotations

import json
import os
import sqlite3
import subprocess
import sys
import time
from contextlib import closing
from pathlib import Path

import pytest

from hashmarks.cli import main
from hashmarks.codemap import CodeMap, cache_locations
from hashmarks.codemap.cache_locations import (
    default_artifact_db,
    default_base_snapshot,
    maybe_prune_shared_cache,
    prune_shared_cache,
)
from hashmarks.store import ArtifactStore


@pytest.fixture
def workspace(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "cache"))
    monkeypatch.setenv("HASHMARKS_DISABLE_AUTO_PRUNE", "1")
    # Exercise shared retirement even on hosts without Git.
    monkeypatch.setattr(cache_locations, "git_common_dir", lambda root: root / ".git")
    repo = tmp_path / "project"
    repo.mkdir()
    return repo


def _age(path: Path) -> None:
    old = time.time() - 45 * 86400
    os.utime(path, (old, old))


def _empty_store(repo: Path) -> Path:
    db = default_artifact_db(repo)
    with closing(ArtifactStore(db)) as store:
        assert store.count() == 0
    return db


def _metadata(folder: Path) -> dict[Path, tuple[int, int, int]]:
    return {
        p: (s.st_ino, s.st_size, s.st_mtime_ns)
        for p in (folder, *folder.rglob("*"))
        for s in (p.lstat(),)
    }


@pytest.mark.skipif(os.name != "posix", reason="requires directory locking")
def test_empty_store_preview_preserves_files_and_apply_removes_only_idle_key(
    workspace: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    db = _empty_store(workspace)
    current = _empty_store(workspace.parent / "current")
    folder = db.parent
    marker = folder / ".prune-last-run"
    marker.touch()
    for path in (db, marker, folder):
        _age(path)
    before = _metadata(folder.parent)
    allocated = sum(p.stat().st_blocks * 512 for p in (db, folder))
    assert main(["prune", "--shared", "--dry-run"]) == 0
    preview = json.loads(capsys.readouterr().out)
    assert preview["keys_scanned"] == 2
    assert preview["idle_keys"] == preview["empty_databases"] == 1
    assert preview["expired_databases"] == preview["artifact_rows"] == 0
    assert preview["removable_disk_bytes"] == allocated
    assert before == _metadata(folder.parent)
    assert main(["prune", "--shared"]) == 0
    actual = json.loads(capsys.readouterr().out)
    assert actual["removable_disk_bytes"] == allocated
    assert current.exists() and not folder.exists()
    assert prune_shared_cache().idle_keys == 0
    assert _empty_store(workspace) == db


@pytest.mark.skipif(os.name != "posix", reason="requires directory locking")
def test_retired_checkout_rebuilds_after_expired_rows_and_snapshots(
    workspace: Path, tmp_path: Path
) -> None:
    (workspace / "pricing.py").write_text("def total(price): return price + 1\n")
    with CodeMap(workspace) as cm:
        assert cm.index.sync().parsed_artifacts == 1
        db = cm.artifacts.db_path
    with closing(sqlite3.connect(db)) as writer:
        writer.execute("UPDATE artifact SET created=?", (time.time() - 50 * 86400,))
        writer.commit()
    base = default_base_snapshot(workspace, "b" * 40)
    base.parent.mkdir(exist_ok=True)
    base.write_text("{}")
    for path in (base, base.parent, db, db.parent):
        _age(path)
    before = _metadata(db.parent)
    preview = prune_shared_cache(dry_run=True)
    assert before == _metadata(db.parent)
    assert preview.artifact_rows == preview.expired_databases == 1
    assert preview.artifact_payload_bytes > 0
    assert not preview.retained_payload_bytes
    assert preview.removable_disk_bytes == sum(p.stat().st_blocks * 512 for p in before)
    assert preview.removed == (base,)
    assert prune_shared_cache() == preview
    assert not db.parent.exists()
    with CodeMap(workspace, state_dir=tmp_path / "reopened") as reopened:
        assert reopened.index.sync().parsed_artifacts == 1
        assert reopened.source.symbol("total")["matches"]


def test_empty_is_not_proof_of_abandonment(workspace: Path) -> None:
    db = _empty_store(workspace)
    _age(db)
    assert not prune_shared_cache(dry_run=True).idle_keys
    assert db.is_file()
    marker = db.parent / ".prune-last-run"
    marker.touch()
    _age(db.parent)
    assert not prune_shared_cache().idle_keys
    assert marker.exists() and db.is_file()


def test_stale_mtimes_cannot_overrule_a_recent_parsed_revision(workspace: Path) -> None:
    (workspace / "pkg.py").write_text("def read(): pass\n")
    with CodeMap(workspace) as cm:
        cm.index.sync()
        db = cm.artifacts.db_path
    _age(db)
    _age(db.parent)
    assert not prune_shared_cache().idle_keys
    with closing(ArtifactStore(db)) as store:
        assert store.count() == 1


@pytest.mark.parametrize("filename", ["notes", ".prune-last-run", "unexpected.sqlite3"])
def test_foreign_members_veto_retirement(workspace: Path, filename: str) -> None:
    db = _empty_store(workspace)
    notes = db.parent / filename
    notes.write_bytes(b"keep")
    for path in (db, notes, db.parent):
        _age(path)
    assert not prune_shared_cache().idle_keys
    assert notes.read_bytes() == b"keep" and db.exists()


def test_lookalike_database_is_untouched(workspace: Path) -> None:
    db = default_artifact_db(workspace)
    db.parent.mkdir(parents=True)
    with closing(sqlite3.connect(db)) as writer:
        writer.execute("CREATE TABLE artifact (artifact_key, payload, created)")
        writer.execute("INSERT INTO artifact VALUES ('a','foreign',0)")
        writer.commit()
    _age(db)
    _age(db.parent)
    before = _metadata(db.parent)
    assert prune_shared_cache().skipped_databases == (db,)
    assert before == _metadata(db.parent)


def test_preview_does_not_create_or_replay_sqlite_sidecars(workspace: Path) -> None:
    db = _empty_store(workspace)
    wal = db.with_name(db.name + "-wal")
    wal.write_bytes(b"uncheckpointed")
    for path in (db, wal, db.parent):
        _age(path)
    before = _metadata(db.parent)
    result = prune_shared_cache(dry_run=True)
    assert result.skipped_databases == (db,)
    assert not result.idle_keys and not result.removable_disk_bytes
    assert _metadata(db.parent) == before


def test_automatic_cleanup_never_retires_its_database(
    workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db = _empty_store(workspace)
    _age(db)
    _age(db.parent)
    monkeypatch.delenv("HASHMARKS_DISABLE_AUTO_PRUNE")
    result = maybe_prune_shared_cache(db, max_age_days=0)
    assert result is not None and not result.idle_keys
    assert db.exists()


@pytest.mark.skipif(os.name != "posix", reason="requires directory locking")
def test_late_activity_vetoes_deletion(
    workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db = _empty_store(workspace)
    _age(db)
    _age(db.parent)
    inspect = ArtifactStore.inspect_expiry

    def revive(path: Path, cutoff: float) -> tuple[int, int, int]:
        result = inspect(path, cutoff)
        (path.parent / "new-output").write_bytes(b"new")
        return result

    monkeypatch.setattr(ArtifactStore, "inspect_expiry", staticmethod(revive))
    report = prune_shared_cache()
    assert report.skipped_databases == (db,)
    assert db.exists() and (db.parent / "new-output").read_bytes() == b"new"


@pytest.mark.skipif(os.name != "posix", reason="requires directory locking")
def test_another_process_cannot_retire_a_key_held_by_a_reader(workspace: Path) -> None:
    db = _empty_store(workspace)
    with closing(ArtifactStore(db)) as reader:
        # Even with a checkpoint and a zero-day window, keep the same inode.
        identity = db.stat().st_ino
        result = subprocess.run(
            [
                sys.executable,
                "-m",
                "hashmarks.cli",
                "prune",
                "--shared",
                "--max-age-days",
                "0",
            ],
            capture_output=True,
            text=True,
            check=True,
            timeout=30,
        )
        assert json.loads(result.stdout)["idle_keys"] == 0
        assert db.stat().st_ino == identity and reader.count() == 0
    assert prune_shared_cache(max_age_days=0).empty_databases == 1


@pytest.mark.skipif(os.name != "posix", reason="requires directory locking")
def test_reader_waiting_on_retired_directory_uses_the_recreated_store(
    workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event

    from hashmarks import cache_retention

    db = _empty_store(workspace)
    old_directory = db.parent.stat()
    waiting = Event()
    lock = cache_retention._lock_cache_directory

    def observe(fd: int, *, exclusive: bool, wait: bool) -> bool:
        if wait and os.path.samestat(old_directory, os.fstat(fd)):
            waiting.set()
        return lock(fd, exclusive=exclusive, wait=wait)

    monkeypatch.setattr(cache_retention, "_lock_cache_directory", observe)
    with ThreadPoolExecutor(max_workers=1) as pool:
        with cache_retention.cache_directory_lock(db.parent, exclusive=True) as fd:
            assert fd is not None
            opening = pool.submit(ArtifactStore, db)
            assert waiting.wait(timeout=5)
            db.unlink()
            db.parent.rmdir()
        with closing(opening.result(timeout=5)) as store:
            assert store.count() == 0
            assert db.is_file()
            with cache_retention.cache_directory_lock(
                db.parent, exclusive=True
            ) as held:
                assert held is None


@pytest.mark.skipif(os.name != "posix", reason="requires directory locking")
def test_empty_snapshot_tree_is_retired_without_creating_a_database(
    workspace: Path,
) -> None:
    folder = default_artifact_db(workspace).parent
    bases = folder / "bases"
    bases.mkdir(parents=True)
    for path in (bases, folder):
        _age(path)
    preview = prune_shared_cache(dry_run=True)
    assert preview.idle_keys == 1
    assert not preview.empty_databases and not preview.expired_databases
    assert list(folder.iterdir()) == [bases]
    assert prune_shared_cache() == preview
    assert not folder.exists()


def test_recently_closed_store_does_not_get_new_sidecars_or_an_activity_reset(
    workspace: Path,
) -> None:
    db = _empty_store(workspace)
    before = _metadata(db.parent)
    assert prune_shared_cache().idle_keys == 0
    assert _metadata(db.parent) == before


@pytest.mark.skipif(os.name != "posix", reason="requires directory locking")
def test_explicit_keys_only_retire_selected_closed_stores(
    workspace: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    other = _empty_store(tmp_path / "unrelated")
    stale = default_base_snapshot(tmp_path / "unrelated", "b" * 40)
    stale.parent.mkdir()
    stale.write_text("{}")
    before = _metadata(other.parent)
    (workspace / "tax.py").write_text("def tax(amount): return amount * 0.1\n")
    with CodeMap(workspace) as cm:
        cm.index.sync()
        db = cm.artifacts.db_path
        snapshot = default_base_snapshot(workspace, "c" * 40)
        snapshot.parent.mkdir()
        snapshot.write_text("{}")
        keys = tmp_path / "retired.txt"
        keys.write_text((db.parent.name + "\n") * 2)
        args = ["prune", "--shared", "--keys-from", str(keys), "--max-age-days", "0"]
        # A live store vetoes all changes including individual rows and snapshots.
        assert main(args) == 1
        busy = json.loads(capsys.readouterr().out)
        assert busy["skipped_databases"] == [str(db)]
        assert busy["artifact_rows"] == 0
        assert snapshot.exists() and cm.artifacts.count() == 1
        assert cm.source.symbol("tax")["matches"]
    retained = _metadata(db.parent)
    assert main(args[:-2]) == 1
    assert json.loads(capsys.readouterr().out)["idle_keys"] == 0
    assert main([*args, "--dry-run"]) == 0
    preview = json.loads(capsys.readouterr().out)
    assert preview["keys_scanned"] == preview["idle_keys"] == 1
    assert preview["artifact_rows"] == 1
    assert _metadata(db.parent) == retained
    assert main(args) == 0
    actual = json.loads(capsys.readouterr().out)
    assert actual["removable_disk_bytes"] == preview["removable_disk_bytes"]
    assert not db.parent.exists()
    assert main(args) == 0
    assert json.loads(capsys.readouterr().out)["keys_scanned"] == 0
    assert _metadata(other.parent) == before


@pytest.mark.parametrize("bad", ["", "../outside", "f" * 23, "A" * 24, "/tmp", " "])
def test_invalid_key_list_fails_before_any_prune(
    workspace: Path, tmp_path: Path, bad: str
) -> None:
    db = _empty_store(workspace)
    keys = tmp_path / "selection"
    args = ["prune", "--keys-from", str(keys), "--max-age-days", "0"]
    keys.write_text(db.parent.name + "\n" + bad + "\n" if bad else "")
    with pytest.raises(SystemExit, match="requires --shared"):
        main(args)
    with pytest.raises(SystemExit, match="cache key"):
        main([*args, "--shared"])
    assert db.is_file()


def test_explicit_selection_never_partially_prunes_unknown_or_linked_keys(
    workspace: Path, tmp_path: Path
) -> None:
    db = _empty_store(workspace)
    snapshot = default_base_snapshot(workspace, "a" * 40)
    snapshot.parent.mkdir()
    snapshot.write_text("{}")
    (db.parent / "unrelated.txt").write_text("keep")
    alias = db.parent.parent / ("e" * 24)
    alias.symlink_to(db.parent, target_is_directory=True)
    before = _metadata(db.parent)
    report = prune_shared_cache(keys=[db.parent.name, alias.name], max_age_days=0)
    assert len(report.skipped_databases) == 2
    assert report.idle_keys == 0
    assert before == _metadata(db.parent)
