"""Bounded observations of exact and locally renamed Python body syntax.

These are inspection keys, never behavioral equivalence. The enclosing function's
signature and decorators are outside the body. Free-name spelling and member
names are retained, but their bindings, runtime values and effects are unknown.
Comprehensions retain literal-only shapes without renaming AST identifiers.
Other unsupported binding syntax retains exact observations without manufacturing
a normalized shape. Callers must keep fingerprints private.
"""

from __future__ import annotations

import ast
import marshal
import sys
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field
from hashlib import sha256
from itertools import chain, islice
from types import EllipsisType
from typing import TypeAlias, cast

from hashmarks.python_ast_cache import iter_python_child_nodes

from .navigation_body_dump import _ENABLED as _POSITIONAL
from .navigation_body_dump import fallback_shape, try_body_dump
from .navigation_overlap_costs import operation
from .structural_locality_model import body_without_docstring

_MAX_NODES = 512
_MIN_SINGLE_STATEMENT_NODES = 12
_COMPREHENSIONS = (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)
_UNSUPPORTED_BINDINGS: tuple[type[ast.AST], ...] = (
    ast.FunctionDef,
    ast.AsyncFunctionDef,
    ast.ClassDef,
    ast.Lambda,
    ast.Global,
    ast.Nonlocal,
    ast.Import,
    ast.ImportFrom,
    ast.Match,
)
if sys.version_info >= (3, 12):
    _UNSUPPORTED_BINDINGS += (ast.TypeAlias,)
_IDENTIFIER_FIELDS = {
    ast.Name: "id",
    ast.Attribute: "attr",
    ast.keyword: "arg",
    ast.ExceptHandler: "name",
}
# Only exact native layouts with no fact role can skip observation.
_FACT_ROLES = (
    *_IDENTIFIER_FIELDS,
    ast.Constant,
    *_COMPREHENSIONS,
    *_UNSUPPORTED_BINDINGS,
)
if sys.version_info >= (3, 14):
    _FACT_ROLES += (ast.TemplateStr,)
_CHILD_ONLY = {
    cls: cls._fields
    for cls in vars(ast).values()
    if isinstance(cls, type)
    and issubclass(cls, ast.AST)
    and cls.__module__ == "ast"
    and not issubclass(cls, _FACT_ROLES)
}
_NORMALIZED_LITERAL_TYPES = (str, bytes, int, float, complex)
# Native normalized syntax contains ordered tuples and built-in scalar fields.
_ShapeValue: TypeAlias = (
    tuple["_ShapeValue", ...]
    | str
    | bytes
    | int
    | float
    | complex
    | EllipsisType
    | None
)


@dataclass(frozen=True)
class BodySyntaxObservation:
    """Immutable private keys; node_count is capped at the requested bound + 1."""

    state: str
    node_count: int
    shape_state: str
    normalization: str | None = None
    exact: bytes | None = field(default=None, repr=False)
    shape: bytes | None = field(default=None, repr=False)
    identifiers: bytes | None = field(default=None, repr=False)
    literals: bytes | None = field(default=None, repr=False)


def _arguments(node: ast.FunctionDef | ast.AsyncFunctionDef) -> Iterator[ast.arg]:
    arguments = node.args
    return chain(
        arguments.posonlyargs,
        arguments.args,
        (arguments.vararg,) if arguments.vararg else (),
        arguments.kwonlyargs,
        (arguments.kwarg,) if arguments.kwarg else (),
    )


