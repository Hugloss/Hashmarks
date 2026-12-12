"""Snapshot-scoped method, initializer and local call evidence for Python.

All name and value qualification comes from PythonBindings. The bounded
snapshot cache retains only the projections needed by static call resolution.
"""

from __future__ import annotations

import ast
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from functools import cached_property, lru_cache
from types import MappingProxyType
from typing import TYPE_CHECKING, cast

from .model import symbol_occurrence_parts
from .python_bindings import PythonBindings
from .python_exports import (
    python_class_member_binding,
    python_class_node,
    python_reference_line,
    python_source_functions,
)
from .source_binding_contract import BindingObservationBound

if TYPE_CHECKING:
    from hashmarks.python_ast_cache import PythonAstSnapshot


@dataclass(frozen=True)
class PythonLocalCallBindings:
    method_descriptors: Mapping[ast.expr, str]
    nested_calls: Mapping[tuple[ast.AST, int, str], int]
    function_module_imports: Mapping[tuple[ast.AST, str], ast.alias]
    receiver_calls: frozenset[tuple[ast.AST, int, str]]
    class_member_writes: frozenset[tuple[ast.ClassDef, str | None]] | None
    imported_member_writes: frozenset[tuple[int, tuple[str, ...]]] | None
    initializer_member_writes: frozenset[tuple[ast.FunctionDef, str | None]] | None
    initializer_bases: Mapping[ast.FunctionDef, frozenset[ast.expr]]

    @cached_property
    def relative_write_levels(self) -> frozenset[int]:
        return frozenset(
            level for level, _ in self.imported_member_writes or () if level
        )

    def import_write_matches(self, level: int, path: tuple[str, ...]) -> bool:
        writes = self.imported_member_writes
        return writes is None or any(
            (level, path[:depth]) in writes for depth in range(1, len(path) + 1)
        )

    def class_member_may_be_changed(self, owner: ast.ClassDef, member: str) -> bool:
        writes = self.class_member_writes
        return writes is None or (owner, member) in writes or (owner, None) in writes

    def method_descriptor(
        self, declaration: ast.FunctionDef | ast.AsyncFunctionDef
    ) -> str | None:
        if len(declaration.decorator_list) != 1:
            return None
        return self.method_descriptors.get(declaration.decorator_list[0])

    def method_receiver(
        self, method: ast.FunctionDef | ast.AsyncFunctionDef, member: str, line: int
    ) -> str | None:
        if (method, line, member) not in self.receiver_calls:
            return None
        if not method.decorator_list:
            return "self"
        return {"classmethod": "cls", "staticmethod": "static", "property": "self"}.get(
            self.method_descriptor(method) or ""
        )


def _passes_instance(
    bindings: PythonBindings, method: ast.FunctionDef, argument: ast.expr
) -> bool:
    positional = method.args.posonlyargs or method.args.args
    value = bindings.resolve(argument, bindings.syntax.owners[argument])
    ref = value.symbolic
    return bool(
        positional
        and ref is not None
        and ref.root.node is positional[0]
        and not ref.properties
        and not value.conditions
    )


def _initializer_targets(
    bindings: PythonBindings,
    method: ast.FunctionDef,
    owner: ast.ClassDef,
    call: ast.Call,
    target: ast.expr,
) -> list[ast.expr]:
    scope = bindings.syntax.owners[call]
    if isinstance(target, ast.Call):
        if target.keywords or bindings.builtin_path(target.func) != ("super",):
            return []
        if not target.args or (
            len(target.args) == 2
            and bindings.resolve(target.args[0], scope).declaration is owner
            and _passes_instance(bindings, method, target.args[1])
        ):
            return owner.bases
        return []
    if not call.args or not _passes_instance(bindings, method, call.args[0]):
        return []
    # A direct base call does not delegate to all sibling initializers.
    receiver = bindings.resolve(target, scope)
    return [
        base
        for base in owner.bases
        if receiver.same_class_origin(
            bindings.resolve(base, bindings.syntax.owners[base])
        )
    ]


