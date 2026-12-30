"""Only SQLite work in the accepted navigation observation contributes timings."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

import pytest
from contract_assertions import assert_object
from test_structural_locality import _codemap, _write

from hashmarks.navigation_table import navigation_table
from hashmarks.store import _queries, _symbol_sql


def _read(report: dict[str, object]) -> dict[str, object]:
    return assert_object(assert_object(report["diagnostics"])["accepted_read"])


def test_navigation_measures_each_sql_shape_without_changing_evidence(
    tmp_path: Path,
) -> None:
    _write(tmp_path, "owner.py", "class Writer:\n    def save(self): pass\n")
    for path in ("a.py", "b.py"):
        _write(
            tmp_path,
            path,
            "def run(client): return client.save()\n" + "# padding\n" * 10,
        )
    with _codemap(tmp_path) as cm:
        targets = ["owner.py::Writer.save"]
        profile = cm.structure.navigation_profile
        report = profile(targets, result_mode="diagnostics")
        warm = profile(targets, result_mode="diagnostics")
        assert report["profile"] == warm["profile"] == profile(targets)
    read = _read(report)
    costs = assert_object(read["symbol_sql"])
    counts = assert_object(read["store_reads"])
    single = assert_object(costs["owner_single"])
    assert (
        single["searches"]
        == single["statements"]
        == counts["store_visible_symbol_single_owner"]
        == 2
    )
    assert single["rows"] == single["largest_group"] == 2
    assert single["groups"] == 1
    assert "client" not in json.dumps(costs) and "a.py" not in json.dumps(costs)
    assert "Singleton owner searches" in navigation_table(report)
    assert _read(warm)["symbol_sql"] == {}
    assert "Symbol SQLite" not in navigation_table(warm)


def test_sql_timing_excludes_cache_hits_and_python_work(tmp_path: Path) -> None:
    _write(tmp_path, "a.py", "def f(): pass\ndef g(): pass\ndef g(): pass\n")
    with _codemap(tmp_path) as cm:
        cm.index.sync()
        store = cm.store
        lookup = store.visible_owner_candidates
        with (
            store.reconciliation_snapshot(),
            store.observe_symbol_sql() as costs,
            patch.object(
                _symbol_sql, "perf_counter_ns", side_effect=[0, 5, 10, 17]
            ) as clock,
        ):
            assert len(lookup("a.py", ["f"])["f"]) == 1
            assert len(lookup("a.py", ["f"])["f"]) == 1
            assert clock.call_count == 4
        assert costs.record() == {
            "owner_single": {
                "statements": 1,
                "searches": 1,
                "rows": 1,
                "execute_seconds": 5e-9,
                "fetch_seconds": 7e-9,
                "seconds": 12e-9,
            }
        }
        with store.reconciliation_snapshot(), store.observe_symbol_sql() as outer:
            result = lookup("a.py", ["f", "g", "absent"])
            assert [len(result[q]) for q in ("f", "g", "absent")] == [1, 2, 0]
            with store.observe_symbol_sql() as nested:
                store.preload_visible_names(["f", "g"], 65)
                assert store.visible_symbol_candidates("f", limit=65) == result["f"]
            assert (
                store.visible_symbol_candidates("f", path="a.py", limit=1)
                == result["f"]
            )
        groups = outer.record()
        assert set(groups) == {"owner_batch", "scoped_single"}
        assert groups["owner_batch"]["statements"] == 1
        assert groups["owner_batch"]["rows"] == groups["owner_batch"]["searches"] == 3
        assert nested.record()["name_batch"]["rows"] == 3
        with patch.object(_symbol_sql, "perf_counter_ns", side_effect=AssertionError):
            assert lookup("a.py", ["f", "g", "absent"]) == result
            assert store.visible_symbol_candidates("f") == result["f"]


def test_over_budget_sql_stream_stops_without_partial_evidence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _write(tmp_path, "a.py", "def f(): pass\ndef g(): pass\n" * 4)
    with _codemap(tmp_path) as cm:
        cm.index.sync()
        store = cm.store
        expected = store.visible_symbol_candidates("g", limit=65)
        monkeypatch.setattr(_queries, "_MAX_SYMBOL_ROWS", 1)
        with store.reconciliation_snapshot(), store.observe_symbol_sql() as costs:
            store.preload_visible_names(["f", "g"], 65)
            assert store.visible_symbol_candidates("g", limit=65) == expected
        assert costs.record()["name_batch"]["rows"] == 2
        assert costs.record()["global_single"]["rows"] == len(expected)


def test_stream_clock_skips_intervening_consumer_work(tmp_path: Path) -> None:
    _write(tmp_path, "a.py", "def f(): pass\ndef g(): pass\n")
    with _codemap(tmp_path) as cm:
        cm.index.sync()
        store = cm.store
        # Execute, two rows and the end-of-stream step. The gaps between
        # these intervals represent time spent outside the SQLite adapter.
        ticks = [0, 5, 50, 53, 100, 107, 200, 202]
        with (
            store.observe_symbol_sql() as costs,
            patch.object(_symbol_sql, "perf_counter_ns", side_effect=ticks),
        ):
            rows = store.visible_owner_candidates("a.py", ["f", "g"])
        assert [len(rows[q]) for q in ("f", "g")] == [1, 1]
        assert costs.record() == {
            "owner_batch": {
                "statements": 1,
                "searches": 2,
                "rows": 2,
                "execute_seconds": 5e-9,
                "fetch_seconds": 12e-9,
                "seconds": 17e-9,
            }
        }


def test_group_counts_ignore_empty_and_cached_groups(tmp_path: Path) -> None:
    _write(tmp_path, "a.py", "def f(): pass\ndef g(): pass\n")
    with _codemap(tmp_path) as cm:
        cm.index.sync()
        store = cm.store
        with store.reconciliation_snapshot(), store.observe_symbol_sql() as costs:
            for names in (["f", "g"], ["f"], [], ["missing"]):
                store.begin_caller_group()
                for name in names:
                    store.visible_owner_candidates("a.py", [name])
        single = costs.record()["owner_single"]
        assert single["groups"] == single["largest_group"] == 2
        assert single["statements"] == 3 and single["rows"] == 2
