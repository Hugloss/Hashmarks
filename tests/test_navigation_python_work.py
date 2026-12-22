"""Call projections and overlap scans share syntax without sharing authority."""

from __future__ import annotations

import ast
from collections.abc import Iterator
from pathlib import Path
from unittest.mock import patch

import pytest
from contract_assertions import assert_object, assert_records
from test_structural_locality import _codemap, _write

from hashmarks import python_ast_cache as syntax
from hashmarks.codemap import python_binding_scope
from hashmarks.codemap import python_call_bindings as calls
from hashmarks.codemap.import_resolution import _PythonCallInputs
from hashmarks.codemap.python_bindings import PythonBindings
from hashmarks.navigation_table import navigation_table


def _costs(packet: dict[str, object], field: str) -> dict[str, object]:
    read = assert_object(assert_object(packet["diagnostics"])["accepted_read"])
    return assert_object(read[field])


def test_streaming_reads_cached_syntax_without_displacing_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(syntax, "_MAX_SOURCE_TREES", 1)
    original = b"value = 1\r\n"
    with syntax.python_ast_session(), syntax.observe_parse_costs() as costs:
        retained = syntax.parse_python_ast(original)
        streamed = syntax.parse_python_ast(b"value = 1\n", retain_on_miss=False)
        assert streamed is not retained
        assert (
            syntax.parse_python_ast(b"value = 1\n", retain_on_miss=False)
            is not streamed
        )
        assert syntax.parse_python_ast(original, retain_on_miss=False) is retained
        with syntax.observe_parse_costs() as inner:
            with pytest.raises(SyntaxError):
                syntax.parse_python_ast("def (", retain_on_miss=False)
            assert inner.misses == 1 and inner.streamed == 0
        monkeypatch.setattr(syntax, "python_ast_signature", lambda: "new")
        assert syntax.parse_python_ast(original, retain_on_miss=False) is not retained
    assert (costs.hits, costs.misses, costs.streamed) == (1, 4, 3)


def test_parse_observers_are_exported_by_the_syntax_owner() -> None:
    # Diagnostics stay in the owning module; all three parse observers
    # must be discoverable there, not only via direct attribute access.
    for name in ("observe_parse_costs", "observe_parse_phase", "parse_phase_costs"):
        assert name in syntax.__all__
        assert callable(getattr(syntax, name))


def test_parse_phase_merges_into_outer_total_and_is_noop_without_observer() -> None:
    with syntax.python_ast_session(), syntax.observe_parse_costs() as outer:
        with syntax.observe_parse_phase("target_measurement"):
            syntax.parse_python_ast(b"value = 1\n")
            syntax.parse_python_ast(b"value = 1\n")
        with syntax.observe_parse_phase("overlap_analysis"):
            syntax.parse_python_ast(b"value = 2\n", retain_on_miss=False)
        assert (outer.hits, outer.misses, outer.streamed) == (1, 2, 1)
        phases = syntax.parse_phase_costs()
        assert phases["target_measurement"]["hits"] == 1
        assert phases["target_measurement"]["misses"] == 1
        assert phases["overlap_analysis"]["misses"] == 1
        assert phases["overlap_analysis"]["streamed"] == 1
    with syntax.python_ast_session():
        with syntax.observe_parse_phase("target_measurement"):
            syntax.parse_python_ast(b"value = 3\n")
        assert syntax.parse_phase_costs() == {}
    # A new outermost collection starts with no phase subtotals, even
    # when the session (and its tree cache) outlives the first attempt.
    with syntax.python_ast_session():
        with syntax.observe_parse_costs() as first:
            with syntax.observe_parse_phase("target_measurement"):
                syntax.parse_python_ast(b"value = 4\n")
            assert first.misses == 1
            assert syntax.parse_phase_costs()["target_measurement"]["misses"] == 1
        with syntax.observe_parse_costs() as second:
            syntax.parse_python_ast(b"value = 4\n")
            assert (second.hits, second.misses) == (1, 0)
            assert syntax.parse_phase_costs() == {}


