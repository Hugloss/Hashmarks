"""Compare the lexical visitor with native dispatch and field enumeration."""

from __future__ import annotations

import ast
from collections.abc import Callable, Iterator
from copy import copy

import pytest

from hashmarks.codemap import python_binding_scope as lexical
from hashmarks.codemap.source_binding_contract import BindingObservationBound
from hashmarks.python_ast_cache import (
    iter_python_child_nodes,
    known_python_children,
    parse_python_ast,
)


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
        "from pkg import item as fallback\n"
        "def f(arg: T, /, *args, required, named=fallback, **kwargs):\n"
        "    a, b = [arg.x, arg[1]]\n"
        "    if a and not b:\n"
        "        assert required, a + b\n"
        "        invoke(**{'a': a, **kwargs})\n"
        "        return\n"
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


def test_common_child_layouts_preserve_identity_and_skip_only_missing_slots() -> None:
    tree = parse_python_ast(
        """import first, second as alias
from pkg import member
def f(a, /, b=one, *rest, required, optional=two, **extra):
    if a and not b:
        assert required
        assert optional, b + a
        return
    else:
        invoke(limit=a, **extra)
    return {a: one, **extra, b: two}
"""
    )
    direct = {
        ast.keyword,
        ast.Expr,
        ast.Return,
        ast.Assert,
        ast.If,
        ast.arguments,
        ast.alias,
        ast.BinOp,
        ast.BoolOp,
        ast.UnaryOp,
        ast.Dict,
        ast.Import,
        ast.ImportFrom,
    }
    seen = set()
    for node in ast.walk(tree):
        if type(node) in direct:
            children = known_python_children(node)
            assert children is not None
            assert list(children) == list(ast.iter_child_nodes(node))
            seen.add(type(node))
    assert seen == direct
    _, expected = _events(_NativeDispatch, tree)
    with lexical.observe_scope_costs() as costs:
        _, actual = _events(lexical.PythonScopes, tree)
    assert actual == expected
    assert costs.generic_walks == 0


def test_suite_and_match_layouts_preserve_native_order_without_generic_walks() -> None:
    tree = parse_python_ast(
        """async def collect(items, opts):
    total = 0
    with open("x") as fh, ctx() as other:
        total += len(items)
    for i, v in enumerate(items):
        total += v
    while total < 10:
        total += 1
    try:
        result = await fetch(items[0:2], *items, **opts)
    except ValueError as err:
        raise RuntimeError("bad") from err
    except (TypeError, KeyError):
        result = {i: v for i, v in enumerate(items)}
    else:
        result = {*items}
    finally:
        pass
    data = f"{result!r:>10} {total}"
    return result if total else None

def gen(data):
    yield 1
    yield from range(2)
    if (n := len([1])):
        print(n)
    del data
    match data:
        case [first, *rest] if first:
            return first
        case {"key": value, **others}:
            return value
        case Point(x=px, y=py):
            return px
        case 42 | 43:
            return 0
        case _:
            return None
"""
    )
    for node in ast.walk(tree):
        children = known_python_children(node)
        if children is not None:
            assert list(children) == list(ast.iter_child_nodes(node))
    _, expected = _events(_NativeDispatch, tree)
    with lexical.observe_scope_costs() as costs:
        _, actual = _events(lexical.PythonScopes, tree)
    assert actual == expected
    assert costs.generic_walks == 0


def test_parameter_walk_keeps_later_default_lists_lazy() -> None:
    class Defaults(list[ast.expr | None]):
        def __iter__(self) -> Iterator[ast.expr | None]:
            raise AssertionError("keyword defaults were read before their field")

    node = ast.parse("def f(x, /, *, key): pass").body[0]
    assert isinstance(node, ast.FunctionDef)
    node.args.kw_defaults = Defaults([None])
    children = iter_python_child_nodes(node.args)
    assert next(children) is node.args.posonlyargs[0]


def test_generic_fallback_counts_only_native_type_names(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class PrivateStatement(ast.Expr):
        pass

    tree = ast.parse("assert a, b\nassert x, y\n")
    first, second = tree.body
    assert isinstance(first, ast.Assert) and isinstance(second, ast.Assert)
    monkeypatch.setattr(first, "_fields", ("msg", "test"))
    del second.test
    tree.body.append(PrivateStatement(value=ast.Constant(value=1)))
    for node in tree.body:
        assert known_python_children(node) is None
        assert list(iter_python_child_nodes(node)) == list(ast.iter_child_nodes(node))
    with lexical.observe_scope_costs() as costs:
        actual = lexical.PythonScopes(tree)
    assert actual.nodes == _NativeDispatch(tree).nodes
    assert costs.generic_walks == 3
    assert costs.record()["generic_walks_by_type"] == {"Assert": 2, "other": 1}