@dataclass(slots=True)
class _BodyNodeFacts:
    """Ordered syntax facts from the same bounded walk that counts the body."""

    node_count: int = 0
    local_names: dict[str, None] = field(default_factory=dict)
    identifiers: list[tuple[str, object]] = field(default_factory=list)
    literals: list[ast.Constant] = field(default_factory=list)
    has_comprehension: bool = False
    unsupported_scope: bool = False
    unsupported_syntax: bool = False

    def enqueue(self, node: ast.AST, nodes: list[ast.AST], limit: int) -> None:
        """Observe one BFS entry and queue at most the first excess child."""
        if type(node) is ast.Name and node._fields == ("id", "ctx"):
            try:
                identifier, context = node.id, node.ctx
            except AttributeError:
                self._generic(node, nodes, limit)
                return
            self.identifiers.append(("Name", identifier))
            if isinstance(context, (ast.Store, ast.Del)):
                self.local_names[identifier] = None
            nodes.append(context)
        elif type(node) is ast.Constant and node._fields == ("value", "kind"):
            self.literals.append(node)
        elif type(node) is ast.Attribute and node._fields == ("value", "attr", "ctx"):
            try:
                attr, receiver, context = node.attr, node.value, node.ctx
            except AttributeError:
                self._generic(node, nodes, limit)
                return
            self.identifiers.append(("Attribute", attr))
            nodes.append(receiver)
            if len(nodes) <= limit:
                nodes.append(context)
        else:
            self._generic(node, nodes, limit)

    def _generic(self, node: ast.AST, nodes: list[ast.AST], limit: int) -> None:
        if node._fields is not _CHILD_ONLY.get(type(node)):
            self.observe(node)
        self._enqueue_children(node, nodes, limit)

    @staticmethod
    def _enqueue_children(node: ast.AST, nodes: list[ast.AST], limit: int) -> None:
        for child in iter_python_child_nodes(node):
            nodes.append(child)
            if len(nodes) > limit:
                break

    def observe(self, node: ast.AST) -> None:
        field_name = _IDENTIFIER_FIELDS.get(type(node))
        if field_name is not None:
            self.identifiers.append((type(node).__name__, getattr(node, field_name)))

        if isinstance(node, ast.Name):
            if isinstance(node.ctx, (ast.Store, ast.Del)):
                self.local_names[node.id] = None
        elif isinstance(node, ast.ExceptHandler):
            if node.name is not None:
                self.local_names[node.name] = None
        else:
            self.observe_literal_or_scope(node)

    def observe_literal_or_scope(self, node: ast.AST) -> None:
        if isinstance(node, ast.Constant):
            self.literals.append(node)
        elif isinstance(node, _COMPREHENSIONS):
            self.has_comprehension = True
        elif isinstance(node, _UNSUPPORTED_BINDINGS):
            self.unsupported_scope = True
        elif sys.version_info >= (3, 14) and isinstance(node, ast.TemplateStr):
            self.unsupported_syntax = True

    def bindings(self, parameters: Sequence[ast.arg]) -> dict[str, tuple[str, int]]:
        # A reassigned parameter keeps its position and consumes no local slot.
        result = {
            parameter.arg: ("parameter", index)
            for index, parameter in enumerate(parameters)
        }
        for name in self.local_names:
            if name not in result:
                result[name] = ("local-binding", len(result) - len(parameters))
        return result


def _bounded_body_facts(block: ast.Module, max_nodes: int) -> _BodyNodeFacts:
    """Collect facts in lexical BFS order, stopping at the first excess node."""
    facts = _BodyNodeFacts()
    nodes: list[ast.AST] = [block]
    for node in nodes:
        if not node._fields:
            continue
        facts.enqueue(node, nodes, max_nodes)
        if len(nodes) > max_nodes:
            return _BodyNodeFacts(node_count=len(nodes))
    facts.node_count = len(nodes)
    return facts


def _digest(value: object) -> bytes:
    return sha256(repr(value).encode("utf-8")).digest()


def _scalar_dump(value: object) -> str:
    return f"Constant(value={value!r})"


# Check the runtime's dump convention once per built-in scalar type. Retain
# only types, never repository literals or their serialized values.
_SCALAR_DUMP_TYPES = frozenset(
    type(sample)
    for sample in ("text", b"bytes", 1, 1.5, 1j, True, None, Ellipsis)
    if ast.dump(ast.Constant(value=sample)) == _scalar_dump(sample)
)


def _literal_dump(node: ast.Constant) -> str:
    """Preserve the private literal key without walking ordinary leaves twice."""
    if (
        type(node) is ast.Constant
        and node._fields == ("value", "kind")
        and node.kind is None
        and hasattr(node, "value")
        and type(node.value) in _SCALAR_DUMP_TYPES
    ):
        return _scalar_dump(node.value)
    return ast.dump(node)


@dataclass(frozen=True)
class _BodyShape:
    bindings: dict[str, tuple[str, int]] | None

    def field(self, node: ast.AST, name: str, value: object) -> object:
        if self.bindings is not None and (
            (name == "id" and isinstance(node, ast.Name))
            or (name == "name" and isinstance(node, ast.ExceptHandler))
        ):
            if isinstance(value, str) and value in self.bindings:
                return self.bindings[value]
            return ("free-name", value)
        if name == "value" and isinstance(node, ast.Constant):
            if type(value) in _NORMALIZED_LITERAL_TYPES:
                return ("scalar-literal", type(value).__name__)
            # Boolean control flags, None and Ellipsis have no variable spelling.
            return ("fixed-literal", type(value).__name__, value)
        return self.value(value)

    def value(self, value: object) -> object:
        # Keep the fallback traversal in this frame. A helper per AST node
        # consumes more stack and changes which bodies reach syntax-limit.
        if isinstance(value, ast.AST):
            if not value._fields:
                return fallback_shape(type(value).__name__, ())
            if (
                type(value) is ast.Name
                and value._fields == ("id", "ctx")
                and hasattr(value, "id")
                and hasattr(value, "ctx")
            ):
                return fallback_shape(
                    "Name",
                    (
                        ("id", self.field(value, "id", value.id)),
                        ("ctx", self.value(value.ctx)),
                    ),
                )
            if (
                type(value) is ast.Constant
                and value._fields == ("value", "kind")
                and hasattr(value, "value")
                and hasattr(value, "kind")
            ):
                return fallback_shape(
                    "Constant",
                    (
                        ("value", self.field(value, "value", value.value)),
                        ("kind", self.value(value.kind)),
                    ),
                )
            return fallback_shape(
                type(value).__name__,
                tuple(
                    (name, self.field(value, name, child))
                    for name, child in ast.iter_fields(value)
                ),
            )
        if isinstance(value, list):
            items = tuple(self.value(item) for item in value)
            return (None, *items) if _POSITIONAL else items
        return value