def _initializer_bases(
    bindings: PythonBindings,
) -> Mapping[ast.FunctionDef, frozenset[ast.expr]]:
    delegated: dict[ast.FunctionDef, set[ast.expr]] = {}
    for node in bindings.syntax.nodes:
        if not (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "__init__"
        ):
            continue
        method = bindings.syntax.owners[node].node
        if (
            not isinstance(method, ast.FunctionDef)
            or method.name != "__init__"
            or method.decorator_list
        ):
            continue
        owner = bindings.syntax.owners[method].node
        if isinstance(owner, ast.ClassDef):
            targets = _initializer_targets(
                bindings, method, owner, node, node.func.value
            )
            delegated.setdefault(method, set()).update(targets)
    return MappingProxyType({key: frozenset(value) for key, value in delegated.items()})


@lru_cache(maxsize=32)
def python_local_call_bindings(snapshot: PythonAstSnapshot) -> PythonLocalCallBindings:
    """Retain compact qualified call-site evidence for this exact source snapshot."""
    try:
        bindings = PythonBindings(snapshot.tree, snapshot.source.encode("utf-8"))
    except BindingObservationBound:
        return PythonLocalCallBindings(
            MappingProxyType({}),
            MappingProxyType({}),
            MappingProxyType({}),
            frozenset(),
            None,
            None,
            None,
            MappingProxyType({}),
        )
    descriptors: dict[ast.expr, str] = {}
    nested_calls: dict[tuple[ast.AST, int, str], int] = {}
    receiver_calls: set[tuple[ast.AST, int, str]] = set()
    for node in bindings.syntax.nodes:
        if (
            isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
            and len(node.decorator_list) == 1
        ):
            decorator = node.decorator_list[0]
            path = bindings.builtin_path(decorator)
            if path and path in {("classmethod",), ("staticmethod",), ("property",)}:
                descriptors[decorator] = path[0]
        elif (
            isinstance(node, ast.Call)
            and (receiver := bindings.qualified_receiver_call(node)) is not None
        ):
            receiver_calls.add(receiver)
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            declaration = bindings.direct_nested_declaration(node.func)
            if declaration is not None:
                scope = bindings.syntax.owners[node]
                nested_calls[
                    scope.node, python_reference_line(node.func), node.func.id
                ] = declaration.lineno
    return PythonLocalCallBindings(
        MappingProxyType(descriptors),
        MappingProxyType(nested_calls),
        MappingProxyType(
            {
                (scope.node, binding.name): cast(ast.alias, binding.node)
                for scope in bindings.syntax.function_scopes.values()
                for binding in scope.bindings.values()
                if isinstance(binding.imported, ast.Import)
                and bindings.syntax.lookup(binding.name, scope) is binding
            }
        ),
        frozenset(receiver_calls),
        frozenset(bindings.class_member_writes),
        bindings.imported_member_writes(),
        frozenset(bindings.initializer_member_writes),
        _initializer_bases(bindings),
    )


def python_import_member_changed(
    snapshot: PythonAstSnapshot | None,
    import_target: str,
    member: str,
    *,
    relative_package: Callable[[int], str] | None = None,
) -> bool:
    """Match a write to the imported member or a prefix, across import spellings."""
    if snapshot is None:
        return True
    bindings = python_local_call_bindings(snapshot)
    target = import_target.lstrip(".")
    level = len(import_target) - len(target)
    path = (*target.split("."), *member.split("."))
    if bindings.import_write_matches(level, path):
        return True
    if relative_package is None or level:
        return False
    for depth in bindings.relative_write_levels:
        package = relative_package(depth)
        if not package:
            return True
        prefix = tuple(package.split("."))
        if path[: len(prefix)] == prefix and bindings.import_write_matches(
            depth, path[len(prefix) :]
        ):
            return True
    return False


