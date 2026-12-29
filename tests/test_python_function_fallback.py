"""Only exhausted statements can satisfy a missing function-scope write list."""

from __future__ import annotations

import ast
import gc
import weakref
from collections.abc import Iterator
from contextvars import copy_context
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

import pytest

from hashmarks.codemap import python_binding_scope as lexical
from hashmarks.codemap import python_exports as exports
from hashmarks.codemap import python_function_fallback as fallback
from hashmarks.codemap.source_binding_contract import BindingObservationBound
from hashmarks.python_ast_cache import (
    PythonAstSnapshot,
    clear_ast_cache,
    read_python_ast,
)


def _index(s: PythonAstSnapshot) -> exports.PythonExportBindings:
    return exports.python_export_bindings("/fixture.py", s.identity, s.tree)


def _scopes(s: PythonAstSnapshot) -> lexical.PythonScopes:
    return lexical.PythonScopes(s.tree, collector=exports.BodyWrites.for_snapshot(s))


def test_function_reuse_preserves_duplicate_writes_order_and_scope(
    tmp_path: Path,
) -> None:
    path = tmp_path / "caller.py"
    path.write_text(
        "async def run(items):\n"
        "    from pkg import item\n"
        "    item = [(item := k) for k in items]\n"
        "    if items:\n"
        "        typed: int\n"
        "        class Holder:\n"
        "            global escaped\n"
        "            escaped = 1\n"
        "    item = next_item\n"
        "    return [k for k in items]\n"
    )
    s = read_python_ast(path)
    fn = s.tree.body[0]
    assert isinstance(fn, ast.AsyncFunctionDef)
    full = lexical.PythonScopes(s.tree)
    with exports.share_binding_writes(), lexical.observe_scope_costs() as costs:
        assert not _index(s).function_body_binds(fn, "missing", s)
        with patch.object(
            lexical, "_binding_writes", wraps=lexical._binding_writes
        ) as walk:
            actual = _scopes(s)
    assert not any(c.args[0] in fn.body for c in walk.call_args_list)
    assert costs.function_reuses_by_type == {"Assign": 1, "If": 1, "Return": 1}
    assert costs.function_duplicate_writes == costs.function_empty_reuses == 1
    assert costs.nodes == len(full.nodes) and actual.nodes == full.nodes
    scope = actual.function_scopes[fn]
    assert set(scope.bindings) == {"items", "item", "Holder", "escaped", "typed"}
    assert scope.bindings["items"].kind == "parameter"
    assert scope.bindings["item"].reason == "competing-bindings"
    first, duplicate, _, last, _ = fn.body
    assert [stmt for stmt, _ in scope.bindings["item"].writes] == [
        first,
        duplicate,
        duplicate,
        last,
    ]
    for new, old in zip(actual.scopes, full.scopes, strict=True):
        assert [(k, b.kind, b.node, b.reason) for k, b in new.bindings.items()] == [
            (k, b.kind, b.node, b.reason) for k, b in old.bindings.items()
        ]


def test_only_completed_statements_before_an_early_exit_can_be_reused(
    tmp_path: Path,
) -> None:
    path = tmp_path / "caller.py"
    path.write_text(
        "def run(xs):\n"
        "    before = [x for x in xs]\n"
        "    first = [(second := x) for x in xs]\n"
        "    after = [(tail := x) for x in xs]\n"
    )
    s = read_python_ast(path)
    fn = s.tree.body[0]
    assert isinstance(fn, ast.FunctionDef)
    with (
        exports.share_binding_writes(),
        exports.observe_export_costs() as observation,
        lexical.observe_scope_costs() as costs,
    ):
        index = _index(s)
        assert index.function_body_binds(fn, "first", s)
        assert fn not in index._function_writes
        with patch.object(
            lexical, "_binding_writes", wraps=lexical._binding_writes
        ) as walk:
            syntax = _scopes(s)
    assert [c.args[0] for c in walk.call_args_list if c.args[0] in fn.body] == fn.body[
        1:
    ]
    assert set(syntax.function_scopes[fn].bindings) == {
        "xs",
        "before",
        "first",
        "second",
        "after",
        "tail",
    }
    assert costs.function_reuses == 1 and costs.rescanned_entries == 2
    assert observation.writes.record()["function_fallback_entries"] == 1


def test_failed_statement_never_supplies_a_partial_write_list(tmp_path: Path) -> None:
    path = tmp_path / "caller.py"
    path.write_text("def run(xs):\n    a = [(b := x) for x in xs]\n")
    s = read_python_ast(path)
    fn = s.tree.body[0]
    assert isinstance(fn, ast.FunctionDef)

    def interrupted() -> Iterator[str]:
        yield "a"
        raise ValueError("incomplete")

    with exports.share_binding_writes(), lexical.observe_scope_costs() as costs:
        with (
            patch.object(exports, "_binding_writes", return_value=interrupted()),
            pytest.raises(ValueError),
        ):
            _index(s).function_body_binds(fn, "b", s)
        assert "b" in _scopes(s).function_scopes[fn].bindings
    assert costs.function_reuses == 0 and costs.rescanned_entries == 1