def _shape_inputs(
    node: ast.FunctionDef | ast.AsyncFunctionDef, facts: _BodyNodeFacts, max_nodes: int
) -> _BodyShape | str:
    try:
        parameters = tuple(islice(_arguments(node), max_nodes + 1))
        if len(parameters) > max_nodes:
            return "parameter-limit"
        if facts.unsupported_scope or len({arg.arg for arg in parameters}) != len(
            parameters
        ):
            return "unsupported-scope"
        if facts.unsupported_syntax:
            # A template retains authored expression text alongside its AST.
            return "unsupported-syntax"
        return _BodyShape(
            None if facts.has_comprehension else facts.bindings(parameters)
        )
    except (RecursionError, ValueError):
        # A shape input failure must still allow exact body observation.
        return "syntax-limit"


def _shape_observation(
    block: ast.Module,
    facts: _BodyNodeFacts,
    exact: bytes,
    inputs: _BodyShape | str,
    combined: object | None,
) -> BodySyntaxObservation:
    if isinstance(inputs, str):
        return BodySyntaxObservation("observed", facts.node_count, inputs, exact=exact)
    normalization = (
        "literal-normalized"
        if facts.has_comprehension
        else "identifier-and-literal-normalized"
    )
    # Preserving every identifier avoids inferring comprehension binding
    # correspondence, including outer iterables, shadowing and assignment
    # expressions. The AST's written scope structure remains significant.
    shape = inputs.value(block) if combined is None else combined
    literals = tuple(_literal_dump(item) for item in facts.literals)
    return BodySyntaxObservation(
        "observed",
        facts.node_count,
        "observed",
        normalization=normalization,
        exact=exact,
        # Only the private grouping key uses binary input. Version 2 encodes
        # repeated values by value, independent of object sharing in this tree.
        shape=sha256(
            marshal.dumps((normalization, cast(_ShapeValue, shape)), 2)
        ).digest(),
        identifiers=_digest(facts.identifiers),
        literals=_digest(literals),
    )


def observe_python_body(
    node: ast.FunctionDef | ast.AsyncFunctionDef, *, max_nodes: int = _MAX_NODES
) -> BodySyntaxObservation:
    """Observe an admitted AST without parsing, evaluating, copying or mutating it.

    Exact keys preserve the existing docstring-free ``ast.dump`` comparison.
    Two-statement bodies retain that eligibility. A one-statement body needs
    at least twelve body AST nodes, excluding trivial getters and placeholders.
    Shape keys rename parameters and simple function-local bindings consistently;
    ordered parameter positions, operators, control flow, call keyword names,
    member names and free-name spelling remain significant. Numeric/text literal
    values may differ; private difference keys let the consumer disclose that
    fact without returning values or hashes. Bodies containing comprehensions
    preserve every AST identifier and normalize only literals. No binding
    correspondence is inferred. Other unsupported binding syntax or a bounded
    signature can withhold shape evidence while exact body evidence remains.
    """
    if type(max_nodes) is not int or not 1 <= max_nodes <= _MAX_NODES:
        raise ValueError(f"max_nodes must be between 1 and {_MAX_NODES}")
    # Even removing one docstring leaves the enclosing module to count.
    if len(node.body) > max_nodes:
        return BodySyntaxObservation("node-limit", max_nodes + 1, "node-limit")
    with operation("body_facts"):
        body = body_without_docstring(node)
        block = ast.Module(body=body, type_ignores=[])
        facts = _bounded_body_facts(block, max_nodes)
        if facts.node_count > max_nodes:
            return BodySyntaxObservation("node-limit", facts.node_count, "node-limit")
        if not body or (
            len(body) == 1 and facts.node_count < _MIN_SINGLE_STATEMENT_NODES
        ):
            return BodySyntaxObservation("trivial", facts.node_count, "trivial")
        inputs = _shape_inputs(node, facts, max_nodes)
    try:
        with operation("body_render"):
            rendered = (
                try_body_dump(block, inputs.field)
                if isinstance(inputs, _BodyShape)
                else None
            )
        if rendered is None:
            with operation("body_fallback"):
                text, combined = ast.dump(block), None
        else:
            text, combined = rendered
        with operation("body_exact_hash"):
            exact = sha256(text.encode("utf-8")).digest()
            del rendered, text
    except (RecursionError, ValueError):
        return BodySyntaxObservation("syntax-limit", facts.node_count, "syntax-limit")
    try:
        with operation("body_shape"):
            return _shape_observation(block, facts, exact, inputs, combined)
    except (RecursionError, ValueError):
        # A shape-only bound cannot withdraw an already observed exact body.
        return BodySyntaxObservation(
            "observed", facts.node_count, "syntax-limit", exact=exact
        )
