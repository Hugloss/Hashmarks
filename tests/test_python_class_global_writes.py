"""Class creation can publish writes from nested classes, but not method bodies."""

from __future__ import annotations

import ast
import json
from unittest.mock import patch

import pytest
from contract_assertions import assert_object

from hashmarks.codemap import python_binding_scope as lexical
from hashmarks.codemap.python_exports import _binding_writes
from hashmarks.codemap.source_binding_contract import BindingObservationBound
from hashmarks.python_ast_cache import parse_python_ast


def test_class_headers_and_conditional_sites_keep_the_lexical_sequence() -> None:
    tree = parse_python_ast(
        "if ready:\n"
        "    before = 1\n"
        "    @decorate((dec := 1))\n"
        "    class Outer((base := Parent), metaclass=(meta := Factory)):\n"
        "        class Inner: pass\n"
        "    class Other: pass\n"
        "    after = 1\n"
    )
    expected = ["before", "Outer", "base", "meta", "dec", "Other", "after"]
    assert (
        list(_binding_writes(tree.body[0], annotation_targets_bind=False)) == expected
    )
    with (
        lexical.observe_scope_costs() as costs,
        patch.object(lexical, "_scope_bindings", wraps=lexical._scope_bindings) as bind,
        patch.object(lexical, "_binding_writes", wraps=_binding_writes) as walk,
    ):
        result = lexical.PythonScopes(tree)
    assert bind.call_args_list[0].args[1] == [(tree.body[0], expected)]
    assert not any(isinstance(c.args[0], ast.stmt) for c in walk.call_args_list)
    assert list(result.root.bindings) == expected
    assert result.root.bindings["Outer"].reason == "conditional-or-unsupported-binding"
    assert list(result.scopes[1].bindings) == ["Inner"]
    assert costs.rescanned_entries == 0
    classes = assert_object(costs.record()["class_globals"])
    assert classes["visits"] == 3 and classes["visitor_entries"] == 2
    assert classes["with_declarations"] == classes["with_nested_declarations"] == 0
    assert classes["with_global_writes"] == classes["global_bindings"] == 0
    assert "Outer" not in json.dumps(classes)


def test_nested_class_globals_keep_duplicate_sites_before_name_and_header() -> None:
    tree = parse_python_ast(
        "from pkg import item\n"
        "class Outer((base := Parent)):\n"
        "    global direct\n"
        "    direct = 1\n"
        "    if flag:\n"
        "        class Middle:\n"
        "            class Inner:\n"
        "                global item\n"
        "                item = 1\n"
        "                del item\n"
        "    direct = 2\n"
        "item = replacement\n"
    )
    first, outer, last = tree.body
    with lexical.observe_scope_costs() as costs:
        result = lexical.PythonScopes(tree)
    assert list(_binding_writes(outer)) == [
        "direct",
        "item",
        "item",
        "direct",
        "Outer",
        "base",
    ]
    assert list(result.root.bindings) == ["item", "direct", "Outer", "base"]
    assert result.root.external_writes == {"direct", "item"}
    item = result.root.bindings["item"]
    assert item.reason == "competing-bindings"
    assert [s for s, _ in item.writes] == [first, outer, outer, last]
    assert [b.kind if b else None for _, b in item.writes] == [
        "import",
        None,
        None,
        "alias",
    ]
    assert costs.rescans["class_globals"].by_scope == {"module": 1, "class": 2}
    classes = assert_object(costs.record()["class_globals"])
    assert classes["with_declarations"] == classes["with_nested_declarations"] == 2
    assert classes["with_global_writes"] == classes["global_bindings"] == 2
    assert classes["rescans_by_reason"] == {"class_globals": 3}
    assert "direct" not in json.dumps(classes)


@pytest.mark.parametrize(
    "body", ["global exported", "global exported\n            exported = 1"]
)
def test_declaration_propagates_through_immediate_classes_even_without_a_write(
    body: str,
) -> None:
    tree = parse_python_ast(
        "class Outer:\n"
        "    if flag:\n"
        "        class Inner:\n"
        f"            {body}\n"
        "class Sibling: pass\n"
    )
    with lexical.observe_scope_costs() as costs:
        result = lexical.PythonScopes(tree)
    writes = int("=" in body)
    assert list(result.root.bindings) == (["exported"] if writes else []) + [
        "Outer",
        "Sibling",
    ]
    assert result.root.external_writes == ({"exported"} if writes else set())
    classes = assert_object(costs.record()["class_globals"])
    assert classes["visits"] == 3 and classes["visitor_entries"] == 1
    assert classes["with_declarations"] == classes["with_nested_declarations"] == 1
    assert classes["with_global_writes"] == classes["global_bindings"] == writes
    assert classes["rescans_by_reason"] == {"class_globals": 2}


def test_method_boundary_stops_immediate_class_propagation() -> None:
    tree = parse_python_ast(
        "class Outer:\n"
        "    async def later(self):\n"
        "        global method_write\n"
        "        method_write = 1\n"
        "        class Local:\n"
        "            global nested\n"
        "            nested = 2\n"
    )
    with lexical.observe_scope_costs() as costs:
        result = lexical.PythonScopes(tree)
    assert list(result.root.bindings) == ["Outer"]
    assert list(result.scopes[1].bindings) == ["later"]
    assert "nested" in result.scopes[2].bindings
    assert result.root.external_writes == {"method_write", "nested"}
    assert costs.rescans["class_globals"].by_scope == {"function": 1}
    classes = assert_object(costs.record()["class_globals"])
    assert classes["with_nested_declarations"] == 0
    assert classes["with_global_writes"] == classes["visitor_entries"] == 1


def test_cutoff_cannot_publish_a_partial_class_or_lose_an_earlier_trigger(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    tree = parse_python_ast(
        "if ready:\n"
        "    data = [(captured := x) for x in items]\n"
        "    class Outer:\n"
        "        class Inner:\n"
        "            global item\n"
        "            item = 1\n"
    )
    with lexical.observe_scope_costs() as full:
        expected = lexical.PythonScopes(tree)
    assert list(expected.root.bindings) == ["data", "captured", "item", "Outer"]
    assert full.classes.rescans == {"comprehension": 1, "class_globals": 1}
    for bound in range(len(expected.nodes)):
        monkeypatch.setattr(lexical, "MAX_BINDING_NODES", bound)
        partial = lexical.PythonScopes.__new__(lexical.PythonScopes)
        with (
            lexical.observe_scope_costs() as costs,
            pytest.raises(BindingObservationBound),
        ):
            partial.__init__(tree)
        assert partial.nodes == expected.nodes[:bound]
        assert all(not scope.bindings for scope in partial.scopes)
        assert not partial._entry_sites and not partial._nested_class_globals
        assert "class_globals" not in costs.record()
