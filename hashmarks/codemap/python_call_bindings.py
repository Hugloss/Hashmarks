"""Snapshot-scoped method, initializer and local call evidence for Python.

All name and value qualification comes from PythonBindings. The bounded
snapshot cache retains only the projections needed by static call resolution.
"""

from __future__ import annotations

import ast
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from functools import cached_property, lru_cache
from time import perf_counter_ns
from types import MappingProxyType
from typing import TypeVar, cast

from hashmarks.python_ast_cache import PythonAstSnapshot, note_python_tree_use

from . import python_binding_scope
from .model import symbol_occurrence_parts
from .python_bindings import PythonBindings
from .python_exports import (
    BodyWrites,
    PythonExportBinding,
    PythonExportBindings,
    python_class_member_binding,
    python_class_node,
    python_export_bindings,
    python_import_target,
    python_reference_line,
    python_source_functions,
)
from .source_binding_contract import BindingObservationBound

# Keys are scoped to one admitted source and grammar. Each definition starts
# on its own line. Bases on the same line need the UTF-8 start column too.
_Position = tuple[int, int]
# Import statement end and either the from-import's target spelling or
# the explicit module alias position in the admitted tree.
_FunctionImport = tuple[int, str | _Position]


@dataclass(slots=True)
class _CallCosts:
    requests: int = 0
    builds: int = 0
    candidate_visits: int = 0
    elapsed_ns: int = 0
    projection_ns: int = 0

    def record(self) -> dict[str, int | float]:
        return {
            "requests": self.requests,
            "builds": self.builds,
            "candidate_visits": self.candidate_visits,
            "seconds": self.elapsed_ns / 1e9,
            "projection_seconds": self.projection_ns / 1e9,
        }


_call_costs: ContextVar[_CallCosts | None] = ContextVar(
    "python_call_costs", default=None
)
_T = TypeVar("_T")


@contextmanager
def observe_call_costs() -> Iterator[_CallCosts]:
    """Collect aggregate work only, without retaining syntax or call identities."""
    costs = _CallCosts()
    token = _call_costs.set(costs)
    try:
        yield costs
    finally:
        _call_costs.reset(token)


def _candidates(items: list[_T]) -> list[_T]:
    # Each projection pass consumes its entire input, including rejected nodes.
    if (costs := _call_costs.get()) is not None:
        costs.candidate_visits += len(items)
    return items


def _position(node: ast.AST) -> _Position:
    assert isinstance(node, (ast.stmt, ast.expr, ast.alias))
    return node.lineno, node.col_offset


