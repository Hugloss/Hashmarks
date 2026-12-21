"""Compare the lexical visitor with native dispatch and field enumeration."""

from __future__ import annotations

import ast
from collections.abc import Callable, Iterator
from copy import copy

import pytest

from hashmarks.codemap import python_binding_scope as lexical
from hashmarks.codemap.source_binding_contract import BindingObservationBound
from hashmarks.python_ast_cache import iter_python_child_nodes, parse_python_ast


class _NativeDispatch(lexical.PythonScopes):
    def _resolve_handler(self, kind: type[ast.AST]) -> Callable[[ast.AST], None]:
        return lambda node: ast.NodeVisitor.visit(self, node)

    def generic_visit(self, node: ast.AST) -> None:
        ast.NodeVisitor.generic_visit(self, node)


def _events(
    visitor: type[lexical.PythonScopes], tree: ast.Module
) -> tuple[lexical.PythonScopes, list[tuple[ast.AST, ast.AST]]]:
    visits: list[tuple[ast.AST, ast.AST]] = []
    original = visitor.visit

    def record(self: lexical.PythonScopes, node: ast.AST) -> None:
        visits.append((node, self.current.node))
        original(self, node)

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(visitor, "visit", record)
        syntax = visitor(tree)
    return syntax, visits


def test_each_occurrence_keeps_native_order_and_owner() -> None:
    tree = parse_python_ast(
        """@decorate(source[0])
class Service(Base):
    data: dict[str, list[int]]
    async def run(self, value: T = init(1)) -> list[T]:
        a, b = [value, self.data[0]]
        self.data[a] = f(a, label=f"{b!r}", **kwargs)
        del self.data[b]
        if a < value <= b:
            return [x for x in items if allowed(x)]
        return (lambda n: n.method(arg=value))(a)
"""
    )
    expected, before = _events(_NativeDispatch, tree)
    actual, after = _events(lexical.PythonScopes, tree)
    assert before == after
    assert actual.nodes == expected.nodes == [node for node, _ in before]
    assert [s.node for s in actual.scopes] == [s.node for s in expected.scopes]
    assert actual.mutation_candidates == expected.mutation_candidates
    assert actual.type_nodes == expected.type_nodes
    assert actual.annotation_roots == expected.annotation_roots
    assert actual.literal_arguments == expected.literal_arguments
    assert actual.formatted_string_parts == expected.formatted_string_parts
    assert all(actual.owners[n].node is expected.owners[n].node for n in actual.nodes)
    assert not actual._handlers


def test_every_node_boundary_accepts_the_same_prefix(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    tree = parse_python_ast(
        "def f(arg: T):\n"
        "    a, b = [arg.x, arg[1]]\n"
        "    return invoke(a < b < arg, flag=b)\n"
    )
    expected = _NativeDispatch(tree)
    for bound in range(len(expected.nodes)):
        monkeypatch.setattr(lexical, "MAX_BINDING_NODES", bound)
        partial = lexical.PythonScopes.__new__(lexical.PythonScopes)
        with (
            lexical.observe_scope_costs() as costs,
            pytest.raises(BindingObservationBound),
        ):
            partial.__init__(tree)
        assert partial.nodes == expected.nodes[:bound]
        assert not partial._handlers
        assert costs.nodes == bound and costs.bounded == 1
        assert costs.reused_entries == costs.rescanned_entries == 0
    monkeypatch.setattr(lexical, "MAX_BINDING_NODES", len(expected.nodes))
    assert lexical.PythonScopes(tree).nodes == expected.nodes


def test_budget_does_not_consume_later_arguments() -> None:
    class Keywords(list[ast.keyword]):
        def __iter__(self) -> Iterator[ast.keyword]:
            raise AssertionError("keyword list was opened beyond the node budget")

    tree = ast.parse("f(1, 2, key=3)")
    statement = tree.body[0]
    assert isinstance(statement, ast.Expr) and isinstance(statement.value, ast.Call)
    statement.value.keywords = Keywords(statement.value.keywords)
    # Module, statement, call, callee, context and the first argument fit.
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(lexical, "MAX_BINDING_NODES", 6)
        with pytest.raises(BindingObservationBound):
            lexical.PythonScopes(tree)


def test_child_enumeration_is_layout_sensitive_even_after_a_dispatch_hit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    tree = ast.parse("a[b] = obj.value\nother[i] = f(x)\n")
    subscripts = [n for n in ast.walk(tree) if isinstance(n, ast.Subscript)]
    changed = subscripts[1]
    monkeypatch.setattr(changed, "_fields", ("ctx", "slice", "value"))
    for node in ast.walk(tree):
        assert list(iter_python_child_nodes(node)) == list(ast.iter_child_nodes(node))
    assert lexical.PythonScopes(tree).nodes == _NativeDispatch(tree).nodes
    partial = copy(subscripts[0])
    del partial.slice
    assert list(iter_python_child_nodes(partial)) == list(ast.iter_child_nodes(partial))


def test_cached_methods_belong_only_to_their_visitor() -> None:
    class Visitor(lexical.PythonScopes):
        def visit_Name(self, node: ast.Name) -> None:
            seen.append((self, node.id))
            super().visit_Name(node)

    seen: list[tuple[Visitor, str]] = []
    tree = parse_python_ast("a = b\nc = d\n")
    with lexical.observe_scope_costs() as costs:
        first = Visitor(tree)
        second = Visitor(tree)
    assert seen == [(visitor, name) for visitor in (first, second) for name in "abcd"]
    # Module, Assign and Name dispatch once per tree. Context leaves never dispatch.
    assert costs.handler_lookups == 6 and costs.generic_walks == 0
