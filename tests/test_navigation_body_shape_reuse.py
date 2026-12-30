"""Independent multi-pass controls for one-pass Python body-shape fact extraction."""

from __future__ import annotations

import ast
import marshal
import sys
from collections.abc import Iterator
from copy import copy, deepcopy
from dataclasses import replace
from hashlib import sha256
from itertools import islice
from typing import TypeVar, cast
from unittest.mock import patch

import pytest

from hashmarks.codemap import navigation_body_dump as renderer
from hashmarks.codemap import navigation_body_shape as shape
from hashmarks.python_ast_cache import iter_python_child_nodes, parse_python_ast


class _GenericShape(shape._BodyShape):
    """Reference the original field walk even for common names and literals."""

    positional = renderer._ENABLED

    def value(self, value: object) -> object:
        if isinstance(value, ast.AST):
            kind = type(value).__name__
            pairs = tuple(
                (name, self.field(value, name, child))
                for name, child in ast.iter_fields(value)
            )
            if not self.positional:
                return kind, pairs
            native = getattr(ast, kind, None)
            if native is not None and tuple(k for k, _ in pairs) == native._fields:
                return (kind, *(v for _, v in pairs))
            return False, kind, pairs
        if isinstance(value, list):
            items = tuple(self.value(item) for item in value)
            return (None, *items) if self.positional else items
        return value


class _NamedShape(_GenericShape):
    positional = False


def _body_without_docstring(
    node: ast.FunctionDef | ast.AsyncFunctionDef,
) -> list[ast.stmt]:
    """Independent docstring-exclusion control for the reference observer."""
    if (
        node.body
        and isinstance(node.body[0], ast.Expr)
        and isinstance(node.body[0].value, ast.Constant)
        and isinstance(node.body[0].value.value, str)
    ):
        return node.body[1:]
    return node.body


def _reference_observe(  # noqa: C901, PLR0911, PLR0912 - independent multi-pass control
    node: ast.FunctionDef | ast.AsyncFunctionDef,
    *,
    max_nodes: int = 512,
    text_key: bool = False,
) -> shape.BodySyntaxObservation:
    """Reconstruct both modes from independent scans of the admitted nodes."""
    body = _body_without_docstring(node)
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
        walker = _NamedShape if text_key else _GenericShape
        normalized = walker(None if literal_only else bindings).value(block)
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
            shape=sha256(
                repr((mode, normalized)).encode("utf-8")
                if text_key
                else marshal.dumps((mode, cast(shape._ShapeValue, normalized)), 2)
            ).digest(),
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
        "def f(a, b):\n    a = b\n    c = a\n    c = b\n    d = c\n    return a, c, d\n",
        "def f(x):\n    first = x\n    return [first + 1 for first in x]\n",
        "def f(x):\n    raise RuntimeError('private message')\n",
        "def f(value):\n    try:\n        result = value + 1\n    except Exception as error:\n        result = str(error)\n    return result\n",
    ],
)
def test_one_pass_shape_facts_preserve_full_observation(source: str) -> None:
    node = parse_python_ast(source).body[0]
    assert isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    assert shape.observe_python_body(node) == _reference_observe(node)


def test_plain_literals_need_only_the_exact_body_dump() -> None:
    node = parse_python_ast(
        r"""def f():
    values = (True, 1, 1.0, False, 0, None, ..., 2j, 1e999, 0xff)
    return values, "a'\n\x00☃", b'\xff', "", 1, f"prefix {values!r}"
"""
    ).body[0]
    assert isinstance(node, ast.FunctionDef)
    expected = _reference_observe(node)
    assert expected.exact and expected.shape and expected.literals
    with (
        patch.object(shape, "try_body_dump", wraps=shape.try_body_dump) as render,
        patch.object(ast, "dump", wraps=ast.dump) as dump,
    ):
        assert shape.observe_python_body(node) == expected
    render.assert_called_once()
    assert isinstance(render.call_args.args[0], ast.Module)
    assert [type(call.args[0]) for call in dump.call_args_list] == (
        [] if renderer._ENABLED else [ast.Module]
    )