@dataclass(frozen=True)
class PythonLocalCallBindings:
    method_descriptors: Mapping[int, str]
    nested_calls: Mapping[tuple[_Position, int, str], int]
    function_imports: Mapping[tuple[_Position, str], _FunctionImport]
    receiver_calls: frozenset[tuple[_Position, int, str]]
    class_member_writes: frozenset[tuple[int, str | None]] | None
    imported_member_writes: frozenset[tuple[int, tuple[str, ...]]] | None
    initializer_member_writes: frozenset[tuple[int, str | None]] | None
    initializer_bases: Mapping[int, frozenset[_Position]]
    base_origins: Mapping[_Position, str | int]
    object_bases: frozenset[_Position]
    module_name_writes: frozenset[str] | None
    dataclass_constructors: frozenset[int]
    uncertain_member_writes: frozenset[str | None]
    submodule_imports: frozenset[python_binding_scope.SubmoduleImport] = frozenset()

    def may_have_import_writes(self) -> bool:
        return self.imported_member_writes is None or bool(
            self.imported_member_writes or self.uncertain_member_writes
        )

    def member_write_uncertain(self, member: str) -> bool:
        # A later deletion or rebinding can obscure an earlier writer's origin.
        return (
            member in self.uncertain_member_writes
            or None in self.uncertain_member_writes
        )

    def dataclass_decorator_may_change(self) -> bool:
        return self.import_write_matches(0, ("dataclasses", "dataclass")) or (
            self.member_write_uncertain("dataclass")
        )

    def function_from_aliases(self, name: str) -> Iterator[tuple[str, str]]:
        """Yield qualified occurrences, preserving duplicates across scopes."""
        for (_, alias), (_, target) in self.function_imports.items():
            if isinstance(target, str) and target.rsplit(".", 1)[-1] == name:
                yield alias, target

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
    calls: list[tuple[ast.Call, ast.expr]],
) -> Mapping[int, frozenset[_Position]]:
    delegated: dict[ast.FunctionDef, set[ast.expr]] = {}
    for node, target in _candidates(calls):
        method = bindings.syntax.owners[node].node
        if (
            not isinstance(method, ast.FunctionDef)
            or method.name != "__init__"
            or method.decorator_list
        ):
            continue
        owner = bindings.syntax.owners[method].node
        if isinstance(owner, ast.ClassDef):
            targets = _initializer_targets(bindings, method, owner, node, target)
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
    for scope in _candidates(bindings.syntax.scopes):
        node = scope.node
        if not isinstance(node, ast.ClassDef):
            continue
        for base in node.bases:
            if bindings.builtin_path(base) == ("object",):
                object_bases.add(_position(base))
                continue
            value = bindings.resolve(base, bindings.syntax.owners[base])
            if target := value.imported_declaration():
                origins[_position(base)] = target
            elif (
                isinstance(value.declaration, ast.ClassDef)
                and bindings.syntax.owners[value.declaration] is bindings.syntax.root
            ):
                origins[_position(base)] = value.declaration.lineno
    return MappingProxyType(origins), frozenset(object_bases)


@lru_cache(maxsize=256)
def _call_facts(
    source: python_binding_scope.PythonBindingSource,
) -> PythonLocalCallBindings:
    snapshot = source.snapshot()
    assert isinstance(snapshot, PythonAstSnapshot)
    return _observe_calls(snapshot)


def python_local_call_bindings(snapshot: PythonAstSnapshot) -> PythonLocalCallBindings:
    """Retain only immutable source coordinates and names across tree eviction."""
    costs = _call_costs.get()
    started = perf_counter_ns() if costs is not None else 0
    try:
        source = python_binding_scope.PythonBindingSource.from_snapshot(snapshot)
        if source is None:
            return _observe_calls(snapshot)
        return _call_facts(source)
    finally:
        if costs is not None:
            costs.requests += 1
            costs.elapsed_ns += perf_counter_ns() - started


def _function_imports(
    bindings: PythonBindings,
) -> Mapping[tuple[_Position, str], _FunctionImport]:
    imports: dict[tuple[_Position, str], _FunctionImport] = {}
    for scope in bindings.syntax.function_scopes.values():
        for binding in scope.bindings.values():
            node = binding.imported
            if (
                node is None
                or bindings.syntax.lookup(binding.name, scope) is not binding
            ):
                continue
            target = (
                python_import_target(node, cast(ast.alias, binding.node).name)
                if isinstance(node, ast.ImportFrom)
                else _position(binding.node)
            )
            imports[_position(scope.node), binding.name] = (
                node.end_lineno or node.lineno,
                target,
            )
    return MappingProxyType(imports)


def _same_class_options(call: ast.Call) -> bool:
    """Only literal dataclass options that keep the original class are eligible."""
    allowed = {
        "init",
        "repr",
        "eq",
        "order",
        "unsafe_hash",
        "frozen",
        "match_args",
        "kw_only",
        "slots",
        "weakref_slot",
    }
    options = {
        arg.arg: arg.value.value
        for arg in call.keywords
        if arg.arg in allowed
        and isinstance(arg.value, ast.Constant)
        and isinstance(arg.value.value, bool)
    }
    if call.args or len(options) != len(call.keywords):
        return False
    if options.get("slots") or options.get("weakref_slot"):
        return False
    return not options.get("order") or options.get("eq", True)


