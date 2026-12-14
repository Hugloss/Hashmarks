"""Bounded observations of exact and locally renamed Python body syntax.

These are inspection keys, never behavioral equivalence. Signatures, defaults,
annotations and decorators are outside the body. Free-name spelling and member
names are retained, but their bindings, runtime values and effects are unknown.
Comprehensions retain literal-only shapes without renaming their identifiers.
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


def _local_bindings(
    parameters: Sequence[ast.arg], nodes: Sequence[ast.AST]
) -> dict[str, tuple[str, int]]:
    # A store to a parameter must not collapse onto a new local at the same
    # ordinal. Unused trailing arguments also cannot shift local numbering.
    bindings = {
        parameter.arg: ("parameter", index)
        for index, parameter in enumerate(parameters)
    }
    local_index = 0
    for node in nodes:
        name = None
        if isinstance(node, ast.Name) and isinstance(node.ctx, (ast.Store, ast.Del)):
            name = node.id
        elif isinstance(node, ast.ExceptHandler):
            name = node.name
        if name is not None and name not in bindings:
            bindings[name] = ("local-binding", local_index)
            local_index += 1
    return bindings


def _digest(value: object) -> bytes:
    return sha256(repr(value).encode("utf-8")).digest()


def _identifiers(nodes: Sequence[ast.AST]) -> bytes:
    fields = [
        (type(node).__name__, getattr(node, field_name))
        for node in nodes
        if (field_name := _IDENTIFIER_FIELDS.get(type(node))) is not None
    ]
    return _digest(fields)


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
    if len({arg.arg for arg in parameters}) != len(parameters) or any(
        isinstance(item, _UNSUPPORTED_BINDINGS) for item in nodes
    ):
        return BodySyntaxObservation(
            "observed", len(nodes), "unsupported-scope", exact=exact
        )
    if sys.version_info >= (3, 14) and any(
        isinstance(item, ast.TemplateStr) for item in nodes
    ):
        # A template retains authored expression text alongside its AST.
        return BodySyntaxObservation(
            "observed", len(nodes), "unsupported-syntax", exact=exact
        )
    normalization = (
        "literal-normalized"
        if any(isinstance(item, _COMPREHENSIONS) for item in nodes)
        else "identifier-and-literal-normalized"
    )
    # Preserving every identifier avoids inferring comprehension binding
    # correspondence, including outer iterables, shadowing and assignment
    # expressions. The AST's written scope structure remains significant.
    bindings = (
        None
        if normalization == "literal-normalized"
        else _local_bindings(parameters, nodes)
    )
    shape = _BodyShape(bindings).value(block)
    literals = tuple(ast.dump(item) for item in nodes if isinstance(item, ast.Constant))
    return BodySyntaxObservation(
        "observed",
        len(nodes),
        "observed",
        normalization=normalization,
        exact=exact,
        shape=_digest((normalization, shape)),
        identifiers=_identifiers(nodes),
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
    preserve every identifier spelling and normalize only literals; no binding
    correspondence is inferred. Other unsupported binding syntax or a bounded
    signature can withhold shape evidence while exact body evidence remains.
    """
    if type(max_nodes) is not int or not 1 <= max_nodes <= _MAX_NODES:
        raise ValueError(f"max_nodes must be between 1 and {_MAX_NODES}")
    body = _body_without_docstring(node)
    block = ast.Module(body=body, type_ignores=[])
    nodes = tuple(islice(ast.walk(block), max_nodes + 1))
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
