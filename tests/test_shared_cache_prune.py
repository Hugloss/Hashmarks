from __future__ import annotations

import json
import os
import sqlite3
import time
from contextlib import closing
from pathlib import Path

import pytest

import hashmarks.codemap.cache_locations as cache_locations


def _age(path: Path, days: float) -> None:
    moment = time.time() - days * 86400
    os.utime(path, (moment, moment))


@pytest.fixture
def shared_root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = tmp_path / "shared"
    monkeypatch.setattr(cache_locations, "_shared_root", lambda: root)
    monkeypatch.setattr(cache_locations, "git_common_dir", lambda repo: repo / ".git")
    return root


def test_prune_shared_cache_removes_only_stale_bases(shared_root: Path) -> None:
    stale = cache_locations.default_base_snapshot(shared_root.parent, "a" * 40)
    fresh = cache_locations.default_base_snapshot(shared_root.parent, "b" * 64)
    db = cache_locations.default_artifact_db(shared_root.parent)
    for path in (stale, fresh, db):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("{}")
    _age(stale, 30)
    _age(db, 30)

    report = cache_locations.prune_shared_cache()

    assert report.removed == (stale,)
    assert fresh.exists() and db.exists()


def test_maybe_prune_shared_cache_throttles(shared_root: Path) -> None:
    stale = cache_locations.default_base_snapshot(shared_root.parent, "a" * 40)
    stale.parent.mkdir(parents=True)
    stale.write_text("{}")
    _age(stale, 30)

    db = cache_locations.default_artifact_db(shared_root.parent)
    first = cache_locations.maybe_prune_shared_cache(db)
    second = cache_locations.maybe_prune_shared_cache(db)

    assert first is not None and first.removed == (stale,)
    assert second is None


def test_prune_shared_cache_rejects_non_finite_age(shared_root: Path) -> None:
    with pytest.raises(ValueError, match="finite, non-negative"):
        cache_locations.prune_shared_cache(max_age_days=float("inf"))