@pytest.mark.parametrize(
    ("bound", "limit"),
    [("_MAX_ENTRIES", 1), ("_MAX_WRITES", 2), ("_MAX_CHARACTERS", 2)],
)
def test_budget_overflow_rewalks_the_whole_unretained_statement(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, bound: str, limit: int
) -> None:
    monkeypatch.setattr(fallback, bound, limit)
    path = tmp_path / "caller.py"
    path.write_text(
        "def run(xs):\n    a = [x for x in xs]\n    b = [(c := x) for x in xs]\n"
    )
    s = read_python_ast(path)
    fn = s.tree.body[0]
    assert isinstance(fn, ast.FunctionDef)
    with (
        exports.share_binding_writes(),
        exports.observe_export_costs() as observation,
        lexical.observe_scope_costs() as costs,
    ):
        assert not _index(s).function_body_binds(fn, "missing", s)
        assert set(_scopes(s).function_scopes[fn].bindings) == {"xs", "a", "b", "c"}
    work = observation.writes.record()
    assert work["function_fallback_entries"] == work["function_fallback_overflow"] == 1
    assert costs.function_reuses == costs.rescanned_entries == 1


def test_function_rows_require_current_input_and_live_caller(tmp_path: Path) -> None:
    path = tmp_path / "caller.py"
    source = "def run(xs):\n    left = [(left := x) for x in xs]\n"
    path.write_text(source)
    s = read_python_ast(path)
    fn = s.tree.body[0]
    assert isinstance(fn, ast.FunctionDef)
    with lexical.observe_scope_costs() as costs:
        with exports.share_binding_writes():
            assert not _index(s).function_body_binds(fn, "missing", s)
            _scopes(replace(s))
            with exports.share_binding_writes():
                _scopes(s)
            path.write_text(source.replace("left", "next"))
            current = read_python_ast(path)
            new = current.tree.body[0]
            assert isinstance(new, ast.FunctionDef)
            assert set(_scopes(current).function_scopes[new].bindings) == {"xs", "next"}
            _scopes(s)
            context = copy_context()
        context.run(_scopes, s)
    assert costs.function_reuses == 1 and costs.rescanned_entries == 4


def test_node_limit_precedes_handoff_and_rows_do_not_retain_syntax(
    tmp_path: Path,
) -> None:
    path = tmp_path / "caller.py"
    path.write_text("def run(xs):\n    return [x for x in xs]\n")
    s = read_python_ast(path)
    fn = s.tree.body[0]
    assert isinstance(fn, ast.FunctionDef)
    limit = len(lexical.PythonScopes(s.tree).nodes) - 1
    with exports.share_binding_writes(), lexical.observe_scope_costs() as costs:
        index = _index(s)
        assert not index.function_body_binds(fn, "missing", s)
        with (
            patch.object(lexical, "MAX_BINDING_NODES", limit),
            pytest.raises(BindingObservationBound),
        ):
            _scopes(s)
        assert costs.nodes == limit and costs.function_reuses == 0
        handles = [weakref.ref(n) for n in (s, s.tree, fn, index, *fn.body)]
        del s, fn, index
        clear_ast_cache()
        gc.collect()
        assert all(handle() is None for handle in handles)


def test_replaced_index_and_moved_statements_require_new_walks(tmp_path: Path) -> None:
    path = tmp_path / "caller.py"
    path.write_text(
        "def run(xs):\n    left = [(left := x) for x in xs]\n    right = [(right := x) for x in xs]\n"
    )
    s = read_python_ast(path)
    fn = s.tree.body[0]
    assert isinstance(fn, ast.FunctionDef)
    with exports.share_binding_writes(), lexical.observe_scope_costs() as costs:
        index = _index(s)
        assert not index.function_body_binds(fn, "missing", s)
        fn.body.reverse()
        assert list(_scopes(s).function_scopes[fn].bindings) == ["right", "left", "xs"]
        fn.body.reverse()
        exports.python_export_bindings("/other.py", s.identity, s.tree)
        assert list(_scopes(s).function_scopes[fn].bindings) == ["left", "right", "xs"]
    assert costs.function_reuses == 0 and costs.rescanned_entries == 4


def test_repeated_functions_have_distinct_entries_in_one_snapshot(
    tmp_path: Path,
) -> None:
    path = tmp_path / "caller.py"
    path.write_text(
        "def run(xs): left = [x for x in xs]\ndef run(xs): right = [x for x in xs]\n"
    )
    s = read_python_ast(path)
    first, second = s.tree.body
    assert isinstance(first, ast.FunctionDef) and isinstance(second, ast.FunctionDef)
    with exports.share_binding_writes(), lexical.observe_scope_costs() as costs:
        index = _index(s)
        assert not index.function_body_binds(first, "right", s)
        assert not index.function_body_binds(second, "left", s)
        syntax = _scopes(s)
    assert costs.function_reuses == 2 and costs.rescanned_entries == 0
    assert set(syntax.function_scopes[first].bindings) == {"left", "xs"}
    assert set(syntax.function_scopes[second].bindings) == {"right", "xs"}
