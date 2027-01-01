"""Cold navigation shares SQLite inputs without sharing freshness outcomes."""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path
from unittest.mock import patch

import pytest
from contract_assertions import assert_object, assert_records
from test_structural_locality import _codemap, _write
from test_structural_locality_freshness import assert_navigation_retry_freshness

from hashmarks.navigation_table import navigation_table
from hashmarks.store import _queries


def _read_counts(report: dict[str, object]) -> dict[str, object]:
    costs = assert_object(report["diagnostics"])
    return assert_object(assert_object(costs["accepted_read"])["store_reads"])


def test_first_profile_batches_visible_callers_but_rechecks_each_use(
    tmp_path: Path,
) -> None:
    _write(tmp_path, "lib.py", "def compute(value): return value + 1\n")
    for n in range(32):
        _write(
            tmp_path,
            f"caller{n}.py",
            "from lib import compute\ndef invoke(): return compute(1)\n",
        )
    with _codemap(tmp_path) as cm:
        cm.index.sync()
        with (
            patch.object(
                cm.index, "needs_reconcile", wraps=cm.index.needs_reconcile
            ) as checks,
            patch.object(cm.store, "file_row", side_effect=AssertionError),
        ):
            report = cm.structure.navigation_profile(
                ["lib.py::compute"], result_mode="diagnostics"
            )
        counts = _read_counts(report)
        assert (
            counts["store_file_row_batches"] == counts["store_file_reuse_batches"] == 2
        )
        assert counts["store_singleton_file_batches"] == 2
        assert counts["store_reconciliation_reuse"] == checks.call_count > 32
        read = assert_object(assert_object(report["diagnostics"])["accepted_read"])
        work = assert_object(read["reconciliation"])
        assert work["checks"] == work["digests"] == checks.call_count
        duration = read["seconds"]
        assert isinstance(duration, float)
        for key in ("admission_seconds", "digest_seconds", "artifact_seconds"):
            elapsed = work[key]
            assert isinstance(elapsed, float) and 0 <= elapsed <= duration
        assert f"{checks.call_count} checks" in navigation_table(report)
        profile = assert_object(report["profile"])
        (target,) = assert_records(profile["targets"])
        assert assert_object(target["dimensions"])["target_exact_caller_count"] == 32
        assert profile == cm.structure.navigation_profile(["lib.py::compute"])


def test_overlap_loads_only_the_bounded_sample(tmp_path: Path) -> None:
    for name in ("a", "b", "c"):
        _write(tmp_path, f"{name}.py", "TIMEOUT = 12\n")
    with _codemap(tmp_path) as cm:
        cm.index.sync()
        with patch.object(cm.store, "file_rows", wraps=cm.store.file_rows) as batch:
            report = cm.structure.navigation_profile(
                overlap=True, overlap_file_limit=2, result_mode="diagnostics"
            )
        assert [call.args[0] for call in batch.call_args_list] == [["a.py", "b.py"]]
    overlap = assert_object(assert_object(report["profile"])["overlap"])
    assert overlap["files_observed"] == 2 and overlap["more_files"] is True
    assert overlap["negative_evidence_admissible"] is False


def test_reconciliation_budget_falls_back_without_truncating_members(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(_queries, "_MAX_RECONCILIATION_ROWS", 2)
    paths = ["a.py", "b.py", "c.py"]
    for path in paths:
        _write(tmp_path, path, "VALUE = 1\n")
    with _codemap(tmp_path) as cm:
        cm.index.sync()
        with cm.store.reconciliation_snapshot():
            cm.store.preload_reconciliation_rows(paths)
            with patch.object(cm.store, "file_row", wraps=cm.store.file_row) as point:
                for path in paths:
                    assert not cm.index.needs_reconcile(path)
                point.assert_called_once_with("c.py")
            _write(tmp_path, "a.py", "VALUE = 2\n")
            assert cm.index.needs_reconcile("a.py")
        assert not cm.store._db.in_transaction
        cm.index.sync()
        assert not cm.index.needs_reconcile("a.py")


def test_indirect_row_reuse_ends_with_the_snapshot_even_on_error(
    tmp_path: Path,
) -> None:
    _write(tmp_path, "module.py", "VALUE = 1\n")
    with _codemap(tmp_path) as cm:
        cm.index.sync()
        cm.store.reset_read_counters()
        with pytest.raises(LookupError), cm.store.reconciliation_snapshot():
            assert not cm.index.needs_reconcile("module.py")
            with cm.store.reconciliation_snapshot():
                assert not cm.index.needs_reconcile("module.py")
            raise LookupError("abandon this measurement")
        counts = cm.store.read_counters()
        assert (
            counts["reconciliation_point_read"] == counts["reconciliation_reuse"] == 1
        )
        assert counts["singleton_file_batches"] == counts["file_reuse_batches"] == 1
        # A later read must see derived evidence disappearing even if neither
        # the file bytes nor the generation changed.
        cm.store._db.execute("DELETE FROM derived_node WHERE path='module.py'")
        cm.store._db.commit()
        with cm.store.reconciliation_snapshot():
            assert cm.index.needs_reconcile("module.py")


def test_first_read_edit_releases_snapshot_before_reconciliation(
    tmp_path: Path,
) -> None:
    _write(tmp_path, "worker.py", "def original(): return 1\n")
    with _codemap(tmp_path) as cm:
        preload = cm.store.preload_reconciliation_rows
        changed = False

        def edit_after_preload(paths: Iterable[str]) -> None:
            nonlocal changed
            preload(paths)
            if not changed:
                changed = True
                _write(tmp_path, "worker.py", "def updated(): return 42\n")

        with patch.object(
            cm.store, "preload_reconciliation_rows", side_effect=edit_after_preload
        ):
            report = cm.structure.navigation_profile(result_mode="diagnostics")
        costs = assert_object(report["diagnostics"])
        assert assert_object(costs["observation"])["abandoned_attempts"] == 1
        assert_navigation_retry_freshness(
            assert_object(report["profile"]), cm.structure.navigation_profile()
        )
        assert "worker.py::updated" in str(report["profile"])


def test_concurrent_publication_invalidates_the_cold_read(tmp_path: Path) -> None:
    _write(tmp_path, "worker.py", "def original(): return 1\n")
    with _codemap(tmp_path) as cm, _codemap(tmp_path) as writer:
        preload = cm.store.preload_reconciliation_rows
        published = False

        def publish_after_preload(paths: Iterable[str]) -> None:
            nonlocal published
            preload(paths)
            if not published:
                published = True
                writer.store.bump_generation()

        with (
            patch.object(
                cm.store,
                "preload_reconciliation_rows",
                side_effect=publish_after_preload,
            ),
            pytest.raises(RuntimeError, match="generation changed"),
        ):
            cm.structure.navigation_profile()
        assert published and not cm.store._db.in_transaction
        assert cm.store.generation() == writer.store.generation()
        assert cm.structure.navigation_profile()["targets"]