def test_shared_prune_reclaims_replaced_revisions_without_unlinking_the_live_db(
    shared_root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    from hashmarks.cli import main
    from hashmarks.codemap import CodeMap

    repo = shared_root.parent / "repo"
    repo.mkdir()
    member = repo / "cart.py"
    with CodeMap(repo) as cm:
        db = cm.artifacts.db_path
        for revision in range(12):
            member.write_text(f"def due(amount): return amount - {revision}\n")
            cm.index.sync()
        assert cm.artifacts.count() == 12
        with closing(sqlite3.connect(db)) as writer:
            writer.execute(
                "UPDATE artifact SET created = ?", (time.time() - 50 * 86400,)
            )
            writer.commit()
        member.write_text("def final_price(amount): return amount - 12\n")
        cm.index.sync()
        with closing(sqlite3.connect(db)) as writer:
            writer.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        before = db.stat()
        assert main(["prune", "--shared", "--dry-run"]) == 0
        preview = json.loads(capsys.readouterr().out)
        assert preview["artifact_rows"] == 12
        assert cm.artifacts.count() == 13
        assert main(["prune", "--shared"]) == 0
        report = json.loads(capsys.readouterr().out)
        assert report["artifact_rows"] == preview["artifact_rows"]
        assert report["artifact_payload_bytes"] == preview["artifact_payload_bytes"]
        assert report["reclaimed_bytes"] > 0
        assert db.stat().st_ino == before.st_ino
        assert db.stat().st_size < before.st_size
        assert cm.artifacts.count() == 1
        assert cm.source.symbol("final_price")["matches"]
    with CodeMap(repo, state_dir=shared_root.parent / "cold") as reopened:
        result = reopened.index.sync()
        assert result.reused_artifacts == 1
        assert reopened.source.symbol("final_price")["matches"]


def test_prune_skips_busy_database_without_losing_rows(shared_root: Path) -> None:
    from hashmarks.codemap import CodeMap

    repo = shared_root.parent / "repo"
    repo.mkdir()
    (repo / "app.py").write_text("def calculate(): pass\n")
    with CodeMap(repo) as cm:
        cm.index.sync()
        with closing(sqlite3.connect(cm.artifacts.db_path)) as writer:
            writer.execute("BEGIN IMMEDIATE")
            report = cache_locations.prune_shared_cache(max_age_days=0)
            assert report.skipped_databases == (cm.artifacts.db_path,)
            writer.rollback()
        assert cm.artifacts.count() == 1


def test_shared_prune_requires_real_cache_addresses(shared_root: Path) -> None:
    root = shared_root / ("a" * 24)
    bases = root / "bases"
    bases.mkdir(parents=True)
    note = bases / "important.json"
    note.write_text("keep")
    stale = shared_root / "unrelated" / "bases" / ("b" * 40 + ".json")
    stale.parent.mkdir(parents=True)
    stale.write_text("keep")
    (bases / ("d" * 40 + ".json")).symlink_to(stale)
    for path in (note, stale):
        _age(path, 30)
    assert not cache_locations.prune_shared_cache().removed
    assert note.exists() and stale.exists()


def test_automatic_prune_expires_old_artifacts_and_rebuilds_after_reopen(
    shared_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from hashmarks.codemap import CodeMap

    repo = shared_root.parent / "repo"
    repo.mkdir()
    (repo / "src.py").write_text("def calculate(total): return total + 1\n")
    with CodeMap(repo) as cm:
        cm.index.sync()
        db = cm.artifacts.db_path
    with closing(sqlite3.connect(db)) as writer:
        writer.execute("UPDATE artifact SET created=?", (time.time() - 90 * 86400,))
        writer.commit()
    marker = db.parent / ".prune-last-run"
    marker.touch()
    _age(marker, 30)
    monkeypatch.setenv("HASHMARKS_DISABLE_AUTO_PRUNE", "1")
    with CodeMap(repo) as cm:
        assert cm.artifacts.count() == 1
    monkeypatch.delenv("HASHMARKS_DISABLE_AUTO_PRUNE")
    with CodeMap(repo, state_dir=shared_root.parent / "rebuild") as cm:
        assert cm.artifacts.count() == 0
        assert cm.index.sync().parsed_artifacts == 1
        assert cm.source.symbol("calculate")["matches"]
    assert db.is_file()


def test_linked_snapshot_root_and_sqlite_sidecar_do_not_escape(
    shared_root: Path,
) -> None:
    folder = shared_root / ("c" * 24)
    folder.mkdir(parents=True)
    other = shared_root.parent / "outside"
    other.mkdir()
    saved = other / ("a" * 40 + ".json")
    saved.write_text("unchanged")
    _age(saved, 40)
    (folder / "bases").symlink_to(other, target_is_directory=True)
    db = folder / "artifacts.sqlite3"
    db.write_bytes(b"untouched")
    (folder / "artifacts.sqlite3-wal").symlink_to(saved)
    report = cache_locations.prune_shared_cache(max_age_days=0)
    assert report.skipped_databases == (db,)
    assert db.read_bytes() == b"untouched"
    assert saved.read_text() == "unchanged"


def test_opening_one_workspace_cannot_prune_another(
    shared_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from hashmarks.codemap import CodeMap

    here, other = (shared_root.parent / name for name in ("here", "other"))
    monkeypatch.setenv("HASHMARKS_DISABLE_AUTO_PRUNE", "1")
    for repo in (here, other):
        repo.mkdir()
        (repo / "src.py").write_text("def price(): return 42\n")
        with CodeMap(repo) as cm:
            cm.index.sync()
        with closing(sqlite3.connect(cache_locations.default_artifact_db(repo))) as db:
            db.execute("UPDATE artifact SET created=?", (time.time() - 90 * 86400,))
            db.commit()
    unrelated = cache_locations.default_artifact_db(other)
    before = unrelated.stat().st_mtime_ns
    monkeypatch.delenv("HASHMARKS_DISABLE_AUTO_PRUNE")
    with CodeMap(here) as cm:
        assert cm.artifacts.count() == 0
    assert unrelated.stat().st_mtime_ns == before
    assert not (unrelated.parent / ".prune-last-run").exists()
    with closing(sqlite3.connect(unrelated)) as db:
        assert db.execute("SELECT COUNT(*) FROM artifact").fetchone() == (1,)
    assert cache_locations.prune_shared_cache().artifact_rows == 1