def test_tagged_and_nonstandard_constants_keep_native_serialization() -> None:
    class CustomConstant(ast.Constant):
        pass

    class CustomText(str):
        pass

    nodes = (
        ast.Constant(value="text", kind="u"),
        CustomConstant(value=1),
        ast.Constant(value=CustomText("text")),
    )
    expected = [ast.dump(node) for node in nodes]
    with patch.object(ast, "dump", wraps=ast.dump) as dump:
        assert [shape._literal_dump(node) for node in nodes] == expected
    assert [call.args[0] for call in dump.call_args_list] == list(nodes)


def test_unqualified_scalar_format_falls_back_to_native_dump(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(shape, "_SCALAR_DUMP_TYPES", frozenset())
    node = parse_python_ast("def f():\n    a = 1\n    return a, 'text'\n").body[0]
    assert isinstance(node, ast.FunctionDef)
    expected = _reference_observe(node)
    with patch.object(ast, "dump", wraps=ast.dump) as dump:
        assert shape.observe_python_body(node) == expected
    assert [type(call.args[0]) for call in dump.call_args_list] == [
        *([] if renderer._ENABLED else [ast.Module]),
        ast.Constant,
        ast.Constant,
    ]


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
def test_bounded_node_facts_are_collected_during_the_breadth_first_walk(
    expression: str, literal_only: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    node = parse_python_ast(
        f"def f(value):\n    total = {expression}\n    return total * 2\n"
    ).body[0]
    assert isinstance(node, ast.FunctionDef)
    block = ast.Module(body=node.body, type_ignores=[])
    expected = list(ast.walk(block))
    observed: list[ast.AST] = []
    enqueue = shape._BodyNodeFacts.enqueue

    def record(
        facts: shape._BodyNodeFacts, item: ast.AST, nodes: list[ast.AST], limit: int
    ) -> None:
        observed.append(item)
        enqueue(facts, item, nodes, limit)
        assert nodes == expected[: len(nodes)]
        if isinstance(item, ast.Constant):
            assert facts.literals[-1] is item
        if isinstance(item, ast.Name):
            assert facts.identifiers[-1] == ("Name", item.id)

    def children(item: ast.AST) -> Iterator[ast.AST]:
        # A separate pass over an already counted node list would be too late.
        assert observed[-1] is item
        return iter_python_child_nodes(item)

    monkeypatch.setattr(shape._BodyNodeFacts, "enqueue", record)
    monkeypatch.setattr(shape, "iter_python_child_nodes", children)
    facts = shape._bounded_body_facts(block, 512)
    assert facts.node_count == len(expected)
    assert observed == [item for item in expected if item._fields]
    assert facts.has_comprehension is literal_only
    bindings = facts.bindings(node.args.args)
    assert bindings["value"] == ("parameter", 0)
    assert bindings["total"] == ("local-binding", 0)
    assert len(facts.identifiers) > 0
    assert len(facts.literals) == 2
    assert not facts.unsupported_scope and not facts.unsupported_syntax


def test_excess_node_discards_partial_binding_and_literal_facts() -> None:
    tree = parse_python_ast("x = 1\ny = x + 2\n")
    limit = len(list(ast.walk(tree))) - 1
    facts = shape._bounded_body_facts(tree, limit)
    assert facts == shape._BodyNodeFacts(node_count=limit + 1)


def test_body_limit_stops_inside_call_before_reading_keywords() -> None:
    original = parse_python_ast("def f(): pass\n").body[0]
    assert isinstance(original, ast.FunctionDef)
    node = copy(original)
    args = _CountedNodeList[ast.expr](ast.Constant(value=i) for i in range(4096))
    keywords = _CountedNodeList([ast.keyword(arg="k", value=ast.Constant(value=1))])
    call = ast.Call(func=ast.Name(id="f", ctx=ast.Load()), args=args, keywords=keywords)
    node.body = [ast.Return(value=call)]
    assert shape.observe_python_body(node) == shape.BodySyntaxObservation(
        "node-limit", 513, "node-limit"
    )
    # Module, return, call and callee precede the arguments in BFS order.
    assert args.visits == 509
    assert keywords.visits == 0


def test_common_expression_children_keep_parser_order_and_contexts() -> None:
    tree = parse_python_ast(
        "result = obj.method(1, *args, key=other.value, **kwargs)\ndel result\n"
    )
    for node in ast.walk(tree):
        assert list(iter_python_child_nodes(node)) == list(ast.iter_child_nodes(node))


def test_repeated_and_late_bindings_match_the_reference_at_every_limit() -> None:
    node = parse_python_ast(
        "def f(x, /, *args, flag=True, **kwargs):\n"
        "    a = obj.send(x, *args, key=flag, **kwargs)\n"
        "    x = a\n"
        "    try:\n"
        "        a = b = x\n"
        "    except LookupError as err:\n"
        "        b = err\n"
        "    return a, b, x, flag\n"
    ).body[0]
    assert isinstance(node, ast.FunctionDef)
    for bound in range(1, _reference_observe(node).node_count + 2):
        assert shape.observe_python_body(node, max_nodes=bound) == _reference_observe(
            node, max_nodes=bound
        )


def test_private_shape_partitions_agree_with_original_text_keys() -> None:
    sources = [
        "def f(x):\n    a = x + 1\n    return a\n",
        "def g(α):\n    β = α + 42\n    return β\n",
        "def f(x):\n    a = x + 1.0\n    return a\n",
        "def f(x):\n    a = x + True\n    return a\n",
        "def f(x):\n    a = x + 'λ'\n    return a\n",
        "def f(x):\n    a = x + b'v'\n    return a\n",
        "def f(x):\n    a = [i + 1 for i in x]\n    return a\n",
        "def f(x):\n    a = [i + 2 for i in x]\n    return a\n",
        "def f(x):\n    a = [j + 1 for j in x]\n    return a\n",
        "def f(x):\n    a = café(x)\n    return café(a)\n",
        "def f(x):\n    a = cafe(x)\n    return cafe(a)\n",
    ]
    text: dict[bytes, list[int]] = {}
    binary: dict[bytes, list[int]] = {}
    for i, source in enumerate(sources):
        node = parse_python_ast(source).body[0]
        assert isinstance(node, ast.FunctionDef)
        old = _reference_observe(node, text_key=True)
        actual = shape.observe_python_body(node)
        assert old.shape is not None and actual.shape is not None
        assert replace(actual, shape=old.shape) == old
        text.setdefault(old.shape, []).append(i)
        binary.setdefault(actual.shape, []).append(i)
    assert (
        list(binary.values())
        == list(text.values())
        == [[0, 1], [2], [3], [4], [5], [6, 7], [8], [9], [10]]
    )


def test_private_shape_is_independent_of_equal_string_sharing() -> None:
    fn = parse_python_ast(
        "def f(x):\n    value = café(x)\n    return café(value)\n"
    ).body[0]
    assert isinstance(fn, ast.FunctionDef)
    fn = deepcopy(fn)
    first, second = [
        n for n in ast.walk(fn) if isinstance(n, ast.Name) and n.id == "café"
    ]
    second.id = first.id
    shared = shape.observe_python_body(fn)
    second.id = first.id.encode().decode()
    assert second.id == first.id and second.id is not first.id
    assert shared.shape is not None and shape.observe_python_body(fn) == shared


@pytest.mark.parametrize("size", [512, 513])
def test_shape_encoding_preserves_node_budget(size: int) -> None:
    fn = parse_python_ast("def f(): pass").body[0]
    assert isinstance(fn, ast.FunctionDef)
    fn = deepcopy(fn)
    args: list[ast.expr] = [ast.Constant(value=i) for i in range(size - 5)]
    fn.body = [
        ast.Return(
            value=ast.Call(
                func=ast.Name(id="f", ctx=ast.Load()), args=args, keywords=[]
            )
        )
    ]
    old = _reference_observe(fn, text_key=True)
    actual = shape.observe_python_body(fn)
    assert actual.node_count == size
    assert (actual.shape is not None) == (old.shape is not None) == (size == 512)
    assert replace(actual, shape=old.shape) == old


@pytest.mark.parametrize(
    "source",
    [
        "return",
        "result = f()\nreturn obj.run(*args, **kw)",
        "items = ([], {}, (), {**other})\nreturn items",
        "a = None\nb = ...\nc = 1e999\nd = 1j\ne = u'á'\nf = b'\\xff'",
        "def local(a, *, b):\n    return a, b",
        "try:\n    obj.attr = x\nexcept Exception:\n    raise",
    ],
)
def test_complete_native_body_text_is_exact(source: str) -> None:
    block = parse_python_ast(source)
    expected = ast.dump(block).encode()
    rendered = shape.try_body_dump(block, shape._BodyShape(None).field)
    if renderer._ENABLED:
        assert rendered is not None and rendered[0].encode() == expected
    else:
        assert rendered is None


def test_required_none_and_deep_syntax_use_native_whole_block() -> None:
    for source in (
        "def f(x):\n    y = 1\n    match x:\n        case None: return y",
        "def f(x):\n    y = x" + "()" * 80 + "\n    return y",
    ):
        node = parse_python_ast(source).body[0]
        assert isinstance(node, ast.FunctionDef)
        expected = _reference_observe(node)
        with patch.object(ast, "dump", wraps=ast.dump) as dump:
            assert shape.observe_python_body(node) == expected
        dump.assert_called_once()
        assert isinstance(dump.call_args.args[0], ast.Module)


def test_uncertain_syntax_declines_the_entire_block() -> None:
    class CustomName(ast.Name):
        pass

    original = ast.Name(id="x", ctx=ast.Load())
    partial = copy(original)
    delattr(partial, "id")
    reordered = copy(original)
    vars(reordered)["_fields"] = ("ctx", "id")
    for item in (partial, reordered, CustomName(id="x", ctx=ast.Load())):
        block = ast.Module(body=[ast.Pass(), ast.Expr(value=item)], type_ignores=[])
        assert shape.try_body_dump(block, shape._BodyShape(None).field) is None


@pytest.mark.skipif(not renderer._ENABLED, reason="fast path needs CPython 3.14")
def test_qualified_shape_walk_avoids_field_iterators(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    node = parse_python_ast(
        "def f(items):\n"
        "    total = obj.run(items, key=items[0]) + 1\n"
        "    try:\n"
        "        return str(total)\n"
        "    except ValueError as error:\n"
        "        return str(error)\n"
    ).body[0]
    assert isinstance(node, ast.FunctionDef)
    assert shape.observe_python_body(node) == _reference_observe(node)
    block = ast.Module(body=node.body, type_ignores=[])
    facts = shape._bounded_body_facts(block, 512)
    bindings = facts.bindings(tuple(shape._arguments(node)))
    expected = _GenericShape(bindings).value(block)

    def refuse(_node: ast.AST) -> Iterator[tuple[str, object]]:
        raise AssertionError("qualified walk must not rediscover fields")

    monkeypatch.setattr(ast, "iter_fields", refuse)
    rendered = shape.try_body_dump(block, shape._BodyShape(bindings).field)
    assert rendered is not None and rendered[1] == expected


def test_shape_walk_falls_back_when_renderer_declines() -> None:
    node = parse_python_ast(
        "def f(items):\n    return obj.run(items, key=items[0]) + 1\n"
    ).body[0]
    assert isinstance(node, ast.FunctionDef)
    expected = _reference_observe(node)
    with patch.object(shape, "try_body_dump", return_value=None):
        assert shape.observe_python_body(node) == expected


def test_shape_walk_preserves_custom_node_layouts() -> None:
    class CustomName(ast.Name):
        pass

    node = deepcopy(
        parse_python_ast("def f():\n    value = x + 1\n    return value\n").body[0]
    )
    assert isinstance(node, ast.FunctionDef)
    for item in ast.walk(node):
        if isinstance(item, ast.Name) and item.id == "x":
            item.__class__ = CustomName
            break
    else:  # pragma: no cover - fixture shape is fixed
        raise AssertionError("fixture has no x")
    assert shape.observe_python_body(node) == _reference_observe(node)


@pytest.mark.parametrize("size", [512, 513])
def test_exact_rendering_stays_after_the_body_bound(size: int) -> None:
    node = copy(parse_python_ast("def f(): pass").body[0])
    assert isinstance(node, ast.FunctionDef)
    args: list[ast.expr] = [ast.Constant(value=i) for i in range(size - 5)]
    node.body = [
        ast.Return(
            value=ast.Call(
                func=ast.Name(id="f", ctx=ast.Load()), args=args, keywords=[]
            )
        )
    ]
    expected = _reference_observe(node)
    with patch.object(shape, "try_body_dump", wraps=shape.try_body_dump) as render:
        result = shape.observe_python_body(node)
    assert result == expected and result.node_count == size
    assert render.call_count == int(size == 512)


@pytest.mark.parametrize("depth", [200, 220, 240])
def test_deep_fallback_preserves_generic_recursion_budget(depth: int) -> None:
    expr = "f(" * 60 + "a" + "()" * depth + ")" * 60
    node = parse_python_ast(f"def run(a):\n    b = {expr}\n    return b\n").body[0]
    assert isinstance(node, ast.FunctionDef)
    assert (
        shape.try_body_dump(
            ast.Module(body=node.body, type_ignores=[]), shape._BodyShape(None).field
        )
        is None
    )
    expected = _reference_observe(node)
    assert expected.exact is not None
    assert shape.observe_python_body(node) == expected


def test_shape_qualification_is_local_to_each_body() -> None:
    node = parse_python_ast(
        "def f(items, api):\n"
        "    try:\n"
        "        result = [api.fetch(*args, key=x) for x in items]\n"
        "    except LookupError as exc:\n"
        "        result = api.handle(exc)\n"
        "    return result\n"
    ).body[0]
    assert isinstance(node, ast.FunctionDef)
    expected = _reference_observe(node)
    assert expected.normalization == "literal-normalized"
    original = shape._BodyShape.value
    blocks = []

    def record(walker: shape._BodyShape, value: object) -> object:
        if isinstance(value, ast.Module):
            blocks.append(value)
        return original(walker, value)

    with patch.object(shape._BodyShape, "value", record):
        assert shape.observe_python_body(node) == expected
        with patch.object(shape, "try_body_dump", return_value=None):
            assert shape.observe_python_body(node) == expected
        assert shape.observe_python_body(node) == expected
    # Only the forced fallback may run a second whole-block traversal on 3.14.
    assert len(blocks) == (1 if renderer._ENABLED else 3)


@pytest.mark.skipif(
    not renderer._ENABLED, reason="combined traversal needs CPython 3.14"
)
@pytest.mark.parametrize(
    "source",
    [
        "def f(x):\n    a = x + 1\n    return a",
        "def f(α):\n    β = α + 42\n    return β",
        "def f(obj):\n    obj.child.x = obj.run()\n    del obj.child.y\n    return obj.x",
        "def f(items):\n    a = [i.label for i in items]\n    return a",
        "def f(x):\n    try:\n        return x(**{})\n    except ValueError as exc:\n        raise exc",
        "def f(x):\n    try:\n        return {**x}\n    except:\n        return",
        "def f():\n    x = None\n    return x, [], {}, (), u'tag', b'bytes'",
    ],
)
def test_combined_output_preserves_omissions_and_order(source: str) -> None:
    node = parse_python_ast(source).body[0]
    assert isinstance(node, ast.FunctionDef)
    block = ast.Module(body=node.body, type_ignores=[])
    facts = shape._bounded_body_facts(block, 512)
    bindings = (
        None
        if facts.has_comprehension
        else facts.bindings(tuple(shape._arguments(node)))
    )
    pair = shape.try_body_dump(block, shape._BodyShape(bindings).field)
    assert pair == (ast.dump(block), _GenericShape(bindings).value(block))
    assert shape.observe_python_body(node) == _reference_observe(node)


def test_combined_walk_discards_partial_output_before_fallback() -> None:
    node = parse_python_ast("def f(x):\n    a = x + 123\n    return a").body[0]
    assert isinstance(node, ast.FunctionDef)
    expected = _reference_observe(node)
    with patch.object(shape._BodyShape, "field", side_effect=ValueError):
        observed = shape.observe_python_body(node)
    assert observed.exact == expected.exact and observed.exact is not None
    assert observed.shape is None and observed.shape_state == "syntax-limit"


@pytest.mark.skipif(not renderer._ENABLED, reason="positional shape needs CPython 3.14")
def test_flat_shapes_keep_domains_and_uncertain_fields_distinct() -> None:
    walker = shape._BodyShape({})
    assert walker.value(ast.Load()) == ("Load",)
    assert walker.value(["Load"]) != walker.value(ast.Load())
    assert walker.value(["free-name", "x"]) != walker.field(
        ast.Name(id="x", ctx=ast.Load()), "id", "x"
    )
    assert renderer.fallback_shape("Name", (("id", "x"),)) != renderer.fallback_shape(
        "Name", (("ctx", "x"),)
    )
    assert renderer.fallback_shape("free-name", ()) != ("free-name", ())


@pytest.mark.parametrize(
    "expr", ["a.x(**kw)", "f()", "[x for x in a]", "None", "{**a}"]
)
def test_flat_and_forced_generic_keys_agree(expr: str) -> None:
    node = parse_python_ast(f"def f(a, kw):\n    x = {expr}\n    return x").body[0]
    assert isinstance(node, ast.FunctionDef)
    observed = shape.observe_python_body(node)
    assert observed.shape is not None
    with patch.object(shape, "try_body_dump", return_value=None):
        assert shape.observe_python_body(node) == observed


@pytest.mark.parametrize("size", [512, 513, 514])
def test_attribute_children_stop_at_first_excess(size: int) -> None:
    # Module + Expr + Tuple + its context + Attribute + receiver + context.
    attr = ast.Attribute(value=ast.Constant(value=1), attr="field", ctx=ast.Load())
    items: list[ast.expr] = [ast.Constant(value=i) for i in range(size - 7)]
    items.append(attr)
    tree = ast.Module(
        body=[ast.Expr(value=ast.Tuple(elts=items, ctx=ast.Load()))], type_ignores=[]
    )
    assert len(list(ast.walk(tree))) == size
    facts = shape._bounded_body_facts(tree, 512)
    if size > 512:
        assert facts == shape._BodyNodeFacts(node_count=513)
    else:
        assert facts.node_count == size and facts.identifiers == [
            ("Attribute", "field")
        ]


def test_fact_dispatch_preserves_partial_changed_and_subclass_layouts() -> None:
    class DerivedName(ast.Name):
        pass

    tree = parse_python_ast("obj.field = 1\ndel obj.field\n")
    attrs = [n for n in ast.walk(tree) if isinstance(n, ast.Attribute)]
    del attrs[0].ctx
    attrs[1].value = DerivedName(id="removed", ctx=ast.Del())
    literal = next(n for n in ast.walk(tree) if isinstance(n, ast.Constant))
    object.__setattr__(literal, "_fields", ("value", "extra"))
    object.__setattr__(literal, "extra", ast.Name(id="added", ctx=ast.Store()))
    facts = shape._bounded_body_facts(tree, 512)
    assert facts.node_count == len(list(ast.walk(tree)))
    assert facts.literals == [literal]
    assert list(facts.local_names) == ["added", "removed"]
    assert facts.identifiers == [
        ("Attribute", "field"),
        ("Attribute", "field"),
        ("Name", "obj"),
        ("Name", "added"),
    ]


@pytest.mark.skipif(
    not renderer._ENABLED, reason="fragment rendering needs CPython 3.14"
)
def test_late_decline_discards_fragments_and_restarts_at_observer() -> None:
    node = parse_python_ast(
        "def f(α):\n    xs = obj.run([α, [], inner('a\\nb', key=α.x)], **kw)\n"
        "    return outer(xs, last)"
    ).body[0]
    assert isinstance(node, ast.FunctionDef)
    block = ast.Module(body=node.body, type_ignores=[])
    field = shape._BodyShape(None).field
    pair = renderer.try_body_dump(block, field)
    assert pair == (ast.dump(block), _GenericShape(None).value(block))
    expected = _reference_observe(node)
    seen: list[object] = []

    def decline(item: ast.AST, name: str, value: object) -> object:
        seen.append(value)
        if value == "last":
            raise ValueError
        return field(item, name, value)

    assert renderer.try_body_dump(block, decline) is None
    assert seen[-1] == "last" and "α" in seen
    assert renderer.try_body_dump(block, field) == pair

    native = ast.dump
    callers: list[str] = []

    def dump(item: ast.AST) -> str:
        if isinstance(item, ast.Module):
            callers.append(sys._getframe(1).f_code.co_name)
        return native(item)

    with (
        patch.object(ast, "dump", dump),
        patch.object(shape._BodyShape, "field", staticmethod(decline)),
    ):
        result = shape.observe_python_body(node)
    assert callers == ["observe_python_body"]
    assert result.exact == expected.exact and result.exact is not None
    assert result.shape is None and result.shape_state == "syntax-limit"


@pytest.mark.parametrize("local", ["result", "renamed"])
def test_name_and_attribute_contexts_preserve_exact_and_normalized_keys(
    local: str,
) -> None:
    node = parse_python_ast(
        f"def f(obj):\n    {local} = obj.child.value\n"
        f"    obj.child.value = {local}\n    del obj.child.value, {local}"
    ).body[0]
    assert isinstance(node, ast.FunctionDef)
    block = ast.Module(body=node.body, type_ignores=[])
    bindings = {"obj": ("parameter", 0), local: ("local-binding", 0)}
    pair = renderer.try_body_dump(block, shape._BodyShape(bindings).field)
    if renderer._ENABLED:
        assert pair == (ast.dump(block), _GenericShape(bindings).value(block))
    else:
        assert pair is None
    expected = _reference_observe(node)
    assert shape.observe_python_body(node) == expected
    with patch.object(shape, "try_body_dump", return_value=None):
        assert shape.observe_python_body(node) == expected


@pytest.mark.parametrize("target", ["obj", "obj.child.value"])
def test_late_nonstandard_context_declines_whole_body(target: str) -> None:
    class UnknownContext(ast.expr_context):
        pass

    class DerivedDel(ast.Del):
        pass

    node = deepcopy(
        parse_python_ast(f"def f(obj):\n    x = obj.child\n    del {target}").body[0]
    )
    assert isinstance(node, ast.FunctionDef)
    statement = node.body[-1]
    assert isinstance(statement, ast.Delete)
    item = statement.targets[0]
    assert isinstance(item, (ast.Name, ast.Attribute))
    block = ast.Module(body=node.body, type_ignores=[])
    original = item.ctx
    changed = ast.Del()
    vars(changed)["_fields"] = ("extra",)
    vars(changed)["extra"] = ast.Load()
    for context in (changed, DerivedDel(), UnknownContext()):
        item.ctx = context
        assert renderer.try_body_dump(block, shape._BodyShape(None).field) is None
        assert shape.observe_python_body(node) == _reference_observe(node)
    item.ctx = original
    assert shape.observe_python_body(node) == _reference_observe(node)
