"""Partial function probes prove writes but never rule out a later occurrence."""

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

from hashmarks.codemap import python_exports as exports
from hashmarks.python_ast_cache import clear_ast_cache, read_python_ast


def test_resume_at_interrupted_statement_then_complete_the_tail(tmp_path: Path) -> None:
    path = tmp_path / "caller.py"
    path.write_text(
        "async def run():\n"
        "    earlier = 1\n"
        "    one = (two := 2)\n"
        "    later: int\n"
        "    return earlier\n"
    )
    s = read_python_ast(path)
    fn = s.tree.body[0]
    assert isinstance(fn, ast.AsyncFunctionDef)
    index = exports.python_export_bindings(str(path), s.identity, s.tree)

    def binds(name: str) -> bool:
        return index.function_body_binds(fn, name, s)

    with exports.share_binding_writes(), exports.observe_export_costs() as costs:
        assert binds("one")
        with patch.object(exports, "_binding_writes", side_effect=AssertionError):
            assert binds("earlier") and binds("one")
        assert fn not in index._function_writes
        with patch.object(
            exports, "_binding_writes", wraps=exports._binding_writes
        ) as walk:

            def visited() -> list[ast.stmt]:
                return [
                    c.args[0]
                    for c in walk.call_args_list
                    if isinstance(c.args[0], ast.stmt)
                ]

            assert binds("two")
            assert visited() == [fn.body[1]]
            assert fn not in index._function_writes
            walk.reset_mock()
            assert binds("later")
            assert visited() == fn.body[1:3]
            assert fn not in index._function_writes
            walk.reset_mock()
            assert not binds("missing")
            assert visited() == fn.body[2:]
        assert index._function_writes[fn] == {"earlier", "one", "two", "later"}
        with patch.object(exports, "_binding_writes", side_effect=AssertionError):
            assert binds("two") and not binds("other")
    work = costs.writes.record()
    assert work["function_early_exits"] == 3
    assert work["function_prefix_hits"] == 2
    assert work["function_prefix_resumes"] == 3
    assert work["function_prefix_resumed_entries"] == 4
    assert "function_to_function" not in costs.writes.repeats


def test_early_result_neither_drains_nor_retains_an_iterator(tmp_path: Path) -> None:
    path = tmp_path / "caller.py"
    path.write_text("def run():\n    a = (b := 1)\n    tail = 2\n")
    s = read_python_ast(path)
    fn = s.tree.body[0]
    assert isinstance(fn, ast.FunctionDef)
    index = exports.python_export_bindings(str(path), s.identity, s.tree)

    def first() -> Iterator[str]:
        yield "a"
        raise AssertionError("exhausted a partial operation")

    with exports.share_binding_writes():
        it = first()
        handle = weakref.ref(it)
        with patch.object(exports, "_binding_writes", return_value=it):
            assert index.function_body_binds(fn, "a", s)
        del it
        gc.collect()
        assert handle() is None
        with (
            patch.object(exports, "_binding_writes", side_effect=ValueError),
            pytest.raises(ValueError),
        ):
            index.function_body_binds(fn, "b", s)
        assert not index._function_writes
        assert index.function_body_binds(fn, "b", s)
        assert index.function_body_binds(fn, "tail", s)


@pytest.mark.parametrize(
    ("bound", "limit"),
    [
        ("_MAX_PREFIX_STATEMENTS", 1),
        ("_MAX_SHARED_FUNCTIONS", 0),
        ("_MAX_SHARED_NAMES", 1),
        ("_MAX_SHARED_CHARACTERS", 5),
    ],
)
def test_prefix_overflow_preserves_early_exit_and_full_walk(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, bound: str, limit: int
) -> None:
    monkeypatch.setattr(exports, bound, limit)
    path = tmp_path / "caller.py"
    path.write_text("def run():\n    left = 1\n    right = 2\n    end = 3\n")
    s = read_python_ast(path)
    fn = s.tree.body[0]
    assert isinstance(fn, ast.FunctionDef)
    index = exports.python_export_bindings(str(path), s.identity, s.tree)
    with exports.share_binding_writes(), exports.observe_export_costs() as costs:
        for name in ("right", "right", "end"):
            assert index.function_body_binds(fn, name, s)
            assert fn not in index._function_writes
        assert not index.function_body_binds(fn, "missing", s)
    work = costs.writes.record()
    assert work["function_prefix_overflow"] == work["function_early_exits"] == 3
    assert work["function_prefix_hits"] == work["function_prefix_resumes"] == 0


