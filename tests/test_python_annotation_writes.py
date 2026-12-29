"""Value-free annotations suppress only direct name stores at module and class scope."""

from __future__ import annotations

import ast
import json
from unittest.mock import patch

import pytest

from hashmarks.codemap import python_binding_scope as lexical
from hashmarks.codemap.python_exports import _binding_writes
from hashmarks.codemap.source_binding_contract import BindingObservationBound
from hashmarks.python_ast_cache import parse_python_ast


def test_name_binding_depends_on_scope_and_value_without_losing_type_effects() -> None:
    tree = parse_python_ast(
        "from pkg import item\n"
        "item: (module_effect := T)\n"
        "class Owner:\n"
        "    from pkg import item\n"
        "    (item): (class_effect := T)\n"
        "    assigned: T = item\n"
        "    async def run(self):\n"
        "        from pkg import item\n"
        "        item: (local_effect := T)\n"
    )
    with lexical.observe_scope_costs() as costs:
        syntax = lexical.PythonScopes(tree)
    root, cls, local = syntax.scopes
    assert root.bindings["item"].kind == cls.bindings["item"].kind == "import"
    assert cls.bindings["assigned"].kind == "alias"
    assert local.bindings["item"].reason == "competing-bindings"
    for scope, effect in (
        (root, "module_effect"),
        (cls, "class_effect"),
        (local, "local_effect"),
    ):
        assert effect in scope.bindings
        assert scope.bindings[effect].reason == "conditional-or-unsupported-binding"
        assert costs.annotation_only[scope.kind].visits == 1
    assert costs.annotation_only["module"].visitor_writes == 1
    assert costs.annotation_only["class"].visitor_writes == 1
    assert costs.annotation_only["function"].visitor_writes == 2
    assert len(syntax.annotation_only_targets) == 3
    assert len(syntax.annotation_roots) == 4
    assert costs.rescanned_entries == 0
    assert costs.classes.visitor_entries == 1
    assert "class_effect" not in json.dumps(costs.record())


def test_compound_entry_keeps_ordered_target_and_annotation_effects() -> None:
    tree = parse_python_ast(
        "if ready:\n"
        "    before = 1\n"
        "    hint: (first := T)\n"
        "    (base := obj).field: (second := T)\n"
        "    obj[(key := 1)]: (first := U)\n"
        "    after = 2\n"
    )
    statement = tree.body[0]
    expected = ["before", "first", "base", "second", "key", "first", "after"]
    assert list(_binding_writes(statement, annotation_targets_bind=False)) == expected
    with (
        lexical.observe_scope_costs() as costs,
        patch.object(lexical, "_scope_bindings", wraps=lexical._scope_bindings) as bind,
        patch.object(lexical, "_binding_writes", wraps=_binding_writes) as walk,
    ):
        result = lexical.PythonScopes(tree)
    assert bind.call_args.args[1] == [(statement, expected)]
    assert all(c.args[0] is not statement for c in walk.call_args_list)
    assert "hint" not in result.root.bindings
    assert result.root.bindings["first"].reason == "competing-bindings"
    assert len(result.annotation_only_targets) == 3
    assert len(result.mutation_candidates) == 2
    assert all(n in result.annotation_only_targets for n in result.mutation_candidates)
    row = costs.annotation_only["module"]
    assert row.visits == 3 and row.named == row.visitor_entries == 1
    assert row.visitor_writes == len(expected)
    assert row.rescans == {} and costs.rescanned_entries == 0


def test_shared_name_is_omitted_at_target_position_only() -> None:
    shared = ast.Name(id="hint", ctx=ast.Store())
    ann = ast.AnnAssign(target=shared, annotation=shared, value=None, simple=1)
    tree = ast.Module(body=[ann], type_ignores=[])
    with lexical.observe_scope_costs() as costs:
        syntax = lexical.PythonScopes(tree)
    assert syntax.nodes.count(shared) == 2
    assert shared in syntax.type_nodes and shared in syntax.annotation_only_targets
    assert list(syntax.root.bindings) == ["hint"]
    assert costs.annotation_only["module"].visitor_writes == 1


@pytest.mark.parametrize("first", [True, False])
def test_annotation_preserves_prior_and_later_fallback(first: bool) -> None:
    annotation = "    item: T\n"
    capture = "    result = [(found := x) for x in values]\n"
    tree = parse_python_ast(
        "if ready:\n" + (annotation + capture if first else capture + annotation)
    )
    with lexical.observe_scope_costs() as costs:
        syntax = lexical.PythonScopes(tree)
    assert list(syntax.root.bindings) == ["result", "found"]
    assert costs.annotation_only["module"].rescans == {"comprehension": 1}
    assert costs.rescanned_entries == 1


def test_unexpected_annotation_layout_takes_complete_walk(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    tree = parse_python_ast("hint: (seen := T)\n")
    monkeypatch.setattr(
        tree.body[0], "_fields", ("annotation", "target", "value", "simple")
    )
    with lexical.observe_scope_costs() as costs:
        syntax = lexical.PythonScopes(tree)
    assert list(syntax.root.bindings) == ["seen"]
    assert costs.annotation_only["module"].rescans == {"annotation_only": 1}
    assert costs.rescans["annotation_only"].writes == 1


def test_node_limit_charges_annotation_target_and_type_before_binding(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    tree = parse_python_ast("class Record:\n    hint: resolve(T)\n")
    full = lexical.PythonScopes(tree)
    for bound in range(len(full.nodes)):
        monkeypatch.setattr(lexical, "MAX_BINDING_NODES", bound)
        partial = lexical.PythonScopes.__new__(lexical.PythonScopes)
        with (
            lexical.observe_scope_costs() as costs,
            pytest.raises(BindingObservationBound),
        ):
            partial.__init__(tree)
        assert partial.nodes == full.nodes[:bound]
        assert all(not scope.bindings for scope in partial.scopes)
        assert not partial._entry_sites and "annotation_only" not in costs.record()
        assert costs.reused_entries == costs.rescanned_entries == 0
