"""Reusing export writes must preserve the order and multiplicity of lexical sites."""

from __future__ import annotations

import ast
import gc
import weakref
from contextvars import copy_context
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

import pytest

from hashmarks.codemap import python_binding_scope as lexical
from hashmarks.codemap import python_exports as exports
from hashmarks.codemap.source_binding_contract import BindingObservationBound
from hashmarks.python_ast_cache import (
    PythonAstSnapshot,
    clear_ast_cache,
    read_python_ast,
)


# A declaration without a write exercises the conservative class fallback
# while keeping the class name the only write in its enclosing entry.
def _snapshot(root: Path, text: str) -> PythonAstSnapshot:
    path = root / "fixture.py"
    path.write_text(text)
    return read_python_ast(path)


def _index(snapshot: PythonAstSnapshot) -> exports.PythonExportBindings:
    return exports.python_export_bindings(
        "/fixture.py", snapshot.identity, snapshot.tree
    )


def _scopes(snapshot: PythonAstSnapshot) -> lexical.PythonScopes:
    return lexical.PythonScopes(
        snapshot.tree, collector=exports.BodyWrites.for_snapshot(snapshot)
    )


def test_exports_supply_only_missing_direct_module_entries(tmp_path: Path) -> None:
    s = _snapshot(
        tmp_path,
        "class First: global reserved\n"
        "def build(values=[x for x in items]): pass\n"
        "marker: int\n"
        "value = 1\n"
        "class Second:\n    hint: int\n    class Inner: global reserved\n"
        "def run():\n    hint: int\n    class Local: global reserved\n",
    )
    expected = lexical.PythonScopes(s.tree)
    with exports.share_binding_writes(), lexical.observe_scope_costs() as costs:
        assert _index(s).binding("First").kind == "local"
        with patch.object(
            lexical, "_binding_writes", wraps=lexical._binding_writes
        ) as walked:
            actual = _scopes(s)
    assert not any(c.args[0] in s.tree.body for c in walked.call_args_list)
    assert actual.nodes == expected.nodes and costs.nodes == len(expected.nodes)
    assert [actual.owners[n].node for n in actual.nodes] == [
        expected.owners[n].node for n in expected.nodes
    ]
    assert costs.export_reuses_by_type == {
        "ClassDef": 2,
        "FunctionDef": 1,
    }
    assert costs.export_reuses == 3 and costs.rescanned_entries == 2
    assert costs.annotation_only["module"].supplied_entries == 1
    assert costs.annotation_only["class"].visitor_empty == 1
    assert costs.annotation_only["function"].visitor_writes == 1
    for new, old in zip(actual.scopes, expected.scopes, strict=True):
        assert [(k, b.node, b.kind, b.reason) for k, b in new.bindings.items()] == [
            (k, b.node, b.kind, b.reason) for k, b in old.bindings.items()
        ]


@pytest.mark.parametrize(
    "source",
    [
        "class item:\n    global item\n    item = 1\n",
        "def item(arg=[(item := x) for x in values]): pass\n",
        "item = [(item := x) for x in values]\n",
    ],
)
def test_single_export_name_can_hide_competing_writes(
    tmp_path: Path, source: str
) -> None:
    s = _snapshot(tmp_path, source)
    with exports.share_binding_writes(), lexical.observe_scope_costs() as costs:
        assert _index(s).writes[s.tree.body[0]] == {"item"}
        syntax = _scopes(s)
    assert syntax.root.bindings["item"].reason == "competing-bindings"
    assert costs.export_reuses == 0 and costs.rescanned_entries == 1


def test_repeated_writes_keep_statement_order_around_reused_entry(
    tmp_path: Path,
) -> None:
    s = _snapshot(
        tmp_path,
        "from pkg import item\n"
        "class item: global reserved\n"
        "item = [(item := x) for x in values]\n"
        "item = replacement\n",
    )
    with exports.share_binding_writes(), lexical.observe_scope_costs() as costs:
        assert _index(s).binding("item").kind == "local"
        syntax = _scopes(s)
    first, cls, duplicate, last = s.tree.body
    sites = syntax.root.bindings["item"].writes
    assert [node for node, _ in sites] == [first, cls, duplicate, duplicate, last]
    assert [b.kind if b else None for _, b in sites] == [
        "import",
        None,
        "alias",
        "alias",
        "alias",
    ]
    assert costs.export_reuses == costs.rescanned_entries == 1