def test_one_pass_overlap_keeps_repeated_inputs_and_preserves_every_site(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(syntax, "_MAX_SOURCE_TREES", 1)
    # Five sites require a continuation and can retain the overlap projection.
    for name, value in (("a", 1), ("b", 2), ("c", 1), ("d", 1), ("e", 1)):
        _write(tmp_path, f"{name}.py", f"TIMEOUT = {value}\n")
    with _codemap(tmp_path) as cm:
        cm.index.sync()
        report = cm.structure.navigation_profile(
            overlap=True, result_mode="diagnostics"
        )
        warm = cm.structure.navigation_profile(overlap=True, result_mode="diagnostics")
        assert (
            report["profile"]
            == warm["profile"]
            == cm.structure.navigation_profile(overlap=True)
        )
    overlap = assert_object(assert_object(report["profile"])["overlap"])
    assert overlap["files_observed"] == 5
    (group,) = assert_records(assert_object(overlap["python_defaults"])["groups"])
    assert group["site_count"] == 5
    costs = _costs(report, "python_parsing")
    assert (costs["misses"], costs["hits"], costs["streamed"]) == (2, 3, 1)
    by_phase = assert_object(costs["by_phase"])
    overlap = assert_object(by_phase["overlap_analysis"])
    assert isinstance(overlap["misses"], int) and overlap["misses"] >= 1
    assert isinstance(overlap["streamed"], int) and overlap["streamed"] >= 1
    assert "Python parsing (included)" in navigation_table(report)
    assert "overlap analysis" in navigation_table(report)
    assert not any(_costs(warm, "python_parsing").values())


def test_projection_uses_only_qualified_scopes_and_call_candidates(
    tmp_path: Path,
) -> None:
    path = tmp_path / "caller.py"
    path.write_text(
        "class Parent: pass\n"
        "class Worker(Parent):\n"
        "    def __init__(self): super().__init__()\n"
        "    @classmethod\n"
        "    def make(cls): return cls()\n"
        "    def run(self):\n"
        "        def nested(): return 42\n"
        "        return self.send(nested())\n" + "unused = 1\n" * 100
    )
    snapshot = syntax.read_python_ast(path)
    bindings = PythonBindings(snapshot.tree, snapshot.source.encode())

    class NoScan(list[ast.AST]):
        def __iter__(self) -> Iterator[ast.AST]:
            raise AssertionError("projection repeated the full syntax walk")

    with (
        patch.object(bindings.syntax, "nodes", NoScan(bindings.syntax.nodes)),
        calls.observe_call_costs() as costs,
    ):
        facts = calls._project_calls(snapshot, bindings)
    assert facts.method_descriptors == {5: "classmethod"}
    assert facts.nested_calls == {((6, 4), 8, "nested"): 7}
    assert facts.receiver_calls == {((6, 4), 8, "send")}
    assert facts.initializer_bases == {3: {(2, 13)}}
    assert facts.base_origins == {(2, 13): 1}
    assert (
        costs.candidate_visits
        == 2 * len(bindings.syntax.scopes)
        + len(bindings.syntax.mutation_candidates)
        + 1
    )


def test_binding_bound_never_projects_partial_candidates(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "worker.py"
    path.write_text("class Worker:\n    def run(self): return self.bound_test()\n")
    snapshot = syntax.read_python_ast(path)
    with calls.observe_call_costs() as costs, monkeypatch.context() as cap:
        cap.setattr(python_binding_scope, "MAX_BINDING_NODES", 2)
        facts = calls.python_local_call_bindings(snapshot)
        assert facts.imported_member_writes is None
        assert not facts.receiver_calls
    assert costs.builds == costs.requests == 1
    assert costs.candidate_visits == costs.projection_ns == 0
    assert calls.python_local_call_bindings(snapshot).receiver_calls


def test_call_fact_measurements_are_local_to_the_accepted_profile(
    tmp_path: Path,
) -> None:
    _write(tmp_path, "owner.py", "def unique_entry(value): return value\n")
    _write(
        tmp_path,
        "caller.py",
        "from owner import unique_entry\ndef invoke(): return unique_entry(42)\n",
    )
    with _codemap(tmp_path) as cm:
        cm.index.sync()
        targets = ["owner.py::unique_entry"]
        report = cm.structure.navigation_profile(targets, result_mode="diagnostics")
        warm = cm.structure.navigation_profile(targets, result_mode="diagnostics")
        assert (
            report["profile"]
            == warm["profile"]
            == cm.structure.navigation_profile(targets)
        )
    costs = _costs(report, "python_call_facts")
    for field in ("requests", "builds", "candidate_visits"):
        value = costs[field]
        assert isinstance(value, int) and value > 0
    total = costs["seconds"]
    elapsed = costs["projection_seconds"]
    assert (
        isinstance(total, float)
        and isinstance(elapsed, float)
        and 0 <= elapsed <= total
    )
    assert not any(_costs(warm, "python_call_facts").values())
    assert "Python call facts (included)" in navigation_table(report)


def test_call_input_snapshot_memo_survives_source_cache_clear_and_invalidates(
    tmp_path: Path,
) -> None:
    _write(tmp_path, "caller.py", "def entry(): return 1\n")
    inputs = _PythonCallInputs()
    first = inputs.read(tmp_path, "caller.py")
    syntax.clear_ast_cache()
    # The stable-source cache is gone, but the operation-local memo still
    # returns the same parsed snapshot after revalidating its syntax key.
    assert inputs.read(tmp_path, "caller.py") is first
    assert inputs.reusable
    _write(tmp_path, "caller.py", "def entry(): return 42\n")
    syntax.clear_ast_cache()
    changed = inputs.read(tmp_path, "caller.py")
    assert changed is not first
    assert "42" in changed.source
    assert not inputs.reusable


def test_nested_parse_observers_keep_phase_costs_private() -> None:
    with syntax.python_ast_session(), syntax.observe_parse_costs():
        with syntax.observe_parse_phase("target_measurement"):
            syntax.parse_python_ast(b"a = 1")
        with syntax.observe_parse_costs():
            assert syntax.parse_phase_costs() == {}
            with syntax.observe_parse_phase("overlap_analysis"):
                syntax.parse_python_ast(b"b = 2")
        assert list(syntax.parse_phase_costs()) == ["target_measurement"]


def test_replaced_caller_with_identical_bytes_keeps_current_identity(
    tmp_path: Path,
) -> None:
    inputs = _PythonCallInputs()
    for name in ("caller.py", "replacement.py"):
        _write(tmp_path, name, "def entry(): return 1\n")
    first = inputs.read(tmp_path, "caller.py")
    path = tmp_path / "caller.py"
    (tmp_path / "replacement.py").replace(path)
    second = inputs.read(tmp_path, "caller.py")
    assert second.identity != first.identity
    assert second.identity == syntax.read_python_source(path, fresh=True).identity