def python_direct_method(
    snapshot: PythonAstSnapshot | None, class_name: str, member: str
) -> tuple[ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef | None, bool]:
    """Qualify a declared member or report uncertainty before inheriting it."""
    owner = (
        python_class_node(snapshot.tree, class_name, require_unwrapped=True)
        if snapshot
        else None
    )
    if snapshot is None or owner is None:
        return None, True
    bindings = python_local_call_bindings(snapshot)
    if bindings.class_member_may_be_changed(owner, member):
        return None, True
    kind, declaration = python_class_member_binding(owner, member)
    if declaration is None:
        return None, kind != "unknown"
    if declaration.decorator_list and (
        isinstance(declaration, ast.ClassDef)
        or bindings.method_descriptor(declaration)
        not in {"staticmethod", "classmethod"}
    ):
        return None, True
    return declaration, False


def python_initializer_effect(
    snapshot: PythonAstSnapshot | None, class_name: str, member: str
) -> tuple[bool, tuple[ast.expr, ...]]:
    """Return an observed instance write and the base expressions that may contribute."""
    if snapshot is None:
        return True, ()
    owner = python_class_node(snapshot.tree, class_name, require_unwrapped=True)
    if owner is None:
        return True, ()
    kind, initializer = python_class_member_binding(owner, "__init__")
    if initializer is None:
        return False, tuple(owner.bases) if kind == "unknown" else ()
    bindings = python_local_call_bindings(snapshot)
    writes = bindings.initializer_member_writes
    if writes is None:
        return True, ()
    if not isinstance(initializer, ast.FunctionDef):
        return False, ()
    selected = bindings.initializer_bases.get(initializer, frozenset())
    return (
        (initializer, member) in writes or (initializer, None) in writes,
        tuple(base for base in owner.bases if base in selected),
    )


@dataclass(frozen=True)
class PythonMethodCall:
    receiver: str
    method: str
    class_qualname: str
    source_method: str

    @classmethod
    def from_source(cls, source_qualname: str, target: str) -> PythonMethodCall | None:
        parts = target.split(".")
        if (
            len(parts) != 2
            or parts[0] not in {"self", "cls"}
            or "." not in source_qualname
        ):
            return None
        class_qualname, source_method = source_qualname.rsplit(".", 1)
        return cls(
            receiver=parts[0],
            method=parts[1],
            class_qualname=class_qualname,
            source_method=source_method,
        )

    def receiver_method(
        self, class_node: ast.ClassDef
    ) -> ast.FunctionDef | ast.AsyncFunctionDef | None:
        name, line = symbol_occurrence_parts(self.source_method)
        methods = [
            node
            for node in class_node.body
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
            and node.name == name
            and (line is None or str(node.lineno) == line)
        ]
        if len(methods) != 1:
            return None
        method = methods[0]
        if python_class_member_binding(class_node, name)[1] is not method:
            return None
        positional = method.args.posonlyargs or method.args.args
        return method if positional and positional[0].arg == self.receiver else None


def python_nested_call_site(
    snapshot: PythonAstSnapshot, source: str, name: str, line: int
) -> tuple[str, int] | None:
    """Prove a direct bare call to a declaration in its own named function body."""
    parent, _ = symbol_occurrence_parts(source)
    definitions = snapshot.function_definitions_by_qualname
    if f"{parent}.{name}" not in definitions:
        return None
    callers = python_source_functions(definitions, source)
    if len(callers) != 1:
        return None
    start = python_local_call_bindings(snapshot).nested_calls.get(
        (callers[0], line, name)
    )
    return (source, start) if start is not None else None


def python_function_module_import(
    snapshot: PythonAstSnapshot, source: str, name: str, line: int
) -> ast.alias | None:
    """Observe a uniquely bound explicit module import in this function before the call."""
    callers = python_source_functions(snapshot.function_definitions_by_qualname, source)
    if len(callers) != 1 or not any(
        isinstance(node, ast.Import) for node in callers[0].body
    ):
        return None
    alias = python_local_call_bindings(snapshot).function_module_imports.get(
        (callers[0], name)
    )
    return (
        alias
        if alias is not None and (alias.end_lineno or alias.lineno) < line
        else None
    )