def test_cold_and_abandoned_export_projections_never_supply_fallbacks(
    tmp_path: Path,
) -> None:
    s = _snapshot(
        tmp_path, "class First: global reserved\nclass Last: global reserved\n"
    )
    with exports.share_binding_writes(), lexical.observe_scope_costs() as costs:
        index = _index(s)
        _scopes(s)
        assert "writes" not in vars(index)
        with (
            patch.object(
                exports, "_binding_writes", side_effect=[iter(("First",)), ValueError]
            ),
            pytest.raises(ValueError),
        ):
            index.binding("First")
        _scopes(s)
    assert costs.export_reuses == 0 and costs.rescanned_entries == 4


def test_fallback_requires_the_same_tree_identity_and_observation(
    tmp_path: Path,
) -> None:
    s = _snapshot(tmp_path, "class Old: global reserved\n")
    with lexical.observe_scope_costs() as costs:
        with exports.share_binding_writes():
            assert _index(s).binding("Old").kind == "local"
            _scopes(replace(s, identity=(1, 2, 3, 4, 5)))
            with exports.share_binding_writes():
                _scopes(s)
            new = _snapshot(tmp_path, "class New: global reserved\n")
            assert "New" in _scopes(new).root.bindings
            _scopes(s)
            context = copy_context()
        _ = context.run(_scopes, s)
    assert costs.export_reuses == 1 and costs.rescanned_entries == 4


def test_budget_overflow_does_not_disable_an_earlier_match(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(exports, "_MAX_FALLBACK_FLAGS", 2)
    one = _snapshot(tmp_path, "class First: global reserved\n")
    two = _snapshot(
        tmp_path, "class Second: global reserved\nclass Third: global reserved\n"
    )
    with (
        exports.share_binding_writes(),
        exports.observe_export_costs() as observation,
        lexical.observe_scope_costs() as costs,
    ):
        assert _index(one).binding("First").kind == "local"
        assert _index(two).binding("Third").kind == "local"
        assert "Third" in _scopes(two).root.bindings
        assert "First" in _scopes(one).root.bindings
    assert costs.export_reuses == 1 and costs.rescanned_entries == 2
    work = observation.writes.record()
    assert work["fallback_flags"] == work["fallback_flag_overflow"] == 1


def test_bound_is_charged_before_reuse_and_flags_do_not_pin_syntax(
    tmp_path: Path,
) -> None:
    s = _snapshot(tmp_path, "class One: global reserved\nclass Two: global reserved\n")
    with exports.share_binding_writes(), lexical.observe_scope_costs() as costs:
        index = _index(s)
        assert index.binding("Two").kind == "local"
        limit = sum(1 for _ in ast.walk(s.tree)) - 1
        with (
            patch.object(lexical, "MAX_BINDING_NODES", limit),
            pytest.raises(BindingObservationBound),
        ):
            _scopes(s)
        assert (
            costs.nodes == limit and costs.export_reuses == costs.rescanned_entries == 0
        )
        handles = [weakref.ref(n) for n in (s, s.tree, index, *s.tree.body)]
        del s, index
        clear_ast_cache()
        gc.collect()
        assert all(handle() is None for handle in handles)


def test_changed_statement_position_cannot_borrow_a_single_write(
    tmp_path: Path,
) -> None:
    s = _snapshot(
        tmp_path,
        "class First: global reserved\nclass item:\n    global item\n    item = 1\n",
    )
    with exports.share_binding_writes(), lexical.observe_scope_costs() as costs:
        assert _index(s).binding("First").kind == "local"
        s.tree.body.reverse()
        syntax = _scopes(s)
    assert costs.export_reuses == 0 and costs.rescanned_entries == 2
    assert syntax.root.bindings["item"].reason == "competing-bindings"


def test_completed_source_only_and_class_indexes_do_not_publish(tmp_path: Path) -> None:
    s = _snapshot(tmp_path, "class Outer:\n    class Inner: global reserved\n")
    outer = s.tree.body[0]
    assert isinstance(outer, ast.ClassDef)
    with (
        exports.share_binding_writes(),
        exports.observe_export_costs() as observation,
        lexical.observe_scope_costs() as costs,
    ):
        source = exports.python_export_bindings("", s.identity, s.tree)
        assert source.binding("Outer").kind == "local"
        assert _index(s).class_scope(outer).binding("Inner").kind == "local"
        _scopes(s)
    assert costs.export_reuses == 0 and costs.rescanned_entries == 2
    assert observation.writes.record()["fallback_flags"] == 0