def _same_class_dataclass(node: ast.ClassDef, bindings: PythonBindings) -> bool:
    if len(node.decorator_list) != 1:
        return False
    decorator = node.decorator_list[0]
    if isinstance(decorator, ast.Call):
        if not _same_class_options(decorator):
            return False
        decorator = decorator.func
    if not isinstance(decorator, (ast.Name, ast.Attribute)):
        return False
    origin = bindings.resolve(decorator, bindings.syntax.owners[decorator])
    return origin.imported_declaration() == "dataclasses.dataclass"


def _observe_calls(snapshot: PythonAstSnapshot) -> PythonLocalCallBindings:
    costs = _call_costs.get()
    if costs is not None:
        costs.builds += 1
    note_python_tree_use(snapshot.tree, "call_bindings")
    collector = BodyWrites.for_snapshot(snapshot)
    try:
        bindings = PythonBindings(
            snapshot.tree, snapshot.source.encode("utf-8"), collector=collector
        )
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
            MappingProxyType({}),
            frozenset(),
            None,
            frozenset(),
            frozenset(),
        )
    started = perf_counter_ns() if costs is not None else 0
    result = _project_calls(snapshot, bindings)
    if collector is not None:
        collector.publish()
    if costs is not None:
        costs.projection_ns += perf_counter_ns() - started
    return result


def _method_descriptors(bindings: PythonBindings) -> Mapping[int, str]:
    # Function and class declarations each enter a scope. Only examine
    # these after the complete, bounded syntax and mutation observations.
    descriptors: dict[int, str] = {}
    for scope_entry in _candidates(bindings.syntax.scopes):
        node = scope_entry.node
        if (
            isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
            and len(node.decorator_list) == 1
        ):
            decorator = node.decorator_list[0]
            path = bindings.builtin_path(decorator)
            if path and path in {("classmethod",), ("staticmethod",), ("property",)}:
                descriptors[node.lineno] = path[0]
    return MappingProxyType(descriptors)


def _project_calls(
    snapshot: PythonAstSnapshot, bindings: PythonBindings
) -> PythonLocalCallBindings:
    descriptors = _method_descriptors(bindings)
    nested_calls: dict[tuple[_Position, int, str], int] = {}
    receiver_calls: set[tuple[_Position, int, str]] = set()
    initializers: list[tuple[ast.Call, ast.expr]] = []
    # The visitor includes every call in this sequence, in original order.
    # Keep duplicate and nested sites. A spelling only nominates a candidate.
    for node in _candidates(bindings.syntax.mutation_candidates):
        if not isinstance(node, ast.Call):
            continue
        if isinstance(node.func, ast.Attribute) and node.func.attr == "__init__":
            initializers.append((node, node.func.value))
        if (receiver := bindings.qualified_receiver_call(node)) is not None:
            receiver_calls.add((_position(receiver[0]), receiver[1], receiver[2]))
        elif isinstance(node.func, ast.Name):
            declaration = bindings.direct_nested_declaration(node.func)
            if declaration is not None:
                scope = bindings.syntax.owners[node]
                nested_calls[
                    _position(scope.node),
                    python_reference_line(node.func),
                    node.func.id,
                ] = declaration.lineno
    return PythonLocalCallBindings(
        descriptors,
        MappingProxyType(nested_calls),
        _function_imports(bindings),
        frozenset(receiver_calls),
        frozenset((cls.lineno, name) for cls, name in bindings.class_member_writes),
        bindings.imported_member_writes(),
        frozenset(
            (init.lineno, name) for init, name in bindings.initializer_member_writes
        ),
        _initializer_bases(bindings, initializers),
        *_base_origins(bindings),
        bindings.module_name_writes(),
        frozenset(
            node.lineno
            for node in snapshot.tree.body
            if isinstance(node, ast.ClassDef) and _same_class_dataclass(node, bindings)
        ),
        frozenset(bindings.uncertain_member_writes),
        frozenset(bindings.syntax.submodule_imports),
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
    # An unqualified receiver cannot prove a particular import changed. It
    # still prevents proving a matching member unchanged, including re-exports.
    if bindings.import_write_matches(level, path) or any(
        bindings.member_write_uncertain(part) for part in path[1:]
    ):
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
    snapshot: PythonAstSnapshot | None,
    class_name: str,
    member: str,
    *,
    absolute_path: str = "",
) -> tuple[ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef | None, bool]:
    """Qualify a declared member or report uncertainty before inheriting it."""
    if snapshot is None:
        return None, True
    exports = python_export_bindings(absolute_path, snapshot.identity, snapshot.tree)
    owner = python_class_node(exports, class_name, require_unwrapped=True)
    if owner is None:
        return None, True
    bindings = python_local_call_bindings(snapshot)
    if bindings.class_member_may_be_changed(owner, member):
        return None, True
    observed = exports.class_scope(owner).binding(member)
    declaration = observed.declaration
    if declaration is None:
        return None, observed.kind != "unknown"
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
    if not bindings.may_have_import_writes():
        return False
    return any(
        python_import_member_changed(snapshot, target, "__init__")
        for base in bases
        if (origin := bindings.base_origin(snapshot.tree, base)) is not None
        for target in origin.targets
    )


