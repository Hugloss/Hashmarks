"""Snapshot-scoped method, initializer and local call evidence for Python.

All name and value qualification comes from PythonBindings. The bounded
snapshot cache retains only the projections needed by static call resolution.
"""

from __future__ import annotations

import ast
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from functools import cached_property, lru_cache
from itertools import islice
from types import MappingProxyType
from typing import TYPE_CHECKING, cast
from weakref import ReferenceType, ref

from . import python_binding_scope
from .model import symbol_occurrence_parts
from .python_bindings import PythonBindings
from .python_exports import (
    PythonExportBinding,
    python_class_member_binding,
    python_class_node,
    python_import_target,
    python_reference_line,
    python_source_functions,
)
from .source_binding_contract import BindingObservationBound

if TYPE_CHECKING:
    from hashmarks.python_ast_cache import PythonAstSnapshot


# Keys are scoped to one admitted source and grammar. Each definition starts
# on its own line. Bases on the same line need the UTF-8 start column too.
_Position = tuple[int, int]


def _position(node: ast.AST) -> _Position:
    assert isinstance(node, (ast.stmt, ast.expr, ast.alias))
    return node.lineno, node.col_offset


@dataclass(frozen=True)
class PythonLocalCallBindings:
    method_descriptors: Mapping[int, str]
    nested_calls: Mapping[tuple[_Position, int, str], int]
    function_module_imports: Mapping[tuple[_Position, str], _Position]
    function_from_imports: Mapping[tuple[_Position, str], tuple[str, int]]
    receiver_calls: frozenset[tuple[_Position, int, str]]
    class_member_writes: frozenset[tuple[int, str | None]] | None
    imported_member_writes: frozenset[tuple[int, tuple[str, ...]]] | None
    initializer_member_writes: frozenset[tuple[int, str | None]] | None
    initializer_bases: Mapping[int, frozenset[_Position]]
    base_origins: Mapping[_Position, str | int]
    object_bases: frozenset[_Position]
    module_name_writes: frozenset[str] | None

    def base_origin(
        self, tree: ast.Module, base: ast.expr
    ) -> PythonExportBinding | None:
        origin = self.base_origins.get(_position(base))
        if isinstance(origin, str):
            return PythonExportBinding("reexport", (origin,))
        if origin is not None:
            for node in tree.body:
                if isinstance(node, ast.ClassDef) and node.lineno == origin:
                    return PythonExportBinding("local", declaration=node)
        return None

    def module_name_changed(self, name: str) -> bool:
        """Whether a lookup at module scope has competing or unavailable evidence."""
        return self.module_name_writes is None or name in self.module_name_writes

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
        return (
            writes is None
            or (owner.lineno, member) in writes
            or (owner.lineno, None) in writes
        )

    def method_descriptor(
        self, declaration: ast.FunctionDef | ast.AsyncFunctionDef
    ) -> str | None:
        if len(declaration.decorator_list) != 1:
            return None
        return self.method_descriptors.get(declaration.lineno)

    def method_receiver(
        self, method: ast.FunctionDef | ast.AsyncFunctionDef, member: str, line: int
    ) -> str | None:
        if (_position(method), line, member) not in self.receiver_calls:
            return None
        if not method.decorator_list:
            return "self"
        return {"classmethod": "cls", "staticmethod": "static", "property": "self"}.get(
            self.method_descriptor(method) or ""
        )


def _initializer_instance(
    call: ast.Call, declaration: ast.AST | None
) -> ast.expr | None:
    if call.args:
        return call.args[0]
    if not isinstance(declaration, ast.ClassDef):
        return None
    _, initializer = python_class_member_binding(declaration, "__init__")
    if (
        not isinstance(initializer, ast.FunctionDef)
        or initializer.decorator_list
        or initializer.args.posonlyargs
        or not initializer.args.args
    ):
        return None
    name = initializer.args.args[0].arg
    return next((arg.value for arg in call.keywords if arg.arg == name), None)


def _initializer_targets(
    bindings: PythonBindings,
    method: ast.FunctionDef,
    owner: ast.ClassDef,
    call: ast.Call,
    target: ast.expr,
) -> list[ast.expr]:
    scope = bindings.syntax.owners[call]
    if isinstance(target, ast.Call):
        return owner.bases if bindings.current_super(method, target) else []
    # A direct base call does not delegate to all sibling initializers.
    receiver = bindings.resolve(target, scope)
    instance = _initializer_instance(call, receiver.declaration)
    if instance is None or not bindings.passes_instance(method, instance):
        return []
    return [
        base
        for base in owner.bases
        if receiver.same_class_origin(
            bindings.resolve(base, bindings.syntax.owners[base])
        )
    ]


