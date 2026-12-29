"""Rescan diagnostics describe completed lexical work without supplying evidence."""

from __future__ import annotations

import ast
import json
from unittest.mock import patch

import pytest
from contract_assertions import assert_object

from hashmarks.codemap import python_binding_scope as lexical
from hashmarks.codemap.source_binding_contract import BindingObservationBound
from hashmarks.python_ast_cache import parse_python_ast


def test_reasons_count_first_trigger_per_entry_and_keep_nested_scopes_separate() -> (
    None
):
    tree = parse_python_ast(
        "class PrivateName:\n"
        "    global reserved\n"
        "    secret: T\n"
        "def f(xs):\n"
        "    if xs:\n"
        "        a = [(taken := x) for x in xs]\n"
        "        try: pass\n"
        "        except ValueError as err: pass\n"
        "    try: pass\n"
        "    except TypeError as exc: pass\n"
        "    match xs:\n"
        "        case [head, *tail]: pass\n"
    )
    with lexical.observe_scope_costs() as costs:
        lexical.PythonScopes(tree)
    report = costs.record()
    assert "PrivateName" not in json.dumps(report)
    assert "secret" not in json.dumps(report)
    rows = assert_object(report["rescans_by_reason"])
    expected = {
        "class_globals": ("ClassDef", "module", 1),
        "comprehension": ("If", "function", 3),
        "pattern_match": ("Match", "function", 2),
    }
    annotation = assert_object(assert_object(report["annotation_only"])["class"])
    assert annotation["visits"] == annotation["visitor_empty"] == 1
    assert annotation["rescans_by_reason"] == {}
    handlers = assert_object(report["exception_handlers"])
    assert handlers["visits"] == handlers["named"] == 2
    assert handlers["visitor_entries"] == handlers["visitor_writes"] == 1
    assert handlers["rescans_by_reason"] == {"comprehension": 1}
    assert set(rows) == set(expected)
    assert report["rescanned_entries"] == len(expected)
    elapsed = 0.0
    for reason, (kind, scope, writes) in expected.items():
        row = assert_object(rows[reason])
        assert row["entries"] == 1 and row["writes"] == writes
        assert row["empty"] == int(not writes)
        assert row["by_entry_type"] == {kind: 1} and row["by_scope"] == {scope: 1}
        seconds = row["seconds"]
        assert isinstance(seconds, float) and seconds >= 0
        elapsed += seconds
    assert report["rescan_seconds"] == pytest.approx(elapsed)
    assert elapsed <= costs.elapsed_ns / 1e9


def test_resume_preserves_write_order_targets_and_nested_owners() -> None:
    tree = parse_python_ast(
        "from pkg import item\n"
        "if available:\n"
        "    item = [(lambda: (hidden := n)) for n in values]\n"
        "    pairs = {k:v for k, *rest in rows for v in rest if v}\n"
        "    other = {x for x in (a for a in values)}\n"
        "    item = alias\n"
        "del item\n"
    )
    with patch.object(lexical, "_comprehension_can_resume", return_value=False):
        reference = lexical.PythonScopes(tree)
    with (
        lexical.observe_scope_costs() as costs,
        patch.object(lexical, "_binding_writes", wraps=lexical._binding_writes) as walk,
    ):
        actual = lexical.PythonScopes(tree)
    assert costs.comprehension_resumes == 4 and costs.rescanned_entries == 0
    assert not any(isinstance(c.args[0], ast.stmt) for c in walk.call_args_list)
    assert actual.nodes == reference.nodes
    assert all(actual.owners[n].node is reference.owners[n].node for n in actual.nodes)
    for left, right in zip(actual.scopes, reference.scopes, strict=True):
        assert left.node is right.node
        assert [(k, b.kind, b.reason, b.node) for k, b in left.bindings.items()] == [
            (k, b.kind, b.reason, b.node) for k, b in right.bindings.items()
        ]
    assert list(actual.root.bindings) == ["item", "pairs", "other"]
    first, conditional, last = tree.body
    assert [site for site, _ in actual.root.bindings["item"].writes] == [
        first,
        conditional,
        conditional,
        last,
    ]


@pytest.mark.parametrize(
    "expr",
    [
        "[(found := x) for x in values]",
        "{(found := k): (again := v) for k,v in values}",
        "{x for x in values if (found := x)}",
        "(x for x in values for y in more if (found := y))",
        "[[(found := x) for x in xs] for xs in values]",
        "[(lambda z=(found := x): z) for x in values]",
    ],
)
def test_walrus_still_requires_complete_outer_walk(expr: str) -> None:
    tree = parse_python_ast(
        f"def f(values):\n    result = {expr}\n    after = result\n"
    )
    with lexical.observe_scope_costs() as costs:
        actual = lexical.PythonScopes(tree)
    assert "found" in actual.scopes[1].bindings
    assert "after" in actual.scopes[1].bindings
    assert "found" not in actual.root.bindings
    assert costs.rescanned_entries >= 1
    assert set(costs.rescans) == {"comprehension"}


def test_incomplete_visits_and_interrupted_walks_cannot_report_empty_results(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    tree = parse_python_ast("values = [v for v in xs]\nhint: T\n")
    limit = len(lexical.PythonScopes(tree).nodes) - 1
    with lexical.observe_scope_costs() as costs, monkeypatch.context() as cap:
        cap.setattr(lexical, "MAX_BINDING_NODES", limit)
        with pytest.raises(BindingObservationBound):
            lexical.PythonScopes(tree)
    assert costs.bounded == 1 and costs.nodes == limit
    assert costs.comprehension_resumes == costs.rescanned_entries == 0
    assert "rescans_by_reason" not in costs.record()

    with lexical.observe_scope_costs() as stopped:
        names = lexical._rescan_writes(
            tree.body[0], "module", lexical._Missing.DEFERRED, False
        )
        assert next(names) == "values"
    assert (
        stopped.rescanned_entries == 0 and "rescans_by_reason" not in stopped.record()
    )


def test_custom_entry_type_and_unexpected_layout_use_safe_fallback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class PrivateStatement(ast.If):
        pass

    tree = parse_python_ast("if flag:\n    values = [x for x in items]\n")
    stmt = tree.body[0]
    assert isinstance(stmt, ast.If)
    tree.body[0] = PrivateStatement(test=stmt.test, body=stmt.body, orelse=[])
    comp = next(n for n in ast.walk(tree) if isinstance(n, ast.ListComp))
    monkeypatch.setattr(comp, "_fields", ("generators", "elt"))
    with lexical.observe_scope_costs() as costs:
        syntax = lexical.PythonScopes(tree)
    assert "values" in syntax.root.bindings
    assert costs.rescans["comprehension"].by_entry_type == {"other": 1}
    assert "PrivateStatement" not in json.dumps(costs.record())
