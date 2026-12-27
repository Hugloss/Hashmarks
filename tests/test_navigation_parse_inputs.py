"""Parse input accounting must not qualify source or extend syntax lifetime."""

from __future__ import annotations

import ast
import gc
import json
import weakref
from pathlib import Path
from unittest.mock import patch

import pytest
from contract_assertions import assert_integer, assert_object
from test_structural_locality import _codemap, _write

from hashmarks import python_ast_cache as syntax
from hashmarks import python_parse_inputs
from hashmarks.codemap.navigation_overlap import _Observations, _sample_sources
from hashmarks.codemap.python_call_bindings import python_local_call_bindings
from hashmarks.codemap.python_exports import (
    python_expression_call_scope,
    python_reexport_targets,
)
from hashmarks.navigation_table import navigation_table


def test_repeated_inputs_cross_phases_and_names_but_not_grammar_or_spelling(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    text = "π = 1\r\n"
    raw = text.encode()
    ticks = iter(range(0, 100, 5))
    monkeypatch.setattr(syntax, "perf_counter_ns", lambda: next(ticks))
    with syntax.python_ast_session(), syntax.observe_parse_costs() as costs:
        with syntax.observe_parse_phase("target_measurement"):
            syntax.parse_python_ast(text, filename="original.py", retain_on_miss=False)
        with syntax.observe_parse_phase("overlap_analysis"):
            first = syntax.parse_python_ast(raw, filename="other.py")
            assert syntax.parse_python_ast(text) is first
            syntax.parse_python_ast(text.replace("\r", ""))
            syntax.parse_python_ast(b"\xef\xbb\xbf" + raw)
            monkeypatch.setattr(syntax, "python_ast_signature", lambda: "different")
            syntax.parse_python_ast(raw)
    inputs = assert_object(costs.record()["inputs"])
    total = assert_object(inputs["total"])
    assert total["misses"] == 5 and total["first_misses"] == 4
    assert total["bytes"] == len(raw) * 5 + 2
    assert total["max_bytes"] == len(raw) + 3
    assert total["seconds"] == 25e-9
    assert total["repeated"] == {"misses": 1, "bytes": len(raw), "seconds": 5e-9}
    phases = assert_object(inputs["by_phase"])
    assert assert_object(phases["overlap_analysis"])["repeated"] == total["repeated"]
    assert inputs["exports"] == {}
    assert not costs.inputs._seen
    assert "original.py" not in json.dumps(inputs) and "different" not in json.dumps(
        inputs
    )


def test_failed_repeats_keep_current_errors_and_do_not_leak_between_observers() -> None:
    with syntax.python_ast_session(), syntax.observe_parse_costs() as outer:
        for path in ("a.py", "b.py"):
            with pytest.raises(SyntaxError) as error:
                syntax.parse_python_ast("def (", filename=path)
            assert error.value.filename == path
        with syntax.observe_parse_costs() as inner, pytest.raises(SyntaxError):
            syntax.parse_python_ast("def (", filename="c.py")
        assert not inner.inputs._seen
        assert outer.inputs._seen
    total = assert_object(assert_object(outer.record()["inputs"])["total"])
    assert total["failures"] == total["misses"] == 2
    assert assert_object(total["repeated"])["misses"] == 1
    nested = assert_object(assert_object(inner.record()["inputs"])["total"])
    assert nested["first_misses"] == nested["failures"] == 1


def test_full_tracking_budget_preserves_unknown_and_known_repeats(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(python_parse_inputs, "_MAX_INPUTS", 1)
    with syntax.python_ast_session(), syntax.observe_parse_costs() as costs:
        for text in ("", "x", "x", ""):
            syntax.parse_python_ast(text, retain_on_miss=False)
        assert len(costs.inputs._seen) == 1
    total = assert_object(assert_object(costs.record()["inputs"])["total"])
    assert total["first_misses"] == 1
    repeated = assert_object(total["repeated"])
    assert repeated["misses"] == 1 and repeated["bytes"] == 0
    unknown = assert_object(total["unclassified"])
    assert unknown["misses"] == unknown["bytes"] == 2
    assert total["misses"] == 4


def test_parse_size_bands_use_exact_bytes_at_boundaries() -> None:
    with syntax.python_ast_session(), syntax.observe_parse_costs() as costs:
        for size in (0, 1, 4096, 4097, 16384, 16385, 65536, 65537):
            syntax.parse_python_ast(b" " * size, retain_on_miss=False)
    total = assert_object(assert_object(costs.record()["inputs"])["total"])
    sizes = assert_object(total["by_size"])
    assert {k: assert_object(v)["misses"] for k, v in sizes.items()} == {
        "empty": 1,
        "1_to_4096": 2,
        "4097_to_16384": 2,
        "16385_to_65536": 2,
        "over_65536": 1,
    }
    assert (
        sum(assert_integer(assert_object(v)["bytes"]) for v in sizes.values())
        == total["bytes"]
    )


def _read(report: dict[str, object]) -> dict[str, object]:
    return assert_object(assert_object(report["diagnostics"])["accepted_read"])


@pytest.mark.parametrize("text", ["", "MARKER = 42\n"])
def test_overlap_can_borrow_caller_syntax_from_outside_the_sample(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, text: str
) -> None:
    # Disable session retention to force the caller handoff in this small fixture.
    monkeypatch.setattr(syntax, "_MAX_SOURCE_TREES", 0)
    _write(
        tmp_path,
        "src/owner.py",
        "def publish(value):\n    value += 1\n    return value\n",
    )
    _write(tmp_path, "src/copy.py", text)
    _write(tmp_path, "other/__init__.py", text)
    _write(
        tmp_path,
        "other/client.py",
        "from other import publish\ndef run(): return publish(42)\n",
    )
    with _codemap(tmp_path) as cm:
        cm.index.sync()
        report = cm.structure.navigation_profile(
            path="src", limit=1, overlap=True, result_mode="diagnostics"
        )
        assert cm.store.retained_reconciliation_digests() == {}
    syntax.clear_ast_cache()
    with (
        _codemap(tmp_path) as cm,
        patch.object(cm.store, "retained_reconciliation_digests", return_value={}),
    ):
        reference = cm.structure.navigation_profile(
            path="src", limit=1, overlap=True, result_mode="diagnostics"
        )
    assert report["profile"] == reference["profile"]
    assert _read(report)["store_reads"] == _read(reference)["store_reads"]
    new, old = (
        assert_object(_read(item)["python_parsing"]) for item in (report, reference)
    )
    assert assert_integer(new["misses"]) == assert_integer(old["misses"]) - 1
    assert (
        assert_integer(new["snapshot_hits"]) == assert_integer(old["snapshot_hits"]) + 1
    )
    new_total, old_total = (
        assert_object(assert_object(x["inputs"])["total"]) for x in (new, old)
    )
    assert assert_integer(old_total["bytes"]) - assert_integer(
        new_total["bytes"]
    ) == len(text.encode())
    assert new_total["first_misses"] == old_total["first_misses"]
    assert "Export parse inputs" in navigation_table(report)
    assert "Body analysis observed" in navigation_table(report)
    use = _tree_use(new)
    assert (
        assert_integer(use["overlap"]) == assert_integer(_tree_use(old)["overlap"]) + 1
    )
    assert use["untracked"] == 0


def test_wrong_digest_hint_cannot_supply_a_different_program(tmp_path: Path) -> None:
    path = tmp_path / "source.py"
    path.write_text("x = 1")
    snapshot = syntax.read_python_source(path)
    original = snapshot.parsed.tree
    rows = {"copy.py": {"file_digest": "same", "language": "python"}}
    assigned = _sample_sources({"source.py": snapshot}, rows, {"source.py": "same"})
    with syntax.python_ast_session(), syntax.observe_parse_costs() as costs:
        tree = syntax.parse_python_ast(
            b"x = 2", filename="copy.py", snapshot=assigned["copy.py"]
        )
    assert tree is not original and costs.snapshot_hits == 0
    assert costs.misses == 1


def test_export_subset_counts_previous_miss_outside_export_work() -> None:
    raw = b"private_name = 42\n"
    export = syntax.PythonSourceCosts()
    with syntax.python_ast_session(), syntax.observe_parse_costs() as costs:
        syntax.parse_python_ast(raw, retain_on_miss=False)
        token = syntax.current_source_costs.set(export)
        try:
            with syntax.observe_parse_phase("target_measurement"):
                syntax.parse_python_ast(raw)
        finally:
            syntax.current_source_costs.reset(token)
    inputs = assert_object(costs.record()["inputs"])
    detail = assert_object(inputs["exports"])
    assert detail["first_misses"] == 0
    assert detail["misses"] == export.parse_misses == 1
    assert detail["seconds"] == export.parse_ns / 1e9
    assert assert_object(detail["repeated"])["bytes"] == len(raw)
    assert "private_name" not in json.dumps(inputs)


def test_diagnostics_do_not_hash_hits_or_unobserved_parses() -> None:
    with (
        syntax.python_ast_session(),
        patch.object(syntax, "python_syntax_key", side_effect=AssertionError),
    ):
        first = syntax.parse_python_ast("pass")
        with syntax.observe_parse_costs() as costs:
            assert syntax.parse_python_ast("pass") is first
    assert costs.record()["inputs"] == {}


def _tree_use(parsing: dict[str, object]) -> dict[str, object]:
    inputs = assert_object(parsing["inputs"])
    return assert_object(assert_object(inputs["exports"])["tree_use"])


def _export_parse(text: str) -> ast.Module:
    token = syntax.current_source_costs.set(syntax.PythonSourceCosts())
    try:
        return syntax.parse_python_ast(text, retain_on_miss=False)
    finally:
        syntax.current_source_costs.reset(token)


def test_consumers_share_one_export_parse_across_phase_and_size_boundaries() -> None:
    text = "def run(): return work()\n" + "#" * 16384
    with syntax.python_ast_session(), syntax.observe_parse_costs() as costs:
        with syntax.observe_parse_phase("target_measurement"):
            tree = _export_parse(text)
            snapshot = syntax.PythonAstSnapshot(text, tree, (1, 2, len(text), 3, 4))
            for _ in range(2):
                python_local_call_bindings(snapshot)
                assert (
                    python_expression_call_scope(snapshot, "run", "work", 1) == "outer"
                )
            facade = _export_parse("from sample import work")
            assert python_reexport_targets(facade, "work") == ["sample.work"]
        with syntax.observe_parse_phase("overlap_analysis"):
            for name in ("left.py", "right.py"):
                _Observations().python(name, tree, {})
    use = _tree_use(costs.record())
    assert use["tracked"] == 2 and use["body_use"] == 1
    assert use["no_body_use_observed"] == use["reexport_targets"] == 1
    sizes = assert_object(use["by_size"])
    large = assert_object(sizes["16385_to_65536"])
    assert large["call_bindings"] == large["expression_scope"] == large["overlap"] == 1
    assert large["body_use"] == 1 and large["no_body_use_observed"] == 0
    assert assert_object(sizes["1_to_4096"])["body_use"] == 0
    assert "sample" not in json.dumps(use)


def test_export_use_tracks_exact_trees_without_extending_lifetime() -> None:
    with syntax.python_ast_session(), syntax.observe_parse_costs() as costs:
        first = _export_parse("pass")
        other = syntax.parse_python_ast("pass", retain_on_miss=False)
        assert other is not first
        syntax.note_python_tree_use(other, "overlap")
        with syntax.observe_parse_costs():
            syntax.note_python_tree_use(first, "overlap")
        assert _tree_use(costs.record())["body_use"] == 0
        syntax.note_python_tree_use(first, "call_bindings")
        ref = weakref.ref(first)
        del first
        gc.collect()
        assert ref() is None
        assert _tree_use(costs.record())["call_bindings"] == 1
    assert not costs.inputs._trees


def test_export_use_separates_parse_failures_and_untracked_trees(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(python_parse_inputs, "_MAX_INPUTS", 1)
    with syntax.python_ast_session(), syntax.observe_parse_costs() as costs:
        with pytest.raises(SyntaxError):
            _export_parse("def (")
        # Dropping the first tree must not reopen the tracking budget.
        _export_parse("pass")
        later = _export_parse("pass")
        syntax.note_python_tree_use(later, "overlap")
    use = _tree_use(costs.record())
    assert use["failures"] == use["untracked"] == use["tracked"] == 1
    assert use["body_use"] == use["overlap"] == 0
    assert use["no_body_use_observed"] == 1
    assert not costs.inputs._trees


def test_detached_call_fact_hit_does_not_count_as_a_body_walk() -> None:
    text = "def detached_consumer_fixture(): pass\n"
    key = syntax.python_syntax_key(text.encode())
    identity = (1, 2, len(text), 3, 4)
    previous = syntax.PythonAstSnapshot(
        text, syntax.parse_python_ast(text), identity, key
    )
    facts = python_local_call_bindings(previous)
    with syntax.python_ast_session(), syntax.observe_parse_costs() as costs:
        current = syntax.PythonAstSnapshot(text, _export_parse(text), identity, key)
        assert current.tree is not previous.tree
        assert python_local_call_bindings(current) is facts
    use = _tree_use(costs.record())
    assert use["no_body_use_observed"] == 1
    assert use["call_bindings"] == use["body_use"] == 0
