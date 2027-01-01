import sqlite3
from pathlib import Path
from typing import Never
from unittest.mock import Mock, patch

import pytest

from hashmarks.codemap import CodeMap
from hashmarks.file_store import UnstableFileError


def _repo(root: Path, count: int = 12) -> None:
    src = root / "src"
    src.mkdir()
    for index in range(count):
        (src / f"m{index:03d}.py").write_text(f"VALUE = {index}\n", encoding="utf-8")


def test_warm_reconciliation_preserves_exact_workspace_identity(tmp_path: Path) -> None:
    _repo(tmp_path)
    with CodeMap(tmp_path) as codemap:
        first = codemap.index.sync()
    with CodeMap(tmp_path) as codemap:
        second = codemap.index.sync()
    assert second.workspace_fingerprint == first.workspace_fingerprint
    assert second.parsed_artifacts == 0
    assert second.reused_artifacts == first.indexed


def test_batched_digest_failure_falls_back_without_losing_peer_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _repo(tmp_path)
    with CodeMap(tmp_path) as codemap:
        first = codemap.index.sync()
    with CodeMap(tmp_path) as codemap:

        def fail_batch(*args: object, **kwargs: object) -> Never:
            raise UnstableFileError("synthetic batch instability")

        monkeypatch.setattr(codemap.file_store, "digest_many_info", fail_batch)
        second = codemap.index.sync()
        assert second.economics["digest_batches"] == {
            "attempted": 1,
            "failed": 1,
            "fallback_files": 12,
        }
    assert second.workspace_fingerprint == first.workspace_fingerprint
    assert second.skipped == 0
    assert second.parsed_artifacts == 0
    assert second.reused_artifacts == first.indexed


def test_warm_batch_uses_compact_rows_and_batched_digests(tmp_path: Path) -> None:
    _repo(tmp_path)
    with CodeMap(tmp_path) as cm:
        first = cm.index.sync()
        cm.file_store.reset_stats()
        with (
            patch.object(cm.index, "_sync_file_digest", side_effect=AssertionError),
            patch.object(cm.store, "file_row", side_effect=AssertionError),
            patch.object(cm.store, "has_derived_nodes", side_effect=AssertionError),
        ):
            warm = cm.index.sync(include_base_snapshot=False)
        assert warm.generation == first.generation
        assert warm.reused_artifacts == first.indexed == 12
        assert warm.economics["persisted_file_writes"] == 0
        assert cm.file_store.stats()["metadata_checks"] == first.indexed


def test_sync_reports_phase_costs_without_changing_repository_identity(
    tmp_path: Path,
) -> None:
    _repo(tmp_path, count=2)
    with CodeMap(tmp_path) as cm:
        first = cm.index.sync()
        with patch.object(cm.file_store, "digest_many_info", return_value={}):
            fallback = cm.index.sync(["src/m000.py"])
        assert fallback.economics["digest_batches"] == {
            "attempted": 1,
            "failed": 0,
            "fallback_files": 1,
        }
        warm = cm.index.sync(include_base_snapshot=False)
        assert (
            first.workspace_fingerprint
            == fallback.workspace_fingerprint
            == warm.workspace_fingerprint
        )
        assert first.generation == fallback.generation == warm.generation
        assert cm.index.status()["last_index_economics"] == warm.economics
        assert warm.economics["digest_batches"] == {
            "attempted": 1,
            "failed": 0,
            "fallback_files": 0,
        }
        for result in (first, fallback, warm):
            phases = result.economics["phase_seconds"]
            assert set(phases) == {
                "discovery",
                "digest_batches",
                "reuse_rows",
                "file_reconciliation",
            }
            assert all(value >= 0 for value in phases.values())
            assert sum(phases.values()) <= result.seconds


