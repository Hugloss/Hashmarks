"""Independent multi-pass controls for one-pass Python body-shape fact extraction."""

from __future__ import annotations

import ast
import sys
from collections.abc import Iterator
from copy import copy
from hashlib import sha256
from itertools import islice
from typing import TypeVar

import pytest

from hashmarks.codemap import navigation_body_shape as shape
from hashmarks.python_ast_cache import parse_python_ast


class _GenericShape(shape._BodyShape):
    """Reference the original field walk even for common names and literals."""

    def value(self, value: object) -> object:
        if isinstance(value, ast.AST):
            return (
                type(value).__name__,
                tuple(
                    (name, self.field(value, name, child))
                    for name, child in ast.iter_fields(value)
                ),
            )
        if isinstance(value, list):
            return tuple(self.value(item) for item in value)
        return value


def _reference_observe(  # noqa: C901, PLR0911, PLR0912 - independent multi-pass control
    node: ast.FunctionDef | ast.AsyncFunctionDef, *, max_nodes: int = 512
) -> shape.BodySyntaxObservation:
    """Reconstruct both modes from independent scans of the admitted nodes."""
    body = shape._body_without_docstring(node)
    block = ast.Module(body=body, type_ignores=[])
    nodes = tuple(islice(ast.walk(block), max_nodes + 1))
    if len(nodes) > max_nodes:
        return shape.BodySyntaxObservation("node-limit", len(nodes), "node-limit")
    if not body or (len(body) == 1 and len(nodes) < 12):
        return shape.BodySyntaxObservation("trivial", len(nodes), "trivial")
    try:
        exact = sha256(ast.dump(block).encode("utf-8")).digest()
    except (RecursionError, ValueError):
        return shape.BodySyntaxObservation("syntax-limit", len(nodes), "syntax-limit")
    try:
        parameters = tuple(islice(shape._arguments(node), max_nodes + 1))
        if len(parameters) > max_nodes:
            return shape.BodySyntaxObservation(
                "observed", len(nodes), "parameter-limit", exact=exact
            )
        if len({arg.arg for arg in parameters}) != len(parameters) or any(
            isinstance(item, shape._UNSUPPORTED_BINDINGS) for item in nodes
        ):
            return shape.BodySyntaxObservation(
                "observed", len(nodes), "unsupported-scope", exact=exact
            )
        if sys.version_info >= (3, 14) and any(
            isinstance(item, ast.TemplateStr) for item in nodes
        ):
            return shape.BodySyntaxObservation(
                "observed", len(nodes), "unsupported-syntax", exact=exact
            )
        bindings = {
            parameter.arg: ("parameter", index)
            for index, parameter in enumerate(parameters)
        }
        local_index = 0
        for item in nodes:
            name = None
            if isinstance(item, ast.Name) and isinstance(
                item.ctx, (ast.Store, ast.Del)
            ):
                name = item.id
            elif isinstance(item, ast.ExceptHandler):
                name = item.name
            if name is not None and name not in bindings:
                bindings[name] = ("local-binding", local_index)
                local_index += 1
        literal_only = any(
            isinstance(
                item, (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)
            )
            for item in nodes
        )
        mode = (
            "literal-normalized"
            if literal_only
            else "identifier-and-literal-normalized"
        )
        normalized = _GenericShape(None if literal_only else bindings).value(block)
        literals = tuple(
            ast.dump(item) for item in nodes if isinstance(item, ast.Constant)
        )
        fields = [
            (type(item).__name__, getattr(item, field_name))
            for item in nodes
            if (field_name := shape._IDENTIFIER_FIELDS.get(type(item))) is not None
        ]
        return shape.BodySyntaxObservation(
            "observed",
            len(nodes),
            "observed",
            normalization=mode,
            exact=exact,
            shape=shape._digest((mode, normalized)),
            identifiers=shape._digest(fields),
            literals=shape._digest(literals),
        )
    except (RecursionError, ValueError):
        return shape.BodySyntaxObservation(
            "observed", len(nodes), "syntax-limit", exact=exact
        )


