"""Only a completed call projection can supply body writes for a live snapshot."""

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
from hashmarks.codemap import python_call_bindings as calls
from hashmarks.codemap import python_exports as exports
from hashmarks.python_ast_cache import (
    PythonAstSnapshot,
    clear_ast_cache,
    read_python_ast,
)


def _index(snapshot: PythonAstSnapshot) -> exports.PythonExportBindings:
    return exports.python_export_bindings(
        "/fixture.py", snapshot.identity, snapshot.tree
    )


def test_complete_body_writes_match_lexical_walk_without_parameters(
    tmp_path: Path,
) -> None:
    path = tmp_path / "fixture.py"
    path.write_text(
        "async def run(self, value, /, optional=None, *args, **kwargs):\n"
        "    typed: int\n"
        "    if value: value = (value := 1)\n"
        "    from lib import work as alias\n"
        "    del removed\n"
        "    def nested(arg=(header := 1)):\n"
        "        hidden = 1\n"
        "    class Inner:\n"
        "        global escaped\n"
        "        escaped = 1\n"
        "    try:\n"
        "        match optional:\n"
        "            case {'token': captured}: pass\n"
        "    except Exception as error: pass\n"
        "    return [(last := item) for item in args]\n"
        "def empty(self): return self\n"
    )
    snapshot = read_python_ast(path)
    index = _index(snapshot)
    first, empty = snapshot.tree.body
    assert isinstance(first, ast.AsyncFunctionDef) and isinstance(
        empty, ast.FunctionDef
    )
    names = {
        name for statement in first.body for name in exports._binding_writes(statement)
    }
    assert names == {
        "typed",
        "value",
        "alias",
        "removed",
        "nested",
        "header",
        "Inner",
        "escaped",
        "captured",
        "error",
        "last",
    }
    with exports.share_function_writes(), exports.observe_export_costs() as costs:
        calls._observe_calls(snapshot)
        with patch.object(exports, "_binding_writes", side_effect=AssertionError):
            for name in names | {
                "self",
                "optional",
                "args",
                "kwargs",
                "hidden",
                "arg",
                "item",
                "missing",
            }:
                assert index.function_body_binds(first, name, snapshot) == (
                    name in names
                )
            assert not index.function_body_binds(empty, "self", snapshot)
            assert exports.python_function_scope_binds(
                snapshot, "empty", "self", absolute_path="/fixture.py"
            )
    report = costs.writes.record()
    assert report["function"] == 0 and report["function_summary_hits"] == len(names) + 9
    assert report["fallback"] and "captured" not in repr(report)


@pytest.mark.parametrize(
    ("bound", "limit"),
    [
        ("_MAX_SHARED_FUNCTIONS", 1),
        ("_MAX_SHARED_NAMES", 2),
        ("_MAX_SHARED_CHARACTERS", 2),
    ],
)
def test_over_budget_body_is_never_partially_retained(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, bound: str, limit: int
) -> None:
    path = tmp_path / "fixture.py"
    path.write_text("def one(): a = 1\ndef two():\n    b = 2\n    c = 3\n")
    snapshot = read_python_ast(path)
    first, second = snapshot.tree.body
    assert isinstance(first, ast.FunctionDef) and isinstance(second, ast.FunctionDef)
    index = _index(snapshot)
    monkeypatch.setattr(exports, bound, limit)
    with exports.share_function_writes(), exports.observe_export_costs() as costs:
        calls._observe_calls(snapshot)
        assert index.function_body_binds(first, "a", snapshot)
        assert index.function_body_binds(second, "b", snapshot)
        assert second not in index._function_writes
        assert index.function_body_binds(second, "c", snapshot)
    report = costs.writes.record()
    assert (
        report["function_summaries"]
        == report["function_summary_hits"]
        == report["function_summary_overflow"]
        == 1
    )
    assert report["function_early_exits"] == 2


def test_partial_hits_do_not_visit_the_tail_or_supply_a_complete_answer(
    tmp_path: Path,
) -> None:
    path = tmp_path / "fixture.py"
    path.write_text("def run():\n    a = (b := 1)\n    c = 2\n")
    snapshot = read_python_ast(path)
    function = snapshot.tree.body[0]
    assert isinstance(function, ast.FunctionDef)
    index = _index(snapshot)
    with exports.share_function_writes(), exports.observe_export_costs() as costs:

        def prefix() -> Iterator[str]:
            yield "a"
            raise AssertionError("consumed past the first hit")

        with patch.object(exports, "_binding_writes", return_value=prefix()) as walk:
            assert index.function_body_binds(function, "a", snapshot)
            walk.assert_called_once_with(function.body[0])
        assert not index._function_writes
        assert costs.writes.record()["function"] == 0
        calls._observe_calls(snapshot)
        assert index.function_body_binds(function, "b", snapshot)
        assert index.function_body_binds(function, "c", snapshot)
        assert not index.function_body_binds(function, "absent", snapshot)
    report = costs.writes.record()
    assert report["function_early_exits"] == 1 and report["function_summary_hits"] == 3


def test_failed_builds_and_unkeyed_inputs_cannot_publish(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "fixture.py"
    path.write_text("def run(): local = 1\n")
    snapshot = read_python_ast(path)
    node = snapshot.tree.body[0]
    assert isinstance(node, ast.FunctionDef)
    index = _index(snapshot)
    with exports.share_function_writes(), exports.observe_export_costs() as costs:
        with monkeypatch.context() as cap:
            cap.setattr(lexical, "MAX_BINDING_NODES", 2)
            assert calls._observe_calls(snapshot).module_name_changed("anything")
        with (
            patch.object(calls, "_project_calls", side_effect=ValueError),
            pytest.raises(ValueError),
        ):
            calls._observe_calls(snapshot)
        calls._observe_calls(replace(snapshot, syntax_key=None))
        assert index.function_body_binds(node, "local", snapshot)
    report = costs.writes.record()
    assert report["function_summaries"] == report["function_summary_hits"] == 0
    assert report["function_early_exits"] == 1


def test_borrowing_requires_the_original_snapshot_and_live_observation(
    tmp_path: Path,
) -> None:
    path = tmp_path / "fixture.py"
    path.write_text("def run(): left = 1\ndef run(): west = 1\n")
    snapshot = read_python_ast(path)
    index = _index(snapshot)
    first, second = snapshot.tree.body
    assert isinstance(first, ast.FunctionDef) and isinstance(second, ast.FunctionDef)
    with exports.observe_export_costs() as costs:
        with exports.share_function_writes():
            calls._observe_calls(snapshot)
            assert not index.function_body_binds(first, "west", snapshot)
            assert index.function_body_binds(second, "west", snapshot)
            assert index.function_body_binds(first, "left", replace(snapshot))
            with exports.share_function_writes():
                assert index.function_body_binds(first, "left", snapshot)
            context = copy_context()
            assert index.function_body_binds(first, "left", snapshot)
        assert context.run(index.function_body_binds, first, "left", snapshot)
    report = costs.writes.record()
    assert report["function_summary_hits"] == report["function_early_exits"] == 3


def test_shared_writes_do_not_pin_evicted_syntax(tmp_path: Path) -> None:
    path = tmp_path / "fixture.py"
    path.write_text("def run(): temporary = 1\n")
    with exports.share_function_writes():
        snapshot = read_python_ast(path)
        calls._observe_calls(snapshot)
        refs = [
            weakref.ref(x) for x in (snapshot, snapshot.tree, snapshot.tree.body[0])
        ]
        del snapshot
        clear_ast_cache()
        gc.collect()
        assert all(handle() is None for handle in refs)
