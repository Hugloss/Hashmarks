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
import sys
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field
from hashlib import sha256
from itertools import chain, islice

from .structural_locality import _body_without_docstring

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
_NORMALIZED_LITERAL_TYPES = (str, bytes, int, float, complex)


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
    """Disposable bounded syntax facts shared by body-shape calculations."""

    bindings: dict[str, tuple[str, int]]
    identifiers: list[tuple[str, object]]
    literals: list[ast.Constant]
    has_comprehension: bool = False
    unsupported_scope: bool = False
    unsupported_syntax: bool = False

    def observe_literal_or_scope(self, node: ast.AST) -> None:
        if isinstance(node, ast.Constant):
            self.literals.append(node)
        elif isinstance(node, _COMPREHENSIONS):
            self.has_comprehension = True
        elif isinstance(node, _UNSUPPORTED_BINDINGS):
            self.unsupported_scope = True
        elif sys.version_info >= (3, 14) and isinstance(node, ast.TemplateStr):
            self.unsupported_syntax = True


def _collect_body_node_facts(
    parameters: Sequence[ast.arg], nodes: Sequence[ast.AST]
) -> _BodyNodeFacts:
    """Derive bindings, names, constants and exclusions in one node-list pass.

    The body tree is already bounded by observe_python_body. This collector
    does not walk another AST, interpret values, or retain any facts outside
    that single body observation.
    """
    facts = _BodyNodeFacts(
        bindings={
            parameter.arg: ("parameter", index)
            for index, parameter in enumerate(parameters)
        },
        identifiers=[],
        literals=[],
    )
    local_index = 0
    for node in nodes:
        if not node._fields:
            continue

        field_name = _IDENTIFIER_FIELDS.get(type(node))
        if field_name is not None:
            facts.identifiers.append((type(node).__name__, getattr(node, field_name)))

        if isinstance(node, ast.Name):
            name = node.id if isinstance(node.ctx, (ast.Store, ast.Del)) else None
        elif isinstance(node, ast.ExceptHandler):
            name = node.name
        else:
            facts.observe_literal_or_scope(node)
            continue
        if name is not None and name not in facts.bindings:
            facts.bindings[name] = ("local-binding", local_index)
            local_index += 1
    return facts


def _digest(value: object) -> bytes:
    return sha256(repr(value).encode("utf-8")).digest()


@dataclass(frozen=True)
class _BodyShape:
    bindings: dict[str, tuple[str, int]] | None

    def field(self, node: ast.AST, name: str, value: object) -> object:
        if self.bindings is not None and (
            (isinstance(node, ast.Name) and name == "id")
            or (isinstance(node, ast.ExceptHandler) and name == "name")
        ):
            if isinstance(value, str) and value in self.bindings:
                return self.bindings[value]
            return ("free-name", value)
        if isinstance(node, ast.Constant) and name == "value":
            if type(value) in _NORMALIZED_LITERAL_TYPES:
                return ("scalar-literal", type(value).__name__)
            # Boolean control flags, None and Ellipsis have no variable spelling.
            return ("fixed-literal", type(value).__name__, value)
        return self.value(value)

    def value(self, value: object) -> object:
        if isinstance(value, ast.AST):
            # Keep the generic ordered field representation. Only bypass the
            # iterators for complete, known layouts of these frequent leaves.
            if not value._fields:
                return type(value).__name__, ()
            if (
                type(value) is ast.Name
                and value._fields == ("id", "ctx")
                and hasattr(value, "id")
                and hasattr(value, "ctx")
            ):
                return "Name", (
                    ("id", self.field(value, "id", value.id)),
                    ("ctx", self.value(value.ctx)),
                )
            if (
                type(value) is ast.Constant
                and value._fields == ("value", "kind")
                and hasattr(value, "value")
                and hasattr(value, "kind")
            ):
                return "Constant", (
                    ("value", self.field(value, "value", value.value)),
                    ("kind", self.value(value.kind)),
                )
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


def _shape_observation(
    node: ast.FunctionDef | ast.AsyncFunctionDef,
    block: ast.Module,
    nodes: Sequence[ast.AST],
    exact: bytes,
    max_nodes: int,
) -> BodySyntaxObservation:
    parameters = tuple(islice(_arguments(node), max_nodes + 1))
    if len(parameters) > max_nodes:
        return BodySyntaxObservation(
            "observed", len(nodes), "parameter-limit", exact=exact
        )
    if len({arg.arg for arg in parameters}) != len(parameters):
        return BodySyntaxObservation(
            "observed", len(nodes), "unsupported-scope", exact=exact
        )
    facts = _collect_body_node_facts(parameters, nodes)
    if facts.unsupported_scope:
        return BodySyntaxObservation(
            "observed", len(nodes), "unsupported-scope", exact=exact
        )
    if facts.unsupported_syntax:
        # A template retains authored expression text alongside its AST.
        return BodySyntaxObservation(
            "observed", len(nodes), "unsupported-syntax", exact=exact
        )
    normalization = (
        "literal-normalized"
        if facts.has_comprehension
        else "identifier-and-literal-normalized"
    )
    # Preserving every identifier avoids inferring comprehension binding
    # correspondence, including outer iterables, shadowing and assignment
    # expressions. The AST's written scope structure remains significant.
    shape = _BodyShape(None if facts.has_comprehension else facts.bindings).value(block)
    literals = tuple(ast.dump(item) for item in facts.literals)
    return BodySyntaxObservation(
        "observed",
        len(nodes),
        "observed",
        normalization=normalization,
        exact=exact,
        shape=_digest((normalization, shape)),
        identifiers=_digest(facts.identifiers),
        literals=_digest(literals),
    )


def _bounded_body_nodes(block: ast.Module, max_nodes: int) -> list[ast.AST]:
    """Keep lexical BFS order without enqueuing a whole oversized sibling list."""
    nodes: list[ast.AST] = [block]
    for node in nodes:
        if not node._fields:
            continue
        for child in ast.iter_child_nodes(node):
            nodes.append(child)
            if len(nodes) > max_nodes:
                return nodes
    return nodes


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
    body = _body_without_docstring(node)
    block = ast.Module(body=body, type_ignores=[])
    nodes = _bounded_body_nodes(block, max_nodes)
    if len(nodes) > max_nodes:
        return BodySyntaxObservation("node-limit", len(nodes), "node-limit")
    if not body or (len(body) == 1 and len(nodes) < _MIN_SINGLE_STATEMENT_NODES):
        return BodySyntaxObservation("trivial", len(nodes), "trivial")
    try:
        exact = sha256(ast.dump(block).encode("utf-8")).digest()
    except (RecursionError, ValueError):
        # Deep trees and oversized decimal representations are bounded evidence,
        # not parser or source failure. Do not retain source-bearing exceptions.
        return BodySyntaxObservation("syntax-limit", len(nodes), "syntax-limit")
    try:
        return _shape_observation(node, block, nodes, exact, max_nodes)
    except (RecursionError, ValueError):
        # A shape-only bound cannot withdraw an already observed exact body.
        return BodySyntaxObservation(
            "observed", len(nodes), "syntax-limit", exact=exact
        )
