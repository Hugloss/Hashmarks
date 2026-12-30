"""Only the ordered SQLite probe is shared between call sites."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import Mock, patch

import pytest
from contract_assertions import assert_object, assert_records
from test_structural_locality import _codemap, _write

from hashmarks.codemap import import_resolution
from hashmarks.navigation_table import navigation_table
from hashmarks.store import _queries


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

    monkeypatch.setattr(_queries, "_MAX_CANDIDATE_SEARCHES", 0)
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
    monkeypatch.setattr(_queries, "_MAX_CANDIDATE_SEARCHES", 1)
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
    monkeypatch.setattr(_queries, budget, 1)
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


def test_owner_batches_preserve_independent_occurrences_and_snapshot(
    tmp_path: Path,
) -> None:
    path = "a.py"
    source = (
        "def repeated(): pass\n" * 4
        + "def café(): pass\ndef after(): pass\nclass C:\n    def nested(self): pass\n"
    )
    _write(tmp_path, path, source)
    _write(tmp_path, "b.py", "def café(): pass\ndef missing(): pass\n")
    names = ["repeated", "missing", "café", "nested", "C", "after", "CAFÉ", "other"]
    with _codemap(tmp_path) as cm:
        cm.index.sync()
        store = cm.store

        def single(name: str) -> list[dict]:
            return store.visible_symbol_candidates(name, path=path, limit=2)

        expected = {name: single(name) for name in names}
        assert len(expected["repeated"]) == 2 and len(expected["after"]) == 1
        assert not expected["nested"] and not expected["missing"]
        store.reset_read_counters()
        with store.reconciliation_snapshot():
            statements: list[str] = []
            store._db.set_trace_callback(statements.append)
            try:
                rows = store.visible_owner_candidates(path, names)
            finally:
                store._db.set_trace_callback(None)
            assert len(statements) == 1 and rows == expected
            rows["café"][0].clear()
            rows["missing"].append({})
            assert store.visible_owner_candidates(path, names) == expected
            assert {name: single(name) for name in names} == expected
            counts = store.read_counters()
            assert counts["visible_symbol_candidate_batches"] == 1
            assert counts["visible_symbol_batched_owners"] == 8
            assert counts["visible_symbol_candidate_reuse"] == 16
        _write(tmp_path, path, "def missing(): pass\ndef repeated(): pass\n")
        cm.index.sync()
        with store.reconciliation_snapshot():
            changed = store.visible_owner_candidates(path, names)
            assert len(changed["repeated"]) == len(changed["missing"]) == 1
            assert not changed["café"]
        store._db.execute(
            "UPDATE file_map SET evidence_visibility='deny' WHERE path='a.py'"
        )
        store._db.commit()
        with store.reconciliation_snapshot():
            assert not any(store.visible_owner_candidates(path, names).values())


def test_owner_batch_budgets_and_mixed_scalar_hits(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(_queries, "_MAX_CANDIDATE_SEARCHES", 1)
    _write(tmp_path, "a.py", "def f(): pass\ndef g(): pass\ndef g(): pass\n")
    with _codemap(tmp_path) as cm:
        cm.index.sync()
        store = cm.store
        batch = store.visible_owner_candidates
        with store.reconciliation_snapshot():
            store.reset_read_counters()
            assert batch("a.py", []) == {}
            for invalid in (["f"] * 9, ["C.f"], [""]):
                with pytest.raises(ValueError):
                    batch("a.py", invalid)
            assert not store.read_counters()
            first = store.visible_symbol_candidates("f", path="a.py", limit=2)
            names = ["f", "g", "absent", "g"]
            result = batch("a.py", names)
            assert result["f"] == first and len(result["g"]) == 2
            assert not result["absent"]
            assert batch("a.py", names) == result
            assert batch("a.py", ["f", "g"])["g"] == result["g"]
            counts = store.read_counters()
            assert counts["visible_symbol_candidate_batches"] == 2
            assert counts["visible_symbol_batched_owners"] == 4
            assert counts["visible_symbol_candidate_bypass"] == 5
            assert counts["visible_symbol_candidate_reuse"] == 3
            assert counts["visible_symbol_candidates"] == 2


def test_selected_qualified_names_share_queries_but_keep_call_resolution(
    tmp_path: Path,
) -> None:
    source = "import lib as api\nfrom lib import first as invoke\ndef run():\n    api.first()\n    invoke()\n    api.second()\n    api.first()\n"
    _write(tmp_path, "run.py", source)
    _write(tmp_path, "lib.py", "def first(): pass\ndef second(): pass\n")
    _write(tmp_path, "other.py", "def first(): pass\ndef second(): pass\n")

    def profile(batch: bool) -> dict[str, object]:
        with _codemap(tmp_path) as cm:
            cm.index.sync()
            measure = cm.structure.navigation_profile
            if batch:
                return measure(["run.py::run"], result_mode="diagnostics")
            with patch.object(cm.store, "preload_visible_names"):
                return measure(["run.py::run"], result_mode="diagnostics")

    old = profile(False)
    new = profile(True)
    assert old["profile"] == new["profile"]
    left, right = _reads(old), _reads(new)
    assert left["store_visible_symbol_global"] == 2
    assert right.get("store_visible_symbol_global", 0) == 0
    assert right["store_visible_symbol_name_batches"] == 1
    # The raw spelling "invoke" is nominated but never selected by the live resolver.
    assert right["store_visible_symbol_batched_names"] == 3
    assert right["store_visible_symbol_prefetched"] == 2
    read = assert_object(assert_object(new["diagnostics"])["accepted_read"])
    groups = assert_object(read["call_candidates"])
    assert groups["outgoing_redirected"] == {"single": 0, "prefetched": 0, "reuse": 1}
    assert "outgoing redirected" in navigation_table(new)
    assert (
        right["store_visible_symbol_candidate_reuse"]
        == left["store_visible_symbol_candidate_reuse"]
    )
    assert "Repository-wide batches" in navigation_table(new)
    for k in ("checks", "digests"):
        assert (
            assert_object(
                assert_object(assert_object(old["diagnostics"])["accepted_read"])[
                    "reconciliation"
                ]
            )[k]
            == assert_object(
                assert_object(assert_object(new["diagnostics"])["accepted_read"])[
                    "reconciliation"
                ]
            )[k]
        )


def test_short_name_batches_keep_each_ordered_lookahead_and_scope(
    tmp_path: Path,
) -> None:
    names = [
        "café",
        "save",
        "missing",
        "one",
        "two",
        "three",
        "four",
        "five",
        "six",
        "seven",
    ]
    _write(tmp_path, "last.py", "def save(): pass\ndef café(): pass\n")
    for n in range(66):
        _write(
            tmp_path,
            f"a{n:02}.py",
            "class C:\n    def save(self): pass\n    def café(self): pass\n",
        )
    with _codemap(tmp_path) as cm:
        cm.index.sync()
        store = cm.store
        lookup = store.visible_symbol_candidates
        expected = {q: lookup(q, limit=65) for q in names}
        for q in names[:2]:
            assert len(expected[q]) == 65 and expected[q][0]["path"] == "last.py"
        store.reset_read_counters()
        store.preload_visible_names(names, 65)
        assert not store.read_counters()
        with store.reconciliation_snapshot():
            sql: list[str] = []
            store._db.set_trace_callback(sql.append)
            try:
                store.preload_visible_names([*names, *names], 65)
                store.preload_visible_names(names, 65)
                assert {q: lookup(q, limit=65) for q in names} == expected
            finally:
                store._db.set_trace_callback(None)
            assert len(sql) == 2
            assert store.read_counters()["visible_symbol_prefetched"] == 10
            lookup("save", limit=65)[0].clear()
            assert lookup("save", limit=65) == expected["save"]
            assert lookup("save", limit=1) == expected["save"][:1]
            assert lookup("save", limit=65, path="a00.py") == []
            assert store.read_counters()["visible_symbol_candidate_reuse"] == 2
        _write(tmp_path, "last.py", "def missing(): pass\n")
        cm.index.sync()
        with store.reconciliation_snapshot():
            store.preload_visible_names(names, 65)
            assert lookup("missing", limit=65)[0]["path"] == "last.py"
            assert all(row["path"] != "last.py" for row in lookup("save", limit=65))


@pytest.mark.parametrize(
    "budget", ["_MAX_SYMBOL_ROWS", "_MAX_SYMBOL_TEXT_BYTES", "_MAX_CANDIDATE_SEARCHES"]
)
def test_name_batch_exhaustion_keeps_full_scalar_search(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, budget: str
) -> None:
    _write(tmp_path, "a.py", "def f(): pass\ndef g(): pass\ndef g(): pass\n")
    with _codemap(tmp_path) as cm:
        cm.index.sync()
        store = cm.store
        expected = store.visible_symbol_candidates("g", limit=2)
        assert len(expected) == 2
        monkeypatch.setattr(
            _queries,
            budget,
            2
            if budget == "_MAX_SYMBOL_ROWS"
            else 10
            if budget == "_MAX_SYMBOL_TEXT_BYTES"
            else 1,
        )
        with store.reconciliation_snapshot():
            store.reset_read_counters()
            store.preload_visible_names(["f", "g"], 2)
            assert store.visible_symbol_candidates("g", limit=2) == expected
            counts = store.read_counters()
            assert counts["visible_symbol_global"] == 1
            assert counts.get("visible_symbol_prefetched", 0) == 0
            assert counts.get("visible_symbol_batch_bypass", 0) == int(
                budget != "_MAX_CANDIDATE_SEARCHES"
            )


@pytest.mark.parametrize("prefix", ["", "client."])
def test_name_batches_only_read_the_selected_call_prefix(
    tmp_path: Path, prefix: str
) -> None:
    _write(
        tmp_path,
        "a.py",
        "def run(client):\n" + "".join(f"    {prefix}op{i}()\n" for i in range(70)),
    )
    with _codemap(tmp_path) as cm:
        cm.index.sync()
        report = cm.structure.navigation_profile(
            ["a.py::run"], result_mode="diagnostics"
        )
        reads = _reads(report)
        assert reads["store_visible_symbol_name_batches"] == 8
        assert (
            reads["store_visible_symbol_batched_names"]
            == reads["store_visible_symbol_prefetched"]
            == 64
        )
        assert reads.get("store_visible_symbol_global", 0) == 0


def test_bare_preload_preserves_live_lookup_order_and_redirects(tmp_path: Path) -> None:
    source = (
        "from lib import true_target as invoke\n"
        "import lib as api\n"
        "def run():\n    invoke()\n    plain()\n    api.other()\n    invoke()\n"
    )
    _write(tmp_path, "run.py", source)
    _write(tmp_path, "lib.py", "def true_target(): pass\ndef other(): pass\n")
    _write(tmp_path, "collision.py", "def invoke(): pass\ndef plain(): pass\n")

    def measure(batch: bool) -> tuple[dict[str, object], list[tuple[str, str]]]:
        with _codemap(tmp_path) as cm:
            cm.index.sync()
            imports = cm.structure.imports
            order = Mock()
            with (
                patch.object(
                    imports,
                    "_python_imported_call_name",
                    wraps=imports._python_imported_call_name,
                ) as alias,
                patch.object(
                    import_resolution,
                    "read_python_source",
                    wraps=import_resolution.read_python_source,
                ) as live,
                patch.object(
                    imports, "_python_call_scope", wraps=imports._python_call_scope
                ) as scope,
                patch.object(
                    cm.store,
                    "visible_symbol_candidates",
                    wraps=cm.store.visible_symbol_candidates,
                ) as query,
                patch.object(
                    cm.store,
                    "preload_visible_names",
                    wraps=cm.store.preload_visible_names if batch else None,
                ),
            ):
                order.attach_mock(alias, "alias")
                order.attach_mock(live, "read")
                order.attach_mock(scope, "scope")
                order.attach_mock(query, "query")
                report = cm.structure.navigation_profile(
                    ["run.py::run"], result_mode="diagnostics"
                )
            events = [
                (
                    action,
                    str(args[{"alias": 1, "query": 0, "scope": 2, "read": 0}[action]]),
                )
                for action, args, _ in order.mock_calls
            ]
            return report, events

    scalar, expected = measure(False)
    batched, actual = measure(True)
    assert scalar["profile"] == batched["profile"]
    assert actual == expected
    assert any(kind == "read" for kind, _ in actual)
    assert [name for kind, name in actual if kind == "alias"] == [
        "invoke",
        "plain",
        "invoke",
    ]
    assert [name for kind, name in actual if kind == "query"] == [
        "true_target",
        "plain",
        "other",
        "true_target",
    ]
    read = assert_object(assert_object(batched["diagnostics"])["accepted_read"])
    groups = assert_object(read["call_candidates"])
    assert groups["outgoing_redirected"] == {"single": 1, "reuse": 1, "prefetched": 0}
    assert groups["outgoing_bare"] == {"single": 0, "reuse": 0, "prefetched": 1}
    assert groups["outgoing_qualified"] == {"single": 0, "reuse": 0, "prefetched": 1}


def test_bare_batches_preserve_ambiguity_after_new_declarations(tmp_path: Path) -> None:
    _write(tmp_path, "run.py", "def run():\n    helper()\n    other()\n")
    _write(tmp_path, "lib.py", "def helper(): pass\ndef other(): pass\n")
    with _codemap(tmp_path) as cm:

        def profile() -> dict[str, object]:
            return cm.structure.navigation_profile(
                ["run.py::run"], result_mode="diagnostics"
            )

        initial = profile()
        assert _reads(initial)["store_visible_symbol_prefetched"] == 2
        _write(tmp_path, "duplicates.py", "def helper(): pass\n" * 65)
        changed = profile()
        (target,) = assert_records(assert_object(changed["profile"])["targets"])
        assert assert_object(target["coverage"])["candidate_search_bounded"] is True
        assert changed["profile"] != initial["profile"]
    with (
        _codemap(tmp_path) as fresh,
        patch.object(fresh.store, "preload_visible_names"),
    ):
        assert fresh.structure.navigation_profile(["run.py::run"]) == changed["profile"]
