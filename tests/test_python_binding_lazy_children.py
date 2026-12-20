"""Keep Python binding traversal exactly equivalent to the list-based observer."""

from __future__ import annotations

import ast
from collections.abc import Iterator
from copy import copy
from unittest.mock import patch

import pytest

from hashmarks.codemap import python_exports
from hashmarks.codemap.python_exports import (
    _binding_children,
    _binding_write_children,
    _binding_writes,
)
from hashmarks.python_ast_cache import parse_python_ast


def _original_children(node: ast.AST) -> list[ast.AST]:
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
        body = set(node.body)
        return [child for child in ast.iter_child_nodes(node) if child not in body]
    if isinstance(node, ast.Lambda):
        return [node.args]
    if isinstance(node, ast.comprehension):
        return [node.iter, *node.ifs]
    return list(ast.iter_child_nodes(node))


def _original_write_children(
    node: ast.AST, annotation_targets_bind: bool
) -> list[ast.AST]:
    children = _original_children(node)
    if (
        isinstance(node, ast.AnnAssign)
        and node.value is None
        and isinstance(node.target, ast.Name)
        and not annotation_targets_bind
    ):
        children.remove(node.target)
    return children


@pytest.fixture
def syntax_tree() -> ast.Module:
    return ast.parse(
        """
import os
VALUE: int
class Example(Base):
    global GLOBAL
    GLOBAL = 1

    @staticmethod
    def transform(self, items, *, value: int = 0):
        local = [x + 1 for x in items if x > value]
        generator = (y for y in local if y % 2)
        mapping = {str(x): x for x in local}
        fn = lambda x, y=value: x + y
        for item in generator:
            if (current := fn(item)) > 2:
                yield current
        try:
            raise ValueError()
        except ValueError as exc:
            value = str(exc)
        match value:
            case str() as text:
                yield text

def outer():
    def inner():
        return GLOBAL
    return inner()
"""
    )


def test_lazy_binding_children_keep_exact_identity_and_order(
    syntax_tree: ast.Module,
) -> None:
    nodes = list(ast.walk(syntax_tree))
    assert len(nodes) > 100
    for node in nodes:
        expected = _original_children(node)
        actual = list(_binding_children(node))
        assert actual == expected
        assert all(left is right for left, right in zip(actual, expected, strict=True))
        assert list(_binding_children(node)) == expected
        for annotation_targets_bind in (False, True):
            assert list(_binding_write_children(node, annotation_targets_bind)) == (
                _original_write_children(node, annotation_targets_bind)
            )


def test_annotation_only_preserves_remove_one_semantics_for_shared_ast() -> None:
    # Ill-formed sharing must not silently change the original observer's
    # behavior: remove() removes exactly one occurrence of the target.
    reused = ast.Name(id="x", ctx=ast.Store())
    node = ast.AnnAssign(target=reused, annotation=reused, value=None, simple=1)
    original = _original_write_children(node, annotation_targets_bind=False)
    assert original == [reused]
    actual = list(_binding_write_children(node, annotation_targets_bind=False))
    assert actual == original


@pytest.mark.parametrize(
    "header",
    [
        "def f(arg=(default := value))",
        "async def f(arg=(default := value))",
        "class C((base := Parent), metaclass=(meta := Factory))",
    ],
)
def test_header_walk_keeps_order_without_iterating_the_suite(header: str) -> None:
    class UnvisitedSuite(list[ast.stmt]):
        def __iter__(self) -> Iterator[ast.stmt]:
            raise AssertionError("the header walk entered the definition body")

    node = parse_python_ast(
        f"@decorate((setting := option))\n{header}:\n    nested = 1\n"
    ).body[0]
    assert isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
    expected = _original_children(node)
    node = copy(node)
    node.body = UnvisitedSuite(node.body)
    assert list(_binding_children(node)) == expected
    names = list(_binding_writes(node, include_class_globals=False))
    assert names == (
        ["C", "base", "meta", "setting"]
        if isinstance(node, ast.ClassDef)
        else ["f", "default", "setting"]
    )


def test_write_walk_skips_loads_but_visits_receivers_and_call_arguments() -> None:
    tree = parse_python_ast(
        "result = (receiver := obj).run(0, (a := first), *args, "
        "key=(b := second), **options)\ndel old\n"
    )
    with patch.object(python_exports, "_binding_writes", wraps=_binding_writes) as walk:
        assert list(_binding_writes(tree)) == ["result", "receiver", "a", "b", "old"]
    for call in walk.call_args_list:
        node = call.args[0]
        assert not isinstance(node, ast.Constant)
        assert not (isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load))
    for node in ast.walk(tree):
        assert list(_binding_children(node)) == _original_children(node)


def test_partial_expression_keeps_the_remaining_children_in_order() -> None:
    call = parse_python_ast("service.send(payload, key=value)").body[0]
    assert isinstance(call, ast.Expr) and isinstance(call.value, ast.Call)
    partial = copy(call.value)
    del partial.func
    assert list(_binding_children(partial)) == _original_children(partial)


def test_nested_class_global_writes_still_escape_to_module_scope() -> None:
    tree = parse_python_ast(
        "class Outer:\n"
        "    class Inner:\n"
        "        global exported\n"
        "        exported = local = 1\n"
    )
    assert list(_binding_writes(tree)) == ["exported", "Outer"]
    assert list(_binding_writes(tree, frozenset({"exported"}))) == ["exported"]


def test_binding_observations_keep_legacy_result_on_multiple_scopes(
    syntax_tree: ast.Module,
) -> None:
    for node in syntax_tree.body:
        for annotated in (False, True):
            # Independently enumerate all direct lexical writes by tracing the
            # old child collector, including nested walrus, classes and comprehensions.
            old = _original_subtree_writes(node, annotation_targets_bind=annotated)
            new = list(_binding_writes(node, annotation_targets_bind=annotated))
            assert new == old


def _original_subtree_writes(
    node: ast.AST, *, annotation_targets_bind: bool
) -> list[str]:
    # The independent oracle uses the former list-based child walk. It keeps
    # the production lexical-write rules and documents their traversal order.
    from hashmarks.codemap.python_exports import (
        _class_global_writes,
        _node_binding_writes,
    )

    def walk(item: ast.AST) -> list[str]:
        if isinstance(item, ast.Name):
            return [item.id] if isinstance(item.ctx, (ast.Store, ast.Del)) else []
        if isinstance(item, ast.Constant) or not item._fields:
            return []
        names: list[str] = []
        if isinstance(item, ast.ClassDef):
            names.extend(_class_global_writes(item))
        if isinstance(item, (ast.stmt, ast.ExceptHandler, ast.pattern)):
            names.extend(_node_binding_writes(item))
        for child in _original_write_children(item, annotation_targets_bind):
            names.extend(walk(child))
        return names

    return walk(node)