def python_initializer_effect(
    snapshot: PythonAstSnapshot | None,
    class_name: str,
    member: str,
    *,
    absolute_path: str = "",
) -> PythonInitializerEffect:
    """Keep authored delegation separate from implicit base lookup."""
    if snapshot is None:
        return PythonInitializerEffect(True)
    exports = python_export_bindings(absolute_path, snapshot.identity, snapshot.tree)
    owner = python_class_node(exports, class_name, require_unwrapped=True)
    if owner is None:
        return PythonInitializerEffect(True)
    bindings = python_local_call_bindings(snapshot)
    if bindings.class_member_may_be_changed(owner, "__init__"):
        return PythonInitializerEffect(True)
    observed = exports.class_scope(owner).binding("__init__")
    initializer = observed.declaration
    # A qualified builtin object contributes no instance member writes.
    bases = tuple(
        base for base in owner.bases if _position(base) not in bindings.object_bases
    )
    if initializer is None:
        # An absent local binding permits inheritance. An assigned or
        # conditional initializer cannot prove the instance member unchanged.
        return PythonInitializerEffect(
            observed.kind != "unknown"
            or _imported_initializer_changed(snapshot, bases),
            bases,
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
        self, class_node: ast.ClassDef, *, exports: PythonExportBindings | None = None
    ) -> ast.FunctionDef | ast.AsyncFunctionDef | None:
        name, line = symbol_occurrence_parts(self.source_method)
        candidates = (
            class_node.body
            if exports is None
            else exports.receiver_candidates(class_node, name)
        )
        methods = [
            node
            for node in candidates
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
            and node.name == name
            and (line is None or str(node.lineno) == line)
        ]
        if len(methods) != 1:
            return None
        method = methods[0]
        selected = (
            exports.class_scope(class_node).binding(name).declaration
            if exports is not None
            else python_class_member_binding(class_node, name)[1]
        )
        if selected is not method:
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


def python_function_import(
    snapshot: PythonAstSnapshot, source: str, name: str, line: int
) -> PythonExportBinding:
    """Observe a unique, unconditional import in this function before the call."""
    callers = python_source_functions(snapshot.function_definitions_by_qualname, source)
    if len(callers) != 1 or not any(
        isinstance(node, (ast.Import, ast.ImportFrom)) for node in callers[0].body
    ):
        return PythonExportBinding("unknown")
    imported = python_local_call_bindings(snapshot).function_imports.get(
        (_position(callers[0]), name)
    )
    # The compact edge carries no column to order same-line reads.
    if imported is None or imported[0] >= line:
        return PythonExportBinding("unknown")
    target = imported[1]
    if isinstance(target, str):
        return PythonExportBinding("reexport", (target,))
    for node in callers[0].body:
        if not isinstance(node, ast.Import):
            continue
        for alias in node.names:
            if _position(alias) == target:
                return PythonExportBinding("module", module_import=alias)
    return PythonExportBinding("unknown")