def test_same_size_edit_and_repeated_definitions_cannot_share_prefixes(
    tmp_path: Path,
) -> None:
    path = tmp_path / "caller.py"
    source = "def run(): left = 1\ndef run(): west = 2\n"
    path.write_text(source)

    def binds(qualname: str, name: str) -> bool:
        return exports.python_function_scope_binds(
            read_python_ast(path), qualname, name, absolute_path=str(path)
        )

    with exports.share_binding_writes(), exports.observe_export_costs() as costs:
        assert binds("run@L1", "left") and binds("run@L1", "left")
        assert binds("run@L2", "west")
        assert not binds("run@L2", "left")
        path.write_text(source.replace("left", "next"))
        assert not binds("run@L1", "left")
        assert binds("run@L1", "next")
    assert costs.writes.record()["function_prefix_hits"] == 1


def test_prefix_requires_same_snapshot_index_order_and_live_observation(
    tmp_path: Path,
) -> None:
    path = tmp_path / "caller.py"
    path.write_text("def run():\n    pass\n    left = 1\n")
    s = read_python_ast(path)
    fn = s.tree.body[0]
    assert isinstance(fn, ast.FunctionDef)
    index = exports.python_export_bindings(str(path), s.identity, s.tree)
    with exports.observe_export_costs() as costs:
        with exports.share_binding_writes():
            assert index.function_body_binds(fn, "left", s)
            with exports.share_binding_writes():
                assert index.function_body_binds(fn, "left", s)
            assert index.function_body_binds(fn, "left", replace(s))
            assert index.function_body_binds(fn, "left", s)
            other = exports.python_export_bindings("/other.py", s.identity, s.tree)
            assert other.function_body_binds(fn, "left", s)
            fn.body.reverse()
            assert other.function_body_binds(fn, "left", s)
            context = copy_context()
        assert context.run(other.function_body_binds, fn, "left", s)
    assert costs.writes.record()["function_prefix_hits"] == 0
    assert costs.writes.record()["function_early_exits"] == 7


def test_prefix_does_not_pin_a_snapshot_or_tree(tmp_path: Path) -> None:
    path = tmp_path / "caller.py"
    path.write_text("def run():\n    pass\n    local = 1\n")
    with exports.share_binding_writes():
        s = read_python_ast(path)
        fn = s.tree.body[0]
        assert isinstance(fn, ast.FunctionDef)
        index = exports.python_export_bindings(str(path), s.identity, s.tree)
        assert index.function_body_binds(fn, "local", s)
        handles = [weakref.ref(x) for x in (s, s.tree, fn, index, *fn.body)]
        del s, fn, index
        clear_ast_cache()
        gc.collect()
        assert all(handle() is None for handle in handles)


def test_only_the_latest_early_exit_is_borrowed(tmp_path: Path) -> None:
    path = tmp_path / "caller.py"
    path.write_text("def one(): first = 1\ndef two(): second = 2\n")
    snapshot = read_python_ast(path)
    index = exports.python_export_bindings(str(path), snapshot.identity, snapshot.tree)
    one, two = snapshot.tree.body
    assert isinstance(one, ast.FunctionDef) and isinstance(two, ast.FunctionDef)
    with exports.share_binding_writes(), exports.observe_export_costs() as costs:
        assert index.function_body_binds(one, "first", snapshot)
        assert index.function_body_binds(two, "second", snapshot)
        assert index.function_body_binds(one, "first", snapshot)
        assert index.function_body_binds(one, "first", snapshot)
    counts = costs.writes.record()
    assert counts["function_prefixes"] == counts["function_early_exits"] == 3
    assert counts["function_prefix_hits"] == 1


def test_import_aliases_stay_lazy_and_keep_duplicate_writes(tmp_path: Path) -> None:
    path = tmp_path / "caller.py"
    path.write_text(
        "def run():\n    marker = 0\n    from pkg import a as x, b as y, c as x\n"
    )
    snapshot = read_python_ast(path)
    fn = snapshot.tree.body[0]
    assert isinstance(fn, ast.FunctionDef)
    index = exports.python_export_bindings(str(path), snapshot.identity, snapshot.tree)
    with exports.share_binding_writes():
        assert index.function_body_binds(fn, "x", snapshot)
        assert index.function_body_binds(fn, "y", snapshot)
        assert not index.function_body_binds(fn, "absent", snapshot)
    assert list(exports._binding_writes(fn.body[-1])) == ["x", "y", "x"]
    assert list(exports._binding_writes(fn.body[-1], frozenset({"x"}))) == ["x", "x"]
