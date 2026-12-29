"""Write reuse must never suppress syntax visits or change lexical ownership."""

from __future__ import annotations

import ast
from pathlib import Path
from unittest.mock import patch

import pytest

from hashmarks.codemap import python_binding_scope as lexical
from hashmarks.codemap import python_export_order as order
from hashmarks.codemap import python_exports as exports
from hashmarks.codemap.source_binding_contract import BindingObservationBound
from hashmarks.python_ast_cache import PythonAstSnapshot, read_python_ast


def _snapshot(tmp_path: Path, text: str) -> PythonAstSnapshot:
    path = tmp_path / "caller.py"
    path.write_text(text)
    return read_python_ast(path)


def _index(s: PythonAstSnapshot) -> exports.PythonExportBindings:
    index = exports.python_export_bindings("/caller.py", s.identity, s.tree)
    assert len(index.writes) == len(s.tree.body)
    return index


def _check_scopes(actual: lexical.PythonScopes, expected: lexical.PythonScopes) -> None:
    assert actual.nodes == expected.nodes
    assert [actual.owners[n].node for n in actual.nodes] == [
        expected.owners[n].node for n in expected.nodes
    ]
    assert actual.mutation_candidates == expected.mutation_candidates
    assert actual.literal_arguments == expected.literal_arguments
    assert actual.type_nodes == expected.type_nodes
    assert actual.annotation_only_targets == expected.annotation_only_targets
    assert actual.submodule_imports == expected.submodule_imports
    for new, old in zip(actual.scopes, expected.scopes, strict=True):
        assert new.node is old.node
        assert new.external_writes == old.external_writes
        assert new.possible_namespace_aliases == old.possible_namespace_aliases
        assert new.globals == old.globals and new.nonlocals == old.nonlocals
        assert new.star_import == old.star_import
        assert list(new.bindings) == list(old.bindings)
        for key, b in new.bindings.items():
            previous = old.bindings[key]
            assert (b.kind, b.node, b.reason) == (
                previous.kind,
                previous.node,
                previous.reason,
            )
            assert [n for n, _ in b.writes] == [n for n, _ in previous.writes]


def test_ordered_writes_skip_collection_but_visit_every_owner(tmp_path: Path) -> None:
    s = _snapshot(
        tmp_path,
        "from pkg.sub import first as x, second as y, third as x\n"
        "x = (x := y)\n"
        "async def run(arg: T = make(1)) -> T:\n"
        "    global seen\n"
        "    import foo.bar as alias\n"
        "    seen = (seen := arg)\n"
        "    hint: T\n"
        "    def nested():\n"
        "        nonlocal hint\n"
        "        hint = alias.call(2)\n"
        "    return nested()\n",
    )
    fn = s.tree.body[-1]
    assert isinstance(fn, ast.AsyncFunctionDef)
    full = lexical.PythonScopes(s.tree)
    with exports.share_binding_writes(), lexical.observe_scope_costs() as costs:
        assert not _index(s).function_body_binds(fn, "absent", s)
        with (
            patch.object(
                lexical, "_node_binding_writes", wraps=lexical._node_binding_writes
            ) as direct,
            patch.object(
                lexical, "_binding_writes", wraps=lexical._binding_writes
            ) as stores,
        ):
            actual = lexical.PythonScopes(
                s.tree, collector=exports.BodyWrites.for_snapshot(s)
            )
    _check_scopes(actual, full)
    direct.assert_not_called()
    # Only the nested body, which had no earlier probe, collects a store.
    assert [c.args[0].id for c in stores.call_args_list] == ["hint"]
    assert costs.visitor_from_export == 3 and costs.visitor_from_function == 6
    assert costs.visitor_empty_reuses == 2 and costs.visitor_duplicate_writes == 3
    assert costs.visitor_ordered_exports == 2
    assert costs.reused_entries == 2 and costs.rescanned_entries == 0
    assert actual.root.bindings["x"].reason == "competing-bindings"


@pytest.mark.parametrize("bound", ["_MAX_WRITES", "_MAX_CHARACTERS"])
def test_export_order_budget_is_shared_and_never_admits_a_prefix(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, bound: str
) -> None:
    monkeypatch.setattr(order, bound, 3)
    a = _snapshot(tmp_path, "import a,b\n")
    b = _snapshot(tmp_path, "import x,x,z\nflag = 1\n")
    with (
        exports.share_binding_writes(),
        exports.observe_export_costs() as observed,
        lexical.observe_scope_costs() as costs,
    ):
        assert _index(a).writes[a.tree.body[0]] == {"a", "b"}
        assert _index(b).writes[b.tree.body[0]] == {"x", "z"}
        for s in (a, b):
            actual = lexical.PythonScopes(
                s.tree, collector=exports.BodyWrites.for_snapshot(s)
            )
            assert list(actual.root.bindings) == (
                ["a", "b"] if s is a else ["x", "z", "flag"]
            )
    assert actual.root.bindings["x"].reason == "competing-bindings"
    assert costs.visitor_from_export == 2 and costs.reused_entries == 1
    assert costs.visitor_ordered_exports == 1
    work = observed.writes.record()
    assert work["export_order_entries"] == work["export_order_overflow"] == 1


def test_revalidate_both_sources_after_visiting(tmp_path: Path) -> None:
    s = _snapshot(tmp_path, "from lib import a,b\ndef run():\n    a=b\n    return a\n")
    fn = s.tree.body[-1]
    assert isinstance(fn, ast.FunctionDef)

    class ReplaceIndex(lexical.PythonScopes):
        def visit_Module(self, node: ast.Module) -> None:
            super().visit_Module(node)
            exports.python_export_bindings("/replacement.py", s.identity, node)

    full = lexical.PythonScopes(s.tree)
    with exports.share_binding_writes(), lexical.observe_scope_costs() as costs:
        assert not _index(s).function_body_binds(fn, "absent", s)
        actual = ReplaceIndex(s.tree, collector=exports.BodyWrites.for_snapshot(s))
    _check_scopes(actual, full)
    assert costs.visitor_invalidated == costs.rescanned_entries == 4
    assert costs.rescans["invalidated"].by_scope == {"module": 2, "function": 2}
    assert costs.visitor_from_function == costs.visitor_from_export == 0


def test_partial_local_probe_and_node_limit_never_publish_a_visitor_result(
    tmp_path: Path,
) -> None:
    s = _snapshot(tmp_path, "def run():\n    first=1\n    x=(y:=2)\n    last=3\n")
    fn = s.tree.body[0]
    assert isinstance(fn, ast.FunctionDef)
    full = lexical.PythonScopes(s.tree)
    with exports.share_binding_writes(), lexical.observe_scope_costs() as costs:
        assert _index(s).function_body_binds(fn, "x", s)
        collector = exports.BodyWrites.for_snapshot(s)
        assert collector is not None
        with (
            patch.object(lexical, "MAX_BINDING_NODES", len(full.nodes) - 1),
            pytest.raises(BindingObservationBound),
        ):
            lexical.PythonScopes(s.tree, collector=collector)
        assert costs.nodes == len(full.nodes) - 1
        assert costs.visitor_from_function == costs.visitor_from_export == 0
        assert not collector.pending and not collector.module
        actual = lexical.PythonScopes(s.tree, collector=collector)
    _check_scopes(actual, full)
    assert list(actual.function_scopes[fn].bindings) == ["first", "x", "y", "last"]
    assert costs.visitor_from_function == costs.visitor_from_export == 1
    assert costs.reused_entries == 2