@pytest.mark.parametrize(
    "change",
    [
        "UPDATE file_map SET file_digest='stale' WHERE path=?",
        "UPDATE file_map SET artifact_key='stale' WHERE path=?",
        "UPDATE file_map SET evidence_visibility='outline' WHERE path=?",
        "UPDATE file_map SET module_name='other' WHERE path=?",
        "DELETE FROM derived_node WHERE path=?",
    ],
)
def test_batch_and_single_file_checks_reject_each_stale_field(
    tmp_path: Path, change: str
) -> None:
    _repo(tmp_path, count=2)
    path = "src/m000.py"
    with CodeMap(tmp_path) as cm:
        first = cm.index.sync()
        expected = cm.store.file_reuse_rows([path])
        assert not cm.index.needs_reconcile(path)
        cm.store._db.execute(change, (path,))
        cm.store._db.commit()
        assert cm.index.needs_reconcile(path)
        repaired = cm.index.sync()
        assert repaired.economics["persisted_file_writes"] == 1
        assert repaired.workspace_fingerprint == first.workspace_fingerprint
        assert cm.store.file_reuse_rows([path]) == expected
        assert not cm.index.needs_reconcile(path)


def test_compact_reuse_rows_match_per_path_authority(tmp_path: Path) -> None:
    _repo(tmp_path)
    with CodeMap(tmp_path) as codemap:
        codemap.index.sync()
        paths = sorted(codemap.store.paths())
        compact = codemap.store.file_reuse_rows(paths)
        for path in paths:
            row = codemap.store.file_row(path)
            assert row is not None
            assert compact[path] == (
                str(row["file_digest"]),
                str(row["artifact_key"]),
                str(row["evidence_visibility"]),
                str(row["module_name"] or ""),
                codemap.store.has_derived_nodes(path),
            )


def test_compact_rows_stream_only_requested_paths_in_bounded_batches(
    tmp_path: Path,
) -> None:
    requested = ["a.py", "m'iddle.py", "末尾.txt"]
    for name in [*requested, "unrequested.py"]:
        (tmp_path / name).write_text("VALUE = 1\n")
    # One hit per batch, with missing paths on both sides of the middle hit.
    paths = requested + [f"b{i}" for i in range(499)] + [f"n{i}" for i in range(499)]
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        db = cm.store._db
        original_factory = db.row_factory
        named_row = Mock(wraps=original_factory)
        db.row_factory = named_row
        previous_limit = db.setlimit(sqlite3.SQLITE_LIMIT_VARIABLE_NUMBER, 500)
        statements: list[str] = []
        db.set_trace_callback(statements.append)
        try:
            assert cm.store.file_reuse_rows([""]) == {}
            assert not statements
            rows = cm.store.file_reuse_rows(reversed(paths + paths))
            named_row.assert_not_called()
            assert db.row_factory is named_row
        finally:
            db.row_factory = original_factory
            db.set_trace_callback(None)
            db.setlimit(sqlite3.SQLITE_LIMIT_VARIABLE_NUMBER, previous_limit)
        assert len(statements) == 3
        assert set(rows) == set(requested)
        assert rows["末尾.txt"][3] == ""
        for path in requested:
            row = cm.store.file_row(path)
            assert row is not None
            assert rows[path][0] == row["file_digest"]
            assert rows[path][4] is True


def test_new_files_need_no_single_row_recheck_after_batched_lookup(
    tmp_path: Path,
) -> None:
    _repo(tmp_path)
    with CodeMap(tmp_path) as cm:
        with patch.object(cm.store, "file_row", side_effect=AssertionError):
            cold = cm.index.sync(include_base_snapshot=False)
            (tmp_path / "src/added.py").write_text("VALUE = 42\n")
            mixed = cm.index.sync(include_base_snapshot=False)
        assert cold.parsed_artifacts == 12
        assert mixed.indexed == 13 and mixed.reused_artifacts == 12
        assert mixed.workspace_fingerprint != cold.workspace_fingerprint
        assert cm.index.is_current("src/added.py")