@pytest.mark.parametrize(
    "source",
    [
        "def f(x):\n    return x\n",
        "def f(a, b):\n    result = a - b\n    return result\n",
        "def f(items):\n    value = sum(items) + 10\n    return value * 2\n",
        "def f(callback, *args, **kw):\n    result = callback(*args, **kw)\n    return result\n",
        "async def f(callback):\n    try:\n        value = await callback()\n    except ValueError as error:\n        value = str(error)\n    return value\n",
        "def f(items):\n    values = [value * 2 for value in items]\n    return values\n",
        "def f(items):\n    values = {value: 2 for value in items}\n    return values\n",
        "def f(items):\n    values = {value + 1 for value in items}\n    return values\n",
        "def f(items):\n    values = any(value < 2 for value in items)\n    return values\n",
        "def f(items):\n    values = [lambda: item for item in items]\n    return values\n",
        "def f():\n    import math\n    return math.pi\n",
        "def f():\n    def nested():\n        return 2\n    return nested()\n",
        "def f(value):\n    match value:\n        case 1:\n            return value\n        case _:\n            return 0\n",
        "def f(a, a):\n    result = a + 1\n    return result\n",
        "def f():\n    result = 0xFFFF\n    return result\n",
        "def f(a, b):\n    del a\n    return b, None, False, ..., u'abc', b'bytes'\n",
        "def f(x):\n    raise RuntimeError('private message')\n",
        "def f(value):\n    try:\n        result = value + 1\n    except Exception as error:\n        result = str(error)\n    return result\n",
    ],
)
def test_one_pass_shape_facts_preserve_full_observation(source: str) -> None:
    node = parse_python_ast(source).body[0]
    assert isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    assert shape.observe_python_body(node) == _reference_observe(node)


_T = TypeVar("_T", bound=ast.AST)


class _CountedNodeList(list[_T]):
    passes: int = 0
    visits: int = 0

    def __iter__(self) -> Iterator[_T]:
        self.passes += 1
        for item in super().__iter__():
            self.visits += 1
            yield item


def test_body_limit_stops_inside_a_wide_expression_or_suite() -> None:
    original = parse_python_ast("def f(): pass\n").body[0]
    assert isinstance(original, ast.FunctionDef)
    node = copy(original)
    elements = _CountedNodeList[ast.expr](ast.Constant(value=i) for i in range(4096))
    node.body = [ast.Return(value=ast.List(elts=elements, ctx=ast.Load()))]
    limit = shape.BodySyntaxObservation("node-limit", 513, "node-limit")
    assert shape.observe_python_body(node) == limit
    # The module, return and list already occupy three slots.
    assert elements.visits == 510

    statements = _CountedNodeList[ast.stmt](ast.Pass() for _ in range(4096))
    node.body = statements
    assert shape.observe_python_body(node) == limit
    assert statements.visits == 0


def test_body_limit_preserves_exact_and_shape_keys_at_the_boundary() -> None:
    node = parse_python_ast(
        'def f(x):\n    "doc"\n    a = x + 1\n    return a, x\n'
    ).body[0]
    assert isinstance(node, ast.FunctionDef)
    observed = _reference_observe(node)
    assert observed.shape and observed.exact
    for bound in (observed.node_count - 1, observed.node_count):
        assert shape.observe_python_body(node, max_nodes=bound) == _reference_observe(
            node, max_nodes=bound
        )


@pytest.mark.parametrize(
    ("expression", "literal_only"),
    [("value + 1", False), ("[x + 1 for x in value]", True)],
)
def test_bounded_node_facts_are_collected_in_one_iteration(
    expression: str, literal_only: bool
) -> None:
    node = parse_python_ast(
        f"def f(value):\n    total = {expression}\n    return total * 2\n"
    ).body[0]
    assert isinstance(node, ast.FunctionDef)
    block = ast.Module(body=node.body, type_ignores=[])
    nodes = _CountedNodeList(ast.walk(block))
    facts = shape._collect_body_node_facts(tuple(node.args.args), nodes)
    assert nodes.passes == 1
    assert facts.has_comprehension is literal_only
    assert facts.bindings["value"] == ("parameter", 0)
    assert facts.bindings["total"] == ("local-binding", 0)
    assert len(facts.identifiers) > 0
    assert len(facts.literals) == 2
    assert not facts.unsupported_scope and not facts.unsupported_syntax
