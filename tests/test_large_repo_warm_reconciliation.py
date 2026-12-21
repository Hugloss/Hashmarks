from pathlib import Path
from typing import Never
from unittest.mock import patch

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
