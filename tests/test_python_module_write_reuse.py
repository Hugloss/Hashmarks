"""Module write handoff preserves ordered, scope-qualified export evidence."""

from __future__ import annotations

import ast
from contextvars import copy_context
from pathlib import Path
from unittest.mock import patch

import pytest

from hashmarks.codemap import python_binding_scope as lexical
from hashmarks.codemap import python_call_bindings as calls
from hashmarks.codemap import python_exports as exports
from hashmarks.python_ast_cache import PythonAstSnapshot, read_python_ast


def _index(snapshot: PythonAstSnapshot) -> exports.PythonExportBindings:
    return exports.python_export_bindings(
        "/fixture.py", snapshot.identity, snapshot.tree
    )


@pytest.mark.parametrize(
    "source",
    [
        "from left import item\nfrom right import item\nitem: int\n",
        "from left import item\nfrom right import *\n",
        "from left import item\nif flag:\n    from right import *\n",
        "item: int\nvalue = (value := 1)\ndef item(x=(header := 1)): pass\n",
        "def item(): pass\nitem = None\ndef item(): pass\n",
        "if ready:\n    value = 2\n    found = [(item := x) for x in items]\n    del header\n",
        "class Holder:\n    global item\n    item = 1\n    value: int\n",
        "class Holder:\n    class Inner:\n        global item\n        item = 2\n",
        "pass\n'no writes'\n",
    ],
)
def test_shared_rows_match_complete_module_walk(tmp_path: Path, source: str) -> None:
    path = tmp_path / "fixture.py"
    path.write_text(source)
    snapshot = read_python_ast(path)
    body = snapshot.tree.body
    expected = [
        frozenset(exports._binding_writes(stmt, annotation_targets_bind=False))
        for stmt in body
    ]
    with exports.share_binding_writes(), exports.observe_export_costs() as costs:
        calls._observe_calls(snapshot)
        index = _index(snapshot)
        with patch.object(
            exports.PythonExportBindings,
            "_statement_writes",
            side_effect=AssertionError,
        ):
            assert list(index.writes) == body
            assert list(index.writes.values()) == expected
            for name in ("item", "value", "header", "missing"):
                for line in (None, 1, 2, 3, 4, 10):
                    assert index.binding(
                        name, before_line=line
                    ) == exports._export_binding(body, name, before_line=line)
    report = costs.writes.record()
    assert (
        report["module_summary_entries"] == report["module_summary_hits"] == len(body)
    )
    assert report["export"] == 0


def test_class_index_keeps_its_own_rule_for_nested_globals(tmp_path: Path) -> None:
    path = tmp_path / "fixture.py"
    path.write_text(
        "class Outer:\n"
        "    from local import item\n"
        "    class Inner:\n"
        "        global item\n"
        "        item = 1\n"
    )
    snapshot = read_python_ast(path)
    outer = snapshot.tree.body[0]
    assert isinstance(outer, ast.ClassDef)
    with exports.share_binding_writes(), exports.observe_export_costs() as costs:
        index = _index(snapshot)
        calls._observe_calls(snapshot)
        assert index.binding("item").kind == "ambiguous"
        assert index.class_scope(outer).binding("item").targets == ("local.item",)
        assert costs.writes.record()["module_summary_hits"] == 1
        assert costs.writes.record()["export"] == 2


