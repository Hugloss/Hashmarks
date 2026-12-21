"""Only the ordered SQLite probe is shared between call sites."""

from __future__ import annotations

from pathlib import Path

import pytest
from contract_assertions import assert_object, assert_records
from test_structural_locality import _codemap, _write

from hashmarks.codemap import store_queries


def _reads(report: dict[str, object]) -> dict[str, object]:
    costs = assert_object(report["diagnostics"])
    return assert_object(assert_object(costs["accepted_read"])["store_reads"])


def test_same_search_keeps_caller_specific_imports(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    targets = ["a.py::run", "b.py::run"]
    for i, path in enumerate(("a.py", "b.py")):
        _write(
            tmp_path,
            f"lib{i}.py",
            "def helper(value):\n" + "    value += 1\n" * i + "    return value\n",
        )
        _write(
            tmp_path,
            path,
            f"from lib{i} import helper\ndef run():\n    helper(1)\n    return helper(2)\n",
        )
    with _codemap(tmp_path) as cm:
        cm.index.sync()
        report = cm.structure.navigation_profile(targets, result_mode="diagnostics")
    reads = _reads(report)
    assert reads["store_visible_symbol_candidates"] == 1
    hits = reads["store_visible_symbol_candidate_reuse"]
    assert isinstance(hits, int) and hits > 1
    rows = assert_records(assert_object(report["profile"])["targets"])
    assert {assert_object(row["dimensions"])["context_lines"] for row in rows} == {5, 6}

    monkeypatch.setattr(store_queries, "_MAX_CANDIDATE_SEARCHES", 0)
    with _codemap(tmp_path) as cm:
        uncached = cm.structure.navigation_profile(targets, result_mode="diagnostics")
    assert uncached["profile"] == report["profile"]
    direct = _reads(uncached)
    assert (
        direct["store_visible_symbol_candidates"]
        == direct["store_visible_symbol_candidate_bypass"]
        == hits + 1
    )
    assert direct["store_reconciliation_reuse"] == reads["store_reconciliation_reuse"]


def test_repeated_search_keeps_ambiguity_lookahead(tmp_path: Path) -> None:
    _write(
        tmp_path, "a.py", "def helper(): pass\ndef run():\n    helper()\n    helper()\n"
    )
    for n in range(64):
        _write(tmp_path, f"other{n}.py", "def helper(): pass\n")
    with _codemap(tmp_path) as cm:
        report = cm.structure.navigation_profile(
            ["a.py::run"], result_mode="diagnostics"
        )
    reads = _reads(report)
    assert (
        reads["store_visible_symbol_candidates"]
        == reads["store_visible_symbol_candidate_reuse"]
        == 1
    )
    (row,) = assert_records(assert_object(report["profile"])["targets"])
    assert assert_object(row["coverage"])["candidate_search_bounded"] is True
    dimensions = assert_object(row["dimensions"])
    assert dimensions["unresolved_call_count"] == 2
    assert dimensions["symbol_count"] == 1


def test_exact_probes_are_independent_and_discarded_on_error(tmp_path: Path) -> None:
    for name in ("a.py", "b.py"):
        _write(tmp_path, name, "class Owner:\n    def café(self): pass\n")
    with _codemap(tmp_path) as cm:
        cm.index.sync()
        lookup = cm.store.visible_symbol_candidates
        expected = lookup("café", limit=2)
        assert [row["path"] for row in expected] == ["a.py", "b.py"]
        cm.store.reset_read_counters()
        with (
            pytest.raises(ValueError, match="limit"),
            cm.store.reconciliation_snapshot(),
        ):
            assert lookup("café", limit=1) == expected[:1]
            lookup("café", limit=2)[0].clear()
            with cm.store.reconciliation_snapshot():
                hit = lookup("café", limit=2)
                assert hit == expected
                hit.pop().clear()
            assert lookup("café", limit=2) == expected
            assert lookup("Café", limit=2) == []
            assert lookup("café", path="a.py", limit=2) == []
            assert cm.store.symbol_candidates_at_path("a.py", "café") == expected[:1]
            assert lookup("Owner.café", path="b.py") == expected[1:]
            assert lookup("Owner.café", path="a.py") == expected[:1]
            lookup("café", limit=0)
        assert cm.store.read_counters()["visible_symbol_candidate_reuse"] == 2
        cm.store._db.execute(
            "UPDATE file_map SET evidence_visibility='deny' WHERE path='b.py'"
        )
        cm.store._db.commit()
        with cm.store.reconciliation_snapshot():
            assert lookup("café", limit=2) == expected[:1]


def test_empty_probe_budget_and_new_declaration(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(store_queries, "_MAX_CANDIDATE_SEARCHES", 1)
    _write(tmp_path, "a.py", "def helper(): pass\n")
    with _codemap(tmp_path) as cm:
        cm.index.sync()
        lookup = cm.store.visible_symbol_candidates
        with cm.store.reconciliation_snapshot():
            lookup("new").append({})
            assert not lookup("new")
            assert lookup("helper") == lookup("helper") != []
        assert cm.store.read_counters()["visible_symbol_candidate_bypass"] == 2
        _write(tmp_path, "a.py", "def new(): pass\n")
        cm.index.sync()
        with cm.store.reconciliation_snapshot():
            assert lookup("new")
            assert not lookup("helper")


@pytest.mark.parametrize("budget", ["_MAX_SYMBOL_ROWS", "_MAX_SYMBOL_TEXT_BYTES"])
def test_probe_budget_never_shortens_results(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, budget: str
) -> None:
    monkeypatch.setattr(store_queries, budget, 1)
    _write(tmp_path, "a.py", "def f(): pass\ndef f(): pass\n")
    with _codemap(tmp_path) as cm:
        cm.index.sync()
        with cm.store.reconciliation_snapshot():
            for _ in range(2):
                assert len(cm.store.visible_symbol_candidates("f")) == 2
        counts = cm.store.read_counters()
        assert (
            counts["visible_symbol_candidates"]
            == counts["visible_symbol_candidate_bypass"]
            == 2
        )