def _initializer_bases(
    bindings: PythonBindings,
) -> Mapping[int, frozenset[_Position]]:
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
    return MappingProxyType(
        {
            key.lineno: frozenset(map(_position, value))
            for key, value in delegated.items()
        }
    )


def _base_origins(
    bindings: PythonBindings,
) -> tuple[Mapping[_Position, str | int], frozenset[_Position]]:
    """Keep lexical origins for dotted and assigned bases, scoped to this tree."""
    origins: dict[_Position, str | int] = {}
    object_bases = set()
    for node in bindings.syntax.nodes:
        if not isinstance(node, ast.ClassDef):
            continue
        for base in node.bases:
            if bindings.builtin_path(base) == ("object",):
                object_bases.add(_position(base))
                continue
            value = bindings.resolve(base, bindings.syntax.owners[base])
            if target := value.imported_base():
                origins[_position(base)] = target
            elif (
                isinstance(value.declaration, ast.ClassDef)
                and bindings.syntax.owners[value.declaration] is bindings.syntax.root
            ):
                origins[_position(base)] = value.declaration.lineno
    return MappingProxyType(origins), frozenset(object_bases)


@dataclass(frozen=True, slots=True)
class _CallSource:
    syntax_key: tuple[str, bytes]
    node_bound: int
    # The miss path borrows this exact admitted tree. Cache keys and results
    # must not keep modules or individual function bodies alive.
    snapshot: ReferenceType[PythonAstSnapshot] = field(compare=False)


@lru_cache(maxsize=256)
def _call_facts(source: _CallSource) -> PythonLocalCallBindings:
    snapshot = source.snapshot()
    assert snapshot is not None
    return _observe_calls(snapshot)


def python_local_call_bindings(snapshot: PythonAstSnapshot) -> PythonLocalCallBindings:
    """Retain only immutable source coordinates and names across tree eviction."""
    if snapshot.syntax_key is None:
        return _observe_calls(snapshot)
    return _call_facts(
        _CallSource(
            snapshot.syntax_key, python_binding_scope.MAX_BINDING_NODES, ref(snapshot)
        )
    )


def _function_from_imports(
    bindings: PythonBindings,
) -> Mapping[tuple[_Position, str], tuple[str, int]]:
    """Retain qualified function-owned import spellings without retaining syntax."""
    return MappingProxyType(
        {
            (_position(scope.node), binding.name): (
                python_import_target(
                    binding.imported, cast(ast.alias, binding.node).name
                ),
                binding.imported.end_lineno or binding.imported.lineno,
            )
            for scope in bindings.syntax.function_scopes.values()
            for binding in scope.bindings.values()
            if isinstance(binding.imported, ast.ImportFrom)
            and bindings.syntax.lookup(binding.name, scope) is binding
        }
    )