@pytest.mark.parametrize(
    ("bound", "limit"),
    [
        ("_MAX_MODULE_STATEMENTS", 2),
        ("_MAX_MODULE_WRITES", 2),
        ("_MAX_MODULE_CHARACTERS", 4),
    ],
)
def test_module_budget_rejects_whole_rows_across_inputs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, bound: str, limit: int
) -> None:
    monkeypatch.setattr(exports, bound, limit)
    with exports.share_binding_writes(), exports.observe_export_costs() as costs:
        for i, source in enumerate(
            ("a = 1\n", "from left import item\nfrom right import item\n")
        ):
            path = tmp_path / f"fixture{i}.py"
            path.write_text(source)
            snapshot = read_python_ast(path)
            calls._observe_calls(snapshot)
            index = _index(snapshot)
            assert index.binding("item") == exports._export_binding(
                snapshot.tree.body, "item"
            )
            if i:
                assert index.binding("item").kind == "ambiguous"
        work = costs.writes.record()
        assert (
            work["module_summary_entries"]
            == work["module_summary_hits"]
            == work["module_summary_overflow"]
            == 1
        )
        assert work["export"] == 2


@pytest.mark.parametrize(
    "reason",
    [
        "identity",
        "different-tree",
        "order",
        "short",
        "source-only",
        "bounded",
        "interrupted",
    ],
)
def test_unqualified_reuse_keeps_full_walk(tmp_path: Path, reason: str) -> None:
    path = tmp_path / "fixture.py"
    path.write_text("from left import item\nfrom right import item\n")
    snapshot = read_python_ast(path)
    with exports.share_binding_writes(), exports.observe_export_costs() as costs:
        if reason == "bounded":
            with patch.object(lexical, "MAX_BINDING_NODES", 2):
                calls._observe_calls(snapshot)
        elif reason == "interrupted":
            with (
                patch.object(calls, "_project_calls", side_effect=ValueError),
                pytest.raises(ValueError),
            ):
                calls._observe_calls(snapshot)
        else:
            calls._observe_calls(snapshot)
        tree = snapshot.tree
        identity = snapshot.identity
        if reason == "identity":
            identity = (1, 2, 3, 4, 5)
        elif reason == "different-tree":
            tree = ast.parse("from west import item\nfrom north import item\n")
        elif reason == "order":
            tree.body.reverse()
        elif reason == "short":
            tree.body.pop()
        index = exports.python_export_bindings(
            "" if reason == "source-only" else "/fixture.py", identity, tree
        )
        assert index.binding("item") == exports._export_binding(tree.body, "item")
    work = costs.writes.record()
    assert work["module_summary_hits"] == 0
    assert work["export"] == len(tree.body)


def test_same_size_edit_rechecks_bindings_and_completed_index_is_not_staged(
    tmp_path: Path,
) -> None:
    path = tmp_path / "fixture.py"
    path.write_text("from left import item\n")
    with exports.share_binding_writes(), exports.observe_export_costs() as costs:
        first = read_python_ast(path)
        calls._observe_calls(first)
        path.write_text("from west import item\n")
        current = read_python_ast(path)
        assert _index(current).binding("item").targets == ("west.item",)
        calls._observe_calls(current)
        assert _index(first).binding("item").targets == ("left.item",)
    work = costs.writes.record()
    assert (
        work["module_summary_entries"]
        == work["module_summary_hits"]
        == work["export"]
        == 1
    )


def test_expired_observation_cannot_supply_a_module_index(tmp_path: Path) -> None:
    path = tmp_path / "fixture.py"
    path.write_text("from left import item\n")
    snapshot = read_python_ast(path)
    with exports.observe_export_costs() as costs:
        with exports.share_binding_writes():
            calls._observe_calls(snapshot)
            context = copy_context()
        assert context.run(_index(snapshot).binding, "item").targets == ("left.item",)
    work = costs.writes.record()
    assert work["module_summary_entries"] == work["export"] == 1
    assert work["module_summary_hits"] == 0


def test_incomplete_entries_cannot_turn_unseen_statements_into_empty_writes() -> None:
    first, second = ast.parse("item=1\nitem=2").body
    for entries in (
        [(first, ["item"])],
        [(second, None), (first, None)],
        [(first, None), (first, None)],
    ):
        assert not exports._module_rows([first, second], {"item": [first]}, entries)
    assert not exports._module_rows(
        [first, first], {"item": [first, first]}, [(first, None), (first, None)]
    )