def _observe_calls(snapshot: PythonAstSnapshot) -> PythonLocalCallBindings:
    try:
        bindings = PythonBindings(snapshot.tree, snapshot.source.encode("utf-8"))
    except BindingObservationBound:
        return PythonLocalCallBindings(
            MappingProxyType({}),
            MappingProxyType({}),
            MappingProxyType({}),
            MappingProxyType({}),
            frozenset(),
            None,
            None,
            None,
            MappingProxyType({}),
            MappingProxyType({}),
            frozenset(),
            None,
        )
    descriptors: dict[int, str] = {}
    nested_calls: dict[tuple[_Position, int, str], int] = {}
    receiver_calls: set[tuple[_Position, int, str]] = set()
    for node in bindings.syntax.nodes:
        if (
            isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
            and len(node.decorator_list) == 1
        ):
            decorator = node.decorator_list[0]
            path = bindings.builtin_path(decorator)
            if path and path in {("classmethod",), ("staticmethod",), ("property",)}:
                descriptors[node.lineno] = path[0]
        elif (
            isinstance(node, ast.Call)
            and (receiver := bindings.qualified_receiver_call(node)) is not None
        ):
            receiver_calls.add((_position(receiver[0]), receiver[1], receiver[2]))
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            declaration = bindings.direct_nested_declaration(node.func)
            if declaration is not None:
                scope = bindings.syntax.owners[node]
                nested_calls[
                    _position(scope.node),
                    python_reference_line(node.func),
                    node.func.id,
                ] = declaration.lineno
    return PythonLocalCallBindings(
        MappingProxyType(descriptors),
        MappingProxyType(nested_calls),
        MappingProxyType(
            {
                (_position(scope.node), binding.name): _position(binding.node)
                for scope in bindings.syntax.function_scopes.values()
                for binding in scope.bindings.values()
                if isinstance(binding.imported, ast.Import)
                and bindings.syntax.lookup(binding.name, scope) is binding
            }
        ),
        _function_from_imports(bindings),
        frozenset(receiver_calls),
        frozenset((cls.lineno, name) for cls, name in bindings.class_member_writes),
        bindings.imported_member_writes(),
        frozenset(
            (init.lineno, name) for init, name in bindings.initializer_member_writes
        ),
        _initializer_bases(bindings),
        *_base_origins(bindings),
        bindings.module_name_writes(),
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


@dataclass(frozen=True)
class PythonInitializerEffect:
    may_shadow: bool
    bases: tuple[ast.expr, ...] = ()
    delegated: bool = False


def _imported_initializer_changed(
    snapshot: PythonAstSnapshot, bases: tuple[ast.expr, ...]
) -> bool:
    """Distinguish a source-visible write from an unavailable external base."""
    bindings = python_local_call_bindings(snapshot)
    if not bindings.imported_member_writes:
        return False
    return any(
        python_import_member_changed(snapshot, target, "__init__")
        for base in bases
        if (origin := bindings.base_origin(snapshot.tree, base)) is not None
        for target in origin.targets
    )


def python_initializer_effect(
    snapshot: PythonAstSnapshot | None, class_name: str, member: str
) -> PythonInitializerEffect:
    """Keep authored delegation separate from implicit base lookup."""
    if snapshot is None:
        return PythonInitializerEffect(True)
    owner = python_class_node(snapshot.tree, class_name, require_unwrapped=True)
    if owner is None:
        return PythonInitializerEffect(True)
    bindings = python_local_call_bindings(snapshot)
    if bindings.class_member_may_be_changed(owner, "__init__"):
        return PythonInitializerEffect(True)
    kind, initializer = python_class_member_binding(owner, "__init__")
    # A qualified builtin object contributes no instance member writes.
    bases = tuple(
        base for base in owner.bases if _position(base) not in bindings.object_bases
    )
    if initializer is None:
        # An absent local binding permits inheritance. An assigned or
        # conditional initializer cannot prove the instance member unchanged.
        return PythonInitializerEffect(
            kind != "unknown" or _imported_initializer_changed(snapshot, bases), bases
        )
    writes = bindings.initializer_member_writes
    if (
        writes is None
        or not isinstance(initializer, ast.FunctionDef)
        or initializer.decorator_list
    ):
        return PythonInitializerEffect(True)
    selected = bindings.initializer_bases.get(initializer.lineno, frozenset())
    return PythonInitializerEffect(
        (initializer.lineno, member) in writes or (initializer.lineno, None) in writes,
        tuple(base for base in bases if _position(base) in selected),
        delegated=True,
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
        (_position(callers[0]), line, name)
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
    position = python_local_call_bindings(snapshot).function_module_imports.get(
        (_position(callers[0]), name)
    )
    if position is None:
        return None
    return next(
        (
            alias
            for node in callers[0].body
            if isinstance(node, ast.Import)
            for alias in node.names
            if _position(alias) == position
            and (alias.end_lineno or alias.lineno) < line
        ),
        None,
    )


def python_function_from_import(
    snapshot: PythonAstSnapshot, source: str, name: str, line: int
) -> str | None:
    """Qualify a preceding from-import in this exact function, never a closure."""
    callers = python_source_functions(snapshot.function_definitions_by_qualname, source)
    if len(callers) != 1:
        return None
    imported = python_local_call_bindings(snapshot).function_from_imports.get(
        (_position(callers[0]), name)
    )
    return imported[0] if imported is not None and imported[1] < line else None


def python_function_from_alias_targets(
    snapshot: PythonAstSnapshot, name: str
) -> tuple[list[tuple[str, str]], bool]:
    """Nominate bounded aliases without strengthening unavailable binding facts."""
    facts = python_local_call_bindings(snapshot)
    aliases = list(
        islice(
            (
                (alias, target)
                for (_, alias), (target, _) in facts.function_from_imports.items()
                if target.rsplit(".", 1)[-1] == name
            ),
            17,
        )
    )
    return aliases, facts.imported_member_writes is not None
