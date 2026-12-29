from __future__ import annotations

import ast
from collections.abc import Collection, Iterator, Mapping, Sequence
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field, replace
from enum import Enum
from functools import cached_property
from itertools import chain, islice
from threading import RLock
from types import MappingProxyType
from typing import TYPE_CHECKING, Literal
from weakref import ReferenceType, WeakKeyDictionary, ref

from hashmarks.python_ast_cache import (
    PythonSourceCosts,
    iter_python_child_nodes,
    note_python_tree_use,
    note_receiver,
)

from .model import symbol_occurrence_parts
from .python_export_order import ExportOrder
from .python_function_fallback import FunctionFallbacks
from .python_write_costs import WriteCosts

if TYPE_CHECKING:
    from hashmarks.python_ast_cache import PythonAstSnapshot


def static_string_names(value: ast.expr | None) -> list[str] | None:
    """Return a static string collection, or None when runtime evaluation is needed."""
    if not isinstance(value, (ast.List, ast.Tuple, ast.Set)):
        return None
    names: list[str] = []
    for item in value.elts:
        if not isinstance(item, ast.Constant) or not isinstance(item.value, str):
            return None
        names.append(item.value)
    return names


def python_reexport_targets(tree: ast.Module, exported_name: str) -> list[str]:
    """Return at most sixteen distinct top-level import targets in source order."""
    note_python_tree_use(tree, "reexport_targets")
    targets: list[str] = []
    for node in tree.body:
        if not isinstance(node, ast.ImportFrom):
            continue
        _, candidates = _import_from_binding(node, exported_name)
        for target in candidates:
            if target not in targets:
                targets.append(target)
            if len(targets) >= 16:
                return targets
    return targets


@dataclass(frozen=True, slots=True)
class PythonExportBinding:
    kind: str
    targets: tuple[str, ...] = ()
    declaration: ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef | None = None
    module_import: ast.alias | None = None
    replaces_assignment: bool = False

    @property
    def unwrapped_declaration(self) -> bool:
        return self.declaration is not None and not self.declaration.decorator_list

    def declaration_rows(
        self, name: str, rows: Sequence[dict[str, object]]
    ) -> list[dict[str, object]]:
        if self.declaration is None:
            return []
        return [
            row
            for row in rows
            if row.get("parent") is None
            and row.get("name") == name
            and (
                not self.replaces_assignment
                or row.get("start_line") == self.declaration.lineno
            )
        ]


# One budget per tree, shared by the module and all of its class scopes.
# Keep the common unrestricted module lookup keyed directly by name.
_ResultKey = str | tuple[ast.ClassDef | None, str, int | None]
_MAX_EXPORT_RESULTS = 64


@dataclass(slots=True)
class ExportCosts:
    """Exclusive components of navigation export observations, without names."""

    requests: int = 0
    reuses: int = 0
    walks: int = 0
    source_filters: int = 0
    reexport_filters: int = 0
    reexport_scans: int = 0
    reexport_index_filters: int = 0
    freshness_ns: int = 0
    source_ns: int = 0
    binding_ns: int = 0

    writes: WriteCosts = field(default_factory=WriteCosts)
    source: PythonSourceCosts = field(default_factory=PythonSourceCosts)

    def record(self) -> dict[str, object]:
        return {
            "source_detail": self.source.record(self.source_ns),
            "requests": self.requests,
            "reuses": self.reuses,
            "walks": self.walks,
            "source_filters": self.source_filters,
            "reexport_filters": self.reexport_filters,
            "reexport_scans": self.reexport_scans,
            "reexport_index_filters": self.reexport_index_filters,
            "freshness_seconds": self.freshness_ns / 1e9,
            "source_seconds": self.source_ns / 1e9,
            "binding_seconds": self.binding_ns / 1e9,
        }


_export_costs: ContextVar[ExportCosts | None] = ContextVar(
    "python_export_costs", default=None
)


def current_export_costs() -> ExportCosts | None:
    return _export_costs.get()


@contextmanager
def observe_export_costs() -> Iterator[ExportCosts]:
    costs = ExportCosts()
    token = _export_costs.set(costs)
    try:
        yield costs
    finally:
        _export_costs.reset(token)
        costs.writes.clear_keys()


# Share lexical work only within the current caller observation.
# Bound retained references and spelling volume independently of the AST budget.
# One eligibility byte per module statement. Never infer multiplicity
# from the export index's deduplicated write sets.
_MAX_FALLBACK_FLAGS = 4096
_MAX_MODULE_STATEMENTS = 2048
_MAX_MODULE_WRITES = 4096
_MAX_MODULE_CHARACTERS = 64 * 1024
_ModuleWrites = tuple[tuple[ReferenceType[ast.stmt], tuple[str, ...]], ...]

_MAX_PREFIX_STATEMENTS = 4096
_MAX_SHARED_FUNCTIONS = 4096
_MAX_SHARED_NAMES = 16384
_MAX_SHARED_CHARACTERS = 128 * 1024
_Function = ast.FunctionDef | ast.AsyncFunctionDef
# Avoid a hash table for tiny bodies and linear membership for large ones.
_BodyNames = tuple[str, ...] | frozenset[str]


@dataclass(frozen=True, slots=True)
class _FunctionPrefix:
    """Positive witnesses only. The last statement was interrupted."""

    snapshot: ReferenceType[PythonAstSnapshot]
    index: ReferenceType[PythonExportBindings]
    function: ReferenceType[_Function]
    statements: tuple[ReferenceType[ast.stmt], ...]
    witnessed: frozenset[str]

    @property
    def resume_at(self) -> int:
        return len(self.statements) - 1


@dataclass(slots=True)
class _SharedWrites:
    # Adjacent probes can reuse the most recent early exit. A different
    # function needs no lookup table or retained history.
    prefix: _FunctionPrefix | None = None
    prefix_statements: int = 0
    function_rows: FunctionFallbacks | None = None
    summaries: WeakKeyDictionary[
        _Function, tuple[ReferenceType[PythonAstSnapshot], _BodyNames]
    ] = field(default_factory=WeakKeyDictionary)
    modules: WeakKeyDictionary[
        ast.Module, tuple[ReferenceType[PythonAstSnapshot], _ModuleWrites]
    ] = field(default_factory=WeakKeyDictionary)
    order: ExportOrder = field(default_factory=ExportOrder)
    fallback_flags: WeakKeyDictionary[
        ast.Module,
        tuple[ReferenceType[PythonExportBindings], bytes, dict[int, tuple[str, ...]]],
    ] = field(default_factory=WeakKeyDictionary)
    flag_count: int = 0
    module_statements: int = 0
    module_writes: int = 0
    module_characters: int = 0
    functions: int = 0
    names: int = 0
    characters: int = 0
    active: bool = True

    def admit_module(self, size: int, writes: Mapping[str, Sequence[ast.AST]]) -> bool:
        if self.module_statements + size > _MAX_MODULE_STATEMENTS:
            return False
        count = sum(map(len, writes.values()))
        if self.module_writes + count > _MAX_MODULE_WRITES:
            return False
        characters = sum(map(len, writes))
        if self.module_characters + characters > _MAX_MODULE_CHARACTERS:
            return False
        self.module_statements += size
        self.module_writes += count
        self.module_characters += characters
        return True

    def admit(self, writes: Collection[str]) -> bool:
        if (
            self.functions >= _MAX_SHARED_FUNCTIONS
            or self.names + len(writes) > _MAX_SHARED_NAMES
        ):
            return False
        characters = sum(map(len, writes))
        if self.characters + characters > _MAX_SHARED_CHARACTERS:
            return False
        self.functions += 1
        self.names += len(writes)
        self.characters += characters
        return True


_shared_writes: ContextVar[_SharedWrites | None] = ContextVar(
    "python_binding_writes", default=None
)


@contextmanager
def share_binding_writes() -> Iterator[None]:
    """Borrow lexical writes within this call-input observation only."""
    shared = _SharedWrites()
    token = _shared_writes.set(shared)
    try:
        yield
    finally:
        shared.active = False
        shared.prefix = None
        shared.function_rows = None
        shared.summaries.clear()
        shared.modules.clear()
        shared.fallback_flags.clear()
        _shared_writes.reset(token)


def _module_rows(
    body: Sequence[ast.stmt],
    writes: Mapping[str, Sequence[ast.AST]],
    entries: Sequence[tuple[ast.AST, object]],
) -> _ModuleWrites:
    # Validate direct entries before interpreting a missing write as empty.
    # A fallback entry contributes its completed walk, never its visitor prefix.
    if len(body) != len(entries):
        return ()
    by_statement: dict[ast.AST, list[str]] = {}
    for stmt, (observed, _) in zip(body, entries, strict=True):
        if stmt is not observed or stmt in by_statement:
            return ()
        by_statement[stmt] = []
    for name, sites in writes.items():
        for site in sites:
            by_statement[site].append(name)
    return tuple((ref(stmt), tuple(by_statement[stmt])) for stmt in body)


@dataclass(slots=True)
class BodyWrites:
    """Stage complete body names until the bounded call projection succeeds."""

    shared: _SharedWrites
    origin: ReferenceType[PythonAstSnapshot]
    pending: dict[_Function, _BodyNames] = field(default_factory=dict)
    module: _ModuleWrites = ()

    @classmethod
    def for_snapshot(cls, snapshot: PythonAstSnapshot) -> BodyWrites | None:
        shared = _shared_writes.get()
        if shared is None or not shared.active or snapshot.syntax_key is None:
            return None
        return cls(shared, ref(snapshot))

    def _live_index(self, tree: ast.Module) -> PythonExportBindings | None:
        """Borrow only from the export index of this active, stable input."""
        snapshot = self.origin()
        if (
            not self.shared.active
            or self.shared is not _shared_writes.get()
            or snapshot is None
            or snapshot.tree is not tree
        ):
            return None
        with _export_lock:
            entry = _export_indexes.get(tree)
            return (
                entry[1]
                if entry is not None and entry[0][1] == snapshot.identity
                else None
            )

    def function_fallbacks(self, tree: ast.Module) -> FunctionFallbacks | None:
        rows = self.shared.function_rows
        if rows is None or rows.snapshot() is not self.origin():
            return None
        index = self._live_index(tree)
        return rows if index is not None and rows.index() is index else None

    def module_fallbacks(
        self, tree: ast.Module
    ) -> tuple[PythonExportBindings, bytes, dict[int, tuple[str, ...]]] | None:
        row = self.shared.fallback_flags.get(tree)
        if row is None or (index := row[0]()) is None or "writes" not in vars(index):
            return None
        if len(tree.body) != len(index.body) or len(index.body) != len(row[1]):
            return None
        return (index, row[1], row[2]) if self._live_index(tree) is index else None

    def _capture_module(
        self,
        node: ast.Module,
        writes: Mapping[str, Sequence[ast.AST]],
        entries: Sequence[tuple[ast.AST, object]],
    ) -> None:
        snapshot = self.origin()
        if snapshot is None or snapshot.tree is not node or not node.body:
            return
        with _export_lock:
            entry = _export_indexes.get(node)
            if entry is not None and "writes" in vars(entry[1]):
                return
        if not self.shared.admit_module(len(node.body), writes):
            if (costs := current_export_costs()) is not None:
                costs.writes.counts["module_summary_overflow"] += 1
            return
        self.module = _module_rows(node.body, writes, entries)

    def capture(
        self,
        node: ast.AST,
        writes: Mapping[str, Sequence[ast.AST]],
        entries: Sequence[tuple[ast.AST, object]],
    ) -> None:
        if isinstance(node, ast.Module):
            self._capture_module(node, writes, entries)
            return
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            return
        if self.shared.admit(writes):
            self.pending[node] = (
                tuple(writes) if len(writes) <= 8 else frozenset(writes)
            )
        elif (costs := current_export_costs()) is not None:
            costs.writes.counts["function_summary_overflow"] += 1

    def publish(self) -> None:
        if self.shared.active:
            for node, names in self.pending.items():
                self.shared.summaries[node] = self.origin, names
            if self.module and (snapshot := self.origin()) is not None:
                self.shared.modules[snapshot.tree] = self.origin, self.module
            if (costs := current_export_costs()) is not None:
                costs.writes.counts["function_summaries"] += len(self.pending)
                costs.writes.counts["module_summary_entries"] += len(self.module)
        self.pending.clear()
        self.module = ()


def _completed_writes(
    snapshot: PythonAstSnapshot | None, function: _Function
) -> _BodyNames | None:
    shared = _shared_writes.get()
    if snapshot is None or shared is None or not shared.active:
        return None
    summary = shared.summaries.get(function)
    if summary is None or summary[0]() is not snapshot:
        return None
    if (costs := current_export_costs()) is not None:
        costs.writes.counts["function_summary_hits"] += 1
    return summary[1]


def _prefix(
    index: PythonExportBindings, snapshot: PythonAstSnapshot | None, function: _Function
) -> _FunctionPrefix | None:
    shared = _shared_writes.get()
    if shared is None or not shared.active or snapshot is None:
        return None
    prior = shared.prefix
    if (
        prior is None
        or prior.function() is not function
        or prior.snapshot() is not snapshot
        or prior.index() is not index
    ):
        return None
    # Match the entire ordered prefix, including the statement to restart.
    if len(function.body) < len(prior.statements) or any(
        statement() is not function.body[i]
        for i, statement in enumerate(prior.statements)
    ):
        return None
    return prior


def _remember_prefix(
    index: PythonExportBindings,
    snapshot: PythonAstSnapshot | None,
    function: _Function,
    position: int,
    writes: set[str],
) -> None:
    shared = _shared_writes.get()
    if (
        shared is None
        or not shared.active
        or snapshot is None
        or snapshot.syntax_key is None
    ):
        return
    costs = current_export_costs()
    size = position + 1
    if shared.prefix_statements + size > _MAX_PREFIX_STATEMENTS or not shared.admit(
        writes
    ):
        if costs is not None:
            costs.writes.counts["function_prefix_overflow"] += 1
        return
    shared.prefix_statements += size
    shared.prefix = _FunctionPrefix(
        ref(snapshot),
        ref(index),
        ref(function),
        tuple(map(ref, islice(function.body, size))),
        frozenset(writes),
    )
    if costs is not None:
        costs.writes.counts["function_prefixes"] += 1


@dataclass(frozen=True)
class PythonExportBindings:
    """Read-only binding syntax within one already parsed file snapshot."""

    body: tuple[ast.stmt, ...]
    _class: ast.ClassDef | None = None
    _module: ReferenceType[ast.Module] | None = field(
        default=None, repr=False, compare=False
    )
    _resolved: dict[_ResultKey, PythonExportBinding] = field(
        default_factory=dict, kw_only=True, repr=False, compare=False
    )
    _classes: dict[ast.ClassDef, PythonExportBindings] = field(
        default_factory=dict, init=False, repr=False, compare=False
    )
    _function_writes: dict[ast.FunctionDef | ast.AsyncFunctionDef, frozenset[str]] = (
        field(default_factory=dict, init=False, repr=False, compare=False)
    )

    def _scope_node(self) -> ast.AST | None:
        return self._module() if self._module is not None else self._class

    def _note_query(
        self, name: str, before_line: int | None, *, reused: bool = False
    ) -> None:
        if (costs := current_export_costs()) is not None:
            costs.writes.query(self._scope_node(), name, before_line, reused=reused)

    def _statement_writes(
        self,
        statement: ast.stmt,
        capture: tuple[bytearray, ExportOrder, dict[int, tuple[str, ...]]]
        | None = None,
    ) -> frozenset[str]:
        globals_allowed = self._class is None
        names = _binding_writes(
            statement,
            include_class_globals=globals_allowed,
            annotation_targets_bind=False,
        )
        if (costs := current_export_costs()) is not None:
            names = costs.writes.entry(
                self._scope_node(), statement, "export", (globals_allowed, False), names
            )
        if capture is None:
            return frozenset(names)
        flags, order, ordered = capture
        # With at most one occurrence, the existing set is lossless.
        first = next(names, None)
        if first is None:
            flags.append(1)
            return frozenset()
        second = next(names, None)
        if second is None:
            flags.append(1)
            return frozenset((first,))
        flags.append(0)
        return order.collect(
            chain((first, second), names),
            len(flags) - 1,
            ordered,
            costs.writes if costs is not None else None,
        )

    def _module_writes(
        self, tree: ast.Module
    ) -> Mapping[ast.stmt, frozenset[str]] | None:
        shared = _shared_writes.get()
        if shared is None or not shared.active or not self.body:
            return None
        if shared.flag_count + len(self.body) > _MAX_FALLBACK_FLAGS:
            if (costs := current_export_costs()) is not None:
                costs.writes.counts["fallback_flag_overflow"] += 1
            return None
        flags = bytearray()
        ordered: dict[int, tuple[str, ...]] = {}
        capture = flags, shared.order, ordered
        rows = {stmt: self._statement_writes(stmt, capture) for stmt in self.body}
        shared.flag_count += len(flags)
        shared.fallback_flags[tree] = ref(self), bytes(flags), ordered
        if (costs := current_export_costs()) is not None:
            costs.writes.counts["fallback_flags"] += len(flags)
        return MappingProxyType(rows)

    @cached_property
    def writes(self) -> Mapping[ast.stmt, frozenset[str]]:
        # A local shadowing check can finish without inspecting unrelated
        # module statements. Build the module projection only on demand.
        # Class scopes exclude class-global writes, unlike the scope visitor.
        # Source-only observations have no stable module origin either.
        if self._module is not None and (tree := self._module()) is not None:
            completed = _completed_module_writes(tree, self)
            if completed is not None:
                return MappingProxyType(completed)
            if (rows := self._module_writes(tree)) is not None:
                return rows
        return MappingProxyType(
            {stmt: self._statement_writes(stmt) for stmt in self.body}
        )

    @cached_property
    def _by_name(self) -> dict[str, list[ast.stmt]]:
        # Index authored names only. A wildcard can compete at any position,
        # so those scopes must retain the full ordered walk.
        by_name: dict[str, list[ast.stmt]] = {}
        for statement in self.body:
            for name in self.writes[statement]:
                by_name.setdefault(name, []).append(statement)
        return by_name

    def may_reexport(self, name: str) -> bool:
        """Only an already built, complete index can rule out a second scan."""
        if "_by_name" not in vars(self):
            return True
        return name in self._by_name or "*" in self._by_name

    @cached_property
    def _globals(self) -> frozenset[str]:
        return (
            _class_global_names(self._class) if self._class is not None else frozenset()
        )

    def class_scope(self, node: ast.ClassDef) -> PythonExportBindings:
        """Share only syntax of a class selected from this same tree."""
        with _export_lock:
            if node not in self._classes:
                self._classes[node] = PythonExportBindings(
                    tuple(node.body), node, _resolved=self._resolved
                )
            return self._classes[node]

    def receiver_candidates(self, node: ast.ClassDef, name: str) -> Sequence[ast.stmt]:
        """Keep all same-name occurrences without forcing a cold index build."""
        scope = self._classes.get(node)
        index = (
            scope._by_name if scope is not None and "_by_name" in vars(scope) else None
        )
        candidates: Sequence[ast.stmt] = node.body
        if index is not None and "*" not in index:
            candidates = index.get(name, ())
        if (costs := current_export_costs()) is not None:
            costs.writes.receiver(
                len(node.body), len(candidates), indexed=candidates is not node.body
            )
        return candidates

    def function_body_binds(
        self,
        function: _Function,
        name: str,
        snapshot: PythonAstSnapshot | None = None,
    ) -> bool:
        # Retain at most one complete set per queried declaration in this tree.
        # A first hit can still stop before an unrelated, deeply nested tail.
        with _export_lock:
            cached = self._function_writes.get(function)
        if cached is not None:
            return name in cached
        if (completed := _completed_writes(snapshot, function)) is not None:
            return name in completed
        prior = _prefix(self, snapshot, function)
        if prior is not None:
            hit = name in prior.witnessed
            if (costs := current_export_costs()) is not None:
                costs.writes.prefix(prior.resume_at, hit=hit)
            if hit:
                return True
        return self._walk_function(function, name, snapshot, prior)

    def _fallback_rows(
        self, snapshot: PythonAstSnapshot | None
    ) -> FunctionFallbacks | None:
        shared = _shared_writes.get()
        if (
            shared is None
            or not shared.active
            or snapshot is None
            or snapshot.syntax_key is None
        ):
            return None
        rows = shared.function_rows
        if rows is None or rows.snapshot() is not snapshot or rows.index() is not self:
            rows = shared.function_rows = FunctionFallbacks(ref(snapshot), ref(self))
        return rows

    def _walk_function(
        self,
        function: _Function,
        name: str,
        snapshot: PythonAstSnapshot | None,
        prior: _FunctionPrefix | None,
    ) -> bool:
        # A miss in the prefix says nothing about the interrupted statement
        # or the tail. Restart at that statement without retaining its iterator.
        writes = set(prior.witnessed) if prior is not None else set()
        start = prior.resume_at if prior is not None else 0
        costs = current_export_costs()
        rows = self._fallback_rows(snapshot)
        for position in range(start, len(function.body)):
            statement = function.body[position]
            names = _binding_writes(statement)
            if costs is not None:
                names = costs.writes.entry(
                    function, statement, "function", (True, True), names
                )
            if rows is not None:
                names = rows.observe(
                    function,
                    position,
                    names,
                    costs.writes if costs is not None else None,
                )
            for bound in names:
                writes.add(bound)
                if bound == name:
                    if costs is not None:
                        costs.writes.counts["function_early_exits"] += 1
                    _remember_prefix(self, snapshot, function, position, writes)
                    return True
        # Only exhaustion can supply negative membership evidence.
        with _export_lock:
            self._function_writes[function] = frozenset(writes)
        return False

    def binding(
        self,
        name: str,
        *,
        before_line: int | None = None,
        costs: ExportCosts | None = None,
    ) -> PythonExportBinding:
        # This owner describes import syntax. The call and binding observers
        # qualify actual member writes, including aliases and shadowing, against
        # the same snapshot. A same-spelled receiver alone proves no mutation.
        if name in self._globals:
            return PythonExportBinding("ambiguous")
        key: _ResultKey = (
            name
            if self._class is None and before_line is None
            else (self._class, name, before_line)
        )
        if (cached := self._resolved.get(key)) is not None:
            self._note_query(name, before_line, reused=True)
            if costs is not None:
                costs.reuses += 1
            return cached
        wildcard = "*" in self._by_name
        statements = self.body if wildcard else self._by_name.get(name)
        if not statements:
            return PythonExportBinding("unknown")
        if costs is not None:
            costs.walks += 1
        self._note_query(name, before_line)
        binding = _export_binding(
            statements, name, self.writes, before_line=before_line
        )
        # Retain the ordered syntax result, including ambiguity at this exact
        # cutoff. Package conflicts and caller checks remain outside this index.
        if not wildcard and binding.kind != "unknown":
            with _export_lock:
                if len(self._resolved) < _MAX_EXPORT_RESULTS:
                    self._resolved[key] = binding
        return binding


# Do not extend a parsed module's lifetime with a second strong cache key.
_ExportOrigin = tuple[str, tuple[int, int, int, int, int]]
_ExportEntry = tuple[_ExportOrigin, PythonExportBindings]
_export_indexes: WeakKeyDictionary[ast.Module, _ExportEntry] = WeakKeyDictionary()
_export_lock = RLock()


def _completed_module_writes(
    tree: ast.Module, exports: PythonExportBindings
) -> dict[ast.stmt, frozenset[str]] | None:
    shared = _shared_writes.get()
    if shared is None or not shared.active:
        return None
    summary = shared.modules.get(tree)
    if summary is None or (snapshot := summary[0]()) is None:
        return None
    with _export_lock:
        entry = _export_indexes.get(tree)
        if entry is None or entry[1] is not exports or entry[0][1] != snapshot.identity:
            return None
    rows = summary[1]
    if len(rows) != len(exports.body):
        return None
    result = {}
    for statement, (original, names) in zip(exports.body, rows, strict=True):
        if original() is not statement:
            return None
        result[statement] = frozenset(names)
    if (costs := current_export_costs()) is not None:
        costs.writes.counts["module_summary_hits"] += len(rows)
    return result


def _retained_entry(origin: _ExportOrigin, tree: ast.Module) -> _ExportEntry | None:
    entry = _export_indexes.get(tree)
    return entry if entry is not None and entry[0] == origin else None


def python_may_reexport(
    absolute_path: str, snapshot: PythonAstSnapshot, name: str
) -> bool:
    """Probe the exact origin without materializing a body for a bounded scan."""
    with _export_lock:
        entry = _retained_entry((absolute_path, snapshot.identity), snapshot.tree)
    return entry is None or entry[1].may_reexport(name)


def python_export_bindings(
    absolute_path: str,
    source_identity: tuple[int, int, int, int, int],
    tree: ast.Module,
) -> PythonExportBindings:
    """Index one stable, read-only AST; callers retain freshness/visibility authority.

    Path, full parser-snapshot identity and the actual tree bind this disposable
    acceleration. Source-only APIs remain uncached and observe their input tree.
    """
    if not absolute_path:
        return PythonExportBindings(tuple(tree.body))
    origin = absolute_path, source_identity
    with _export_lock:
        cached = _retained_entry(origin, tree)
        if cached is not None:
            return cached[1]
        bindings = PythonExportBindings(tuple(tree.body), _module=ref(tree))
        _export_indexes[tree] = origin, bindings
    return bindings


def _export_binding(
    body: Sequence[ast.stmt],
    name: str,
    writes: Mapping[ast.stmt, frozenset[str]] | None = None,
    *,
    before_line: int | None = None,
) -> PythonExportBinding:
    bindings: list[PythonExportBinding] = []
    for node in body:
        binding = _statement_export_binding(
            node, name, None if writes is None else writes.get(node)
        )
        if binding is not None:
            # Module code and definition headers can run before the module's
            # final binding exists. The call index has line precision only.
            if (
                before_line is not None
                and (node.end_lineno or node.lineno) >= before_line
            ):
                return PythonExportBinding("ambiguous", binding.targets)
            bindings.append(binding)
    reexports = [row for row in bindings if row.kind in {"reexport", "star", "module"}]
    if len(reexports) > 1:
        targets = tuple(dict.fromkeys(t for row in reexports for t in row.targets))
        return PythonExportBinding("ambiguous", targets)
    if not bindings:
        return PythonExportBinding("unknown")
    last = bindings[-1]
    if last.declaration is not None and len(bindings) > 1:
        previous = bindings[-2]
        # An unconditional data assignment ended the earlier declaration's
        # binding. The following declaration has an exact source occurrence.
        if previous.kind == "local" and previous.declaration is None:
            return replace(last, replaces_assignment=True)
    return last


def python_export_binding(
    tree: ast.Module, exported_name: str
) -> tuple[str, list[str]]:
    """Preserve ordered binding qualification under the canonical syntax owner."""
    binding = _export_binding(tree.body, exported_name)
    return binding.kind, list(binding.targets)


def python_export_is_declaration(tree: ast.Module, exported_name: str) -> bool:
    return _export_binding(tree.body, exported_name).declaration is not None


def _definition_header(
    node: ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef,
) -> Iterator[ast.AST]:
    """Keep the parser's field order without enumerating the nested suite."""
    for field_name, value in ast.iter_fields(node):
        if field_name == "body":
            continue
        if isinstance(value, ast.AST):
            yield value
        elif isinstance(value, list):
            for child in value:
                if isinstance(child, ast.AST):
                    yield child


def _binding_children(node: ast.AST) -> Iterator[ast.AST]:
    """Visit direct children without allocating a list for every AST node."""
    # Calls and attributes need all expression children and have no scope
    # boundary of their own. Avoid testing each one for nested scopes.
    if type(node) is ast.Call or type(node) is ast.Attribute:
        return iter_python_child_nodes(node)
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
        return _definition_header(node)
    if isinstance(node, ast.Lambda):
        return iter((node.args,))
    if isinstance(node, ast.comprehension):
        return chain((node.iter,), node.ifs)
    return iter_python_child_nodes(node)


def _binding_nodes(node: ast.AST) -> Iterator[ast.AST]:
    yield node
    for child in _binding_children(node):
        yield from _binding_nodes(child)


def _class_namespace_statements(node: ast.AST) -> Iterator[ast.stmt]:
    """Visit suites that execute in this class, stopping at nested scopes."""
    for child in ast.iter_child_nodes(node):
        if isinstance(child, ast.stmt):
            yield child
        if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            continue
        if isinstance(child, (ast.stmt, ast.ExceptHandler, ast.match_case)):
            yield from _class_namespace_statements(child)


def _class_global_names(node: ast.ClassDef) -> frozenset[str]:
    return frozenset(
        name
        for child in _class_namespace_statements(node)
        if isinstance(child, ast.Global)
        for name in child.names
    )


def _class_global_writes(node: ast.ClassDef) -> Iterator[str]:
    names = _class_global_names(node)
    if not names:
        # Without a global declaration only a nested class can publish
        # global writes. Its own declarations still take effect immediately.
        for child in _class_namespace_statements(node):
            if isinstance(child, ast.ClassDef):
                yield from _class_global_writes(child)
        return
    for statement in node.body:
        yield from _binding_writes(statement, names, annotation_targets_bind=False)


def _node_binding_writes(node: ast.AST) -> Iterator[str]:
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
        return iter((node.name,))
    if isinstance(node, (ast.Import, ast.ImportFrom)):
        return (alias.asname or alias.name.split(".")[0] for alias in node.names)
    if isinstance(
        node, (ast.ExceptHandler, ast.MatchAs, ast.MatchStar, ast.MatchMapping)
    ):
        bound_name = getattr(node, "name", getattr(node, "rest", None))
        if isinstance(bound_name, str):
            return iter((bound_name,))
    return iter(())


def _binding_writes(
    node: ast.AST,
    names: frozenset[str] | None = None,
    *,
    include_class_globals: bool = True,
    annotation_targets_bind: bool = True,
) -> Iterator[str]:
    # Nested bodies are local; definition headers and walrus expressions can
    # still bind the containing scope. Comprehension iteration targets are local.
    if isinstance(node, ast.Name):
        if isinstance(node.ctx, (ast.Store, ast.Del)) and (
            names is None or node.id in names
        ):
            yield node.id
        return
    if isinstance(node, ast.Constant) or not node._fields:
        return
    if isinstance(node, ast.ClassDef) and include_class_globals:
        # Class construction executes its body now. Explicit global writes
        # escape that namespace, including writes by immediately nested classes.
        yield from _class_global_writes(node)
    if isinstance(node, (ast.stmt, ast.ExceptHandler, ast.pattern)):
        direct = _node_binding_writes(node)
        yield from direct if names is None else filter(names.__contains__, direct)
    for child in _binding_write_children(node, annotation_targets_bind):
        # Loads and literal leaves cannot bind a name. Avoid opening a
        # recursive generator for each one, without skipping expressions
        # that could contain a named assignment.
        if (
            not child._fields
            or type(child) is ast.Constant
            or (type(child) is ast.Name and isinstance(child.ctx, ast.Load))
        ):
            continue
        yield from _binding_writes(
            child,
            names,
            include_class_globals=include_class_globals,
            annotation_targets_bind=annotation_targets_bind,
        )


def _binding_write_children(
    node: ast.AST, annotation_targets_bind: bool
) -> Iterator[ast.AST]:
    # Module/class annotation-only targets do not assign a name. Preserve
    # possible expression effects without assuming runtime annotation timing.
    children = _binding_children(node)
    if (
        not annotation_targets_bind
        and isinstance(node, ast.AnnAssign)
        and node.value is None
        and isinstance(node.target, ast.Name)
    ):
        # Keep the original remove-one semantics even for shared AST nodes.
        remaining = list(children)
        remaining.remove(node.target)
        return iter(remaining)
    return children


def _writes_name(
    node: ast.AST, name: str, *, annotation_targets_bind: bool = True
) -> bool:
    return any(
        bound == name
        for bound in _binding_writes(
            node, annotation_targets_bind=annotation_targets_bind
        )
    )


def _arguments_bind(arguments: ast.arguments, name: str) -> bool:
    positional = [*arguments.posonlyargs, *arguments.args, *arguments.kwonlyargs]
    positional.extend(
        arg for arg in (arguments.vararg, arguments.kwarg) if arg is not None
    )
    return any(argument.arg == name for argument in positional)


def python_reference_line(node: ast.expr) -> int:
    """Locate the referenced name, including the final component of a dotted access."""
    if isinstance(node, ast.Attribute) and node.end_lineno is not None:
        return node.end_lineno
    return node.lineno


def _call_uses_name(node: ast.Call, name: str) -> bool:
    target = node.func
    while isinstance(target, ast.Attribute):
        target = target.value
    return isinstance(target, ast.Name) and target.id == name


def _comprehension_body(
    node: ast.ListComp | ast.SetComp | ast.DictComp | ast.GeneratorExp,
) -> Iterator[ast.expr]:
    yield from (generator.iter for generator in node.generators[1:])
    yield from (
        condition for generator in node.generators for condition in generator.ifs
    )
    if isinstance(node, ast.DictComp):
        yield node.key
        yield node.value
    else:
        yield node.elt


_ExpressionCallScope = Literal["outer", "local", "uncertain"]


def _lambda_body_scope(
    node: ast.Lambda, name: str, scope: _ExpressionCallScope
) -> _ExpressionCallScope:
    if scope == "uncertain":
        return scope
    if _arguments_bind(node.args, name):
        return "local"
    # A walrus shadows the outer binding even before its assignment.
    return "uncertain" if _writes_name(node.body, name) else scope


def _expression_children(
    node: ast.AST, name: str, scope: _ExpressionCallScope
) -> Iterator[tuple[ast.AST, _ExpressionCallScope]]:
    """Evaluate defaults and the first iterable before entering expression scope."""
    if isinstance(node, ast.Lambda):
        for value in chain(node.args.defaults, node.args.kw_defaults):
            if value is not None:
                yield value, scope
        yield node.body, _lambda_body_scope(node, name, scope)
    elif isinstance(node, (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)):
        yield node.generators[0].iter, scope
        if scope != "uncertain" and any(
            _writes_name(generator.target, name) for generator in node.generators
        ):
            scope = "local"
        # Assigning to an attribute or subscript evaluates its receiver here.
        for value in chain(
            (generator.target for generator in node.generators),
            _comprehension_body(node),
        ):
            yield value, scope
    else:
        for child in _binding_children(node):
            yield child, scope


def _expression_call_scopes(
    node: ast.AST, name: str, line: int, scope: _ExpressionCallScope = "outer"
) -> Iterator[_ExpressionCallScope]:
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
        # Headers execute before publication. Decorators may precede the
        # declaration's own line, so inspect them before applying line bounds.
        if node.name == name:
            scope = "uncertain"
    else:
        start = getattr(node, "lineno", None)
        if start is not None and not start <= line <= (
            getattr(node, "end_lineno", None) or start
        ):
            return
    if (
        isinstance(node, ast.Call)
        and python_reference_line(node.func) == line
        and _call_uses_name(node, name)
    ):
        yield scope
    for child, child_scope in _expression_children(node, name, scope):
        yield from _expression_call_scopes(child, name, line, child_scope)


def python_expression_call_scope(
    snapshot: PythonAstSnapshot, source: str, name: str, line: int
) -> _ExpressionCallScope:
    """Distinguish expression-local receivers from unresolved shadowing.

    The compact index identifies calls by line. An outer and a local use of
    the same receiver on that line cannot separately qualify either call.
    """
    note_python_tree_use(snapshot.tree, "expression_scope")
    body = snapshot.tree.body
    if source:
        functions = python_source_functions(
            snapshot.function_definitions_by_qualname, source
        )
        if len(functions) != 1:
            return "uncertain"
        body = functions[0].body
    return python_body_call_scope(body, name, line)


def python_body_call_scope(
    body: list[ast.stmt], name: str, line: int
) -> _ExpressionCallScope:
    scopes: set[_ExpressionCallScope] = {
        scope
        for statement in body
        for scope in _expression_call_scopes(statement, name, line)
    }
    if len(scopes) > 1:
        return "uncertain"
    return scopes.pop() if scopes else "outer"


def python_source_functions(
    definitions: Mapping[str, tuple[ast.FunctionDef | ast.AsyncFunctionDef, ...]],
    source: str,
) -> tuple[ast.FunctionDef | ast.AsyncFunctionDef, ...]:
    """Match a lexical source occurrence only; a bare callee keeps its ambiguity."""
    qualname, line = symbol_occurrence_parts(source)
    functions = definitions.get(qualname, ())
    if line is not None:
        # A Python def cannot share a physical start line with another def.
        return tuple(function for function in functions if str(function.lineno) == line)
    return functions


def python_function_scope_binds(
    snapshot: PythonAstSnapshot,
    qualname: str,
    name: str,
    *,
    absolute_path: str,
) -> bool:
    """Preserve local/closure shadowing before admitting module import identity.

    Unrelated methods and nested bodies cannot rebind this callable's names.
    Duplicate declarations or an unknown callable scope remain unresolved.
    """
    definitions = snapshot.function_definitions_by_qualname
    parts = qualname.split(".")
    exports = None
    for depth in range(1, len(parts) + 1):
        functions = python_source_functions(definitions, ".".join(parts[:depth]))
        if not functions and depth < len(parts):
            continue
        if len(functions) != 1:
            return True
        function = functions[0]
        if _arguments_bind(function.args, name):
            note_receiver("parameter")
            return True
        if exports is None:
            exports = python_export_bindings(
                absolute_path, snapshot.identity, snapshot.tree
            )
        if exports.function_body_binds(function, name, snapshot=snapshot):
            return True
    return False


def _module_import_binding(node: ast.Import, name: str) -> PythonExportBinding | None:
    aliases = [
        alias
        for alias in node.names
        if (alias.asname or alias.name.split(".")[0]) == name
    ]
    if not aliases:
        return None
    targets = tuple(alias.name if alias.asname else name for alias in aliases)
    return PythonExportBinding(
        "module", targets, module_import=aliases[0] if len(aliases) == 1 else None
    )


def _statement_export_binding(
    node: ast.stmt, name: str, writes: frozenset[str] | None = None
) -> PythonExportBinding | None:
    if (
        isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
        and node.name == name
    ):
        return PythonExportBinding("local", declaration=node)
    if isinstance(node, ast.ImportFrom):
        kind, targets = _import_from_binding(node, name)
        return PythonExportBinding(kind, tuple(targets)) if targets else None
    if isinstance(node, ast.Import):
        return _module_import_binding(node, name)
    if writes is None:
        writes = frozenset(_binding_writes(node, annotation_targets_bind=False))
    # A compound statement can conditionally import any star-exported name.
    # Its wildcard write does not prove which module supplied this binding.
    if name not in writes and "*" not in writes:
        return None
    if _assignment_binds(node, name):
        return PythonExportBinding("local")
    return PythonExportBinding("ambiguous")


def assignment_name_targets(target: ast.AST) -> Iterator[ast.Name]:
    """Yield lexical names actually assigned, in Python target order."""
    if isinstance(target, ast.Name):
        yield target
    elif isinstance(target, ast.Starred):
        yield from assignment_name_targets(target.value)
    elif isinstance(target, (ast.Tuple, ast.List)):
        for child in target.elts:
            yield from assignment_name_targets(child)


def _assignment_target_binds(target: ast.AST, name: str) -> bool:
    return any(item.id == name for item in assignment_name_targets(target))


def _assignment_binds(node: ast.stmt, name: str) -> bool:
    if isinstance(node, getattr(ast, "TypeAlias", ())):
        target = getattr(node, "name", None)
        return isinstance(target, ast.AST) and _assignment_target_binds(target, name)
    if isinstance(node, ast.Assign):
        return any(_assignment_target_binds(target, name) for target in node.targets)
    if isinstance(node, ast.AugAssign) or (
        isinstance(node, ast.AnnAssign) and node.value is not None
    ):
        return _assignment_target_binds(node.target, name)
    return False


def python_class_export_binding(
    node: ast.ClassDef, name: str, *, before_line: int | None = None
) -> PythonExportBinding:
    # Source-only observations must see any mutation of the supplied AST.
    return PythonExportBindings(tuple(node.body), node).binding(
        name, before_line=before_line
    )


def python_class_node(
    tree: ast.Module | PythonExportBindings,
    qualname: str,
    *,
    require_unwrapped: bool = False,
) -> ast.ClassDef | None:
    """Qualify every component against the same source, including nested classes."""
    exports = (
        PythonExportBindings(tuple(tree.body)) if isinstance(tree, ast.Module) else tree
    )
    selected: ast.ClassDef | None = None
    for part in qualname.split("."):
        scope = exports if selected is None else exports.class_scope(selected)
        binding = scope.binding(part)
        if not isinstance(binding.declaration, ast.ClassDef) or (
            require_unwrapped and not binding.unwrapped_declaration
        ):
            return None
        selected = binding.declaration
    return selected


def python_class_member_binding(
    node: ast.ClassDef, name: str
) -> tuple[str, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef | None]:
    """Expose the same ordered binding rule inside one declared class scope."""
    binding = python_class_export_binding(node, name)
    return binding.kind, binding.declaration


def python_function_body_binds(
    node: ast.FunctionDef | ast.AsyncFunctionDef, name: str
) -> bool:
    """Observe writes in the body separately from formal argument bindings."""
    return any(_writes_name(statement, name) for statement in node.body)


def python_import_target(node: ast.ImportFrom, name: str) -> str:
    """One spelling for indexed and qualified relative import evidence."""
    prefix = "." * node.level + (node.module or "")
    return f"{prefix}.{name}" if node.module else f"{prefix}{name}"


def _import_from_binding(
    node: ast.ImportFrom, exported_name: str
) -> tuple[str, list[str]]:
    targets: list[str] = []
    star = False
    for alias in node.names:
        if alias.name == "*":
            star = True
            name = exported_name
        elif (alias.asname or alias.name) == exported_name:
            name = alias.name
        else:
            continue
        target = python_import_target(node, name)
        if target:
            targets.append(target)
    return "star" if star else "reexport", list(dict.fromkeys(targets))


def python_import_alias_targets(tree: ast.Module, name: str) -> list[tuple[str, str]]:
    """Nominate at most seventeen explicit top-level imported alias bindings."""
    rows: list[tuple[str, str]] = []
    for node in tree.body:
        if not isinstance(node, ast.ImportFrom):
            continue
        for alias in node.names:
            if alias.name == name:
                rows.append(
                    (alias.asname or alias.name, python_import_target(node, name))
                )
                if len(rows) == 17:
                    return rows
    return rows


class AllExportStatus(Enum):
    """Distinguish implicit exports from an explicitly unprovable declaration."""

    ABSENT = "absent"
    UNKNOWN = "unknown"


def static_all_exports(tree: ast.Module) -> list[str] | AllExportStatus:
    """Interpret supported top-level ``__all__`` declarations in source order.

    Unknown declarations and deletion are terminal: a later assignment cannot
    restore authority. Only ABSENT permits the caller's implicit-symbol fallback.
    This parser reads syntax only; the caller owns repository identity/freshness.
    """
    exports: list[str] | AllExportStatus = AllExportStatus.ABSENT
    receivers: set[str] | None = None
    for node in tree.body:
        assigned = _all_assignment(node)
        if assigned is not None:
            names = static_string_names(assigned)
            if names is None:
                return AllExportStatus.UNKNOWN
            exports = names
            # Only mutable literal collections can change through another name.
            receivers = (
                _direct_store_names(node)
                if isinstance(assigned, (ast.List, ast.Set))
                else None
            )
        else:
            if receivers is not None:
                _add_possible_aliases(node, receivers)
            exports = _all_statement_exports(node, exports, receivers)
            if exports is AllExportStatus.UNKNOWN:
                return exports
            if receivers is not None:
                _discard_fresh_bindings(node, receivers)
    return exports


def _other_name_target(target: ast.expr, name: str) -> bool:
    """A plain sibling store may unpack names, but must not rebind the selected name."""
    if isinstance(target, ast.Name):
        return target.id != name
    if isinstance(target, ast.Starred):
        return _other_name_target(target.value, name)
    return isinstance(target, (ast.Tuple, ast.List)) and all(
        _other_name_target(item, name) for item in target.elts
    )


def _all_assignment(node: ast.stmt, name: str = "__all__") -> ast.expr | None:
    match node:
        case ast.Assign(targets=targets, value=value) if any(
            isinstance(t, ast.Name) and t.id == name for t in targets
        ):
            # Each target receives the same value, in order. A computed store
            # can mutate that value and nested unpacking can replace __all__.
            if all(
                isinstance(target, ast.Name) or _other_name_target(target, name)
                for target in targets
            ):
                return value
        case ast.AnnAssign(target=ast.Name(id=identifier), value=value) if (
            identifier == name
        ):
            return value
    return None


def _direct_store_names(node: ast.AST) -> set[str]:
    if isinstance(node, ast.Assign):
        return {target.id for target in node.targets if isinstance(target, ast.Name)}
    if (
        isinstance(node, ast.AnnAssign)
        and isinstance(node.target, ast.Name)
        and node.value is not None
    ):
        return {node.target.id}
    return set()


def _add_possible_aliases(statement: ast.stmt, receivers: set[str]) -> None:
    """A possible name transfer can weaken membership, never establish it."""
    if isinstance(statement, (ast.Assign, ast.AnnAssign)):
        if isinstance(statement.value, ast.Name) and statement.value.id in receivers:
            receivers.update(_direct_store_names(statement))
        return
    compounds = (
        ast.If,
        ast.For,
        ast.AsyncFor,
        ast.While,
        ast.With,
        ast.AsyncWith,
        ast.Try,
        ast.TryStar,
        ast.Match,
    )
    if not isinstance(statement, compounds):
        return
    # Union possible transfers inside the compound without choosing branches
    # or assuming a loop ran just once. Nested declaration bodies stay local.
    transfers: dict[str, set[str]] = {}
    for child in _binding_nodes(statement):
        if isinstance(child, (ast.Assign, ast.AnnAssign)) and isinstance(
            child.value, ast.Name
        ):
            transfers.setdefault(child.value.id, set()).update(
                _direct_store_names(child)
            )
    pending = list(transfers.keys() & receivers)
    while pending:
        new = transfers.pop(pending.pop(), set()) - receivers
        receivers.update(new)
        pending.extend(new & transfers.keys())


def _discard_fresh_bindings(statement: ast.stmt, receivers: set[str]) -> None:
    # Conditional stores cannot detach an alias on every path.
    if isinstance(statement, (ast.Assign, ast.AnnAssign)) and isinstance(
        statement.value, (ast.List, ast.Dict, ast.Set, ast.Tuple, ast.Constant)
    ):
        for name in _direct_store_names(statement) & receivers:
            if _all_assignment(statement, name) is not None:
                receivers.remove(name)


def _all_statement_exports(
    node: ast.stmt, exports: list[str] | AllExportStatus, receivers: set[str] | None
) -> list[str] | AllExportStatus:
    match node:
        case ast.AugAssign(target=ast.Name(id="__all__"), op=op, value=value):
            if not isinstance(op, ast.Add):
                return AllExportStatus.UNKNOWN
            return _extend_all_exports(exports, value)
        case ast.Expr(
            value=ast.Call(
                func=ast.Attribute(value=ast.Name(id="__all__"), attr=method)
            ) as call
        ) if method in {"append", "extend"}:
            return _call_all_exports(exports, call, method)
    if _writes_name(
        node, "__all__", annotation_targets_bind=False
    ) or _mutates_module_all(node, receivers):
        return AllExportStatus.UNKNOWN
    return exports


def _export_mutation_receiver(node: ast.AST) -> str | None:
    match node:
        case ast.AugAssign(target=ast.Name(id=name)):
            return name
        case ast.Subscript(value=ast.Name(id=name), ctx=ast.Store() | ast.Del()):
            return name
        case ast.Call(func=ast.Attribute(value=ast.Name(id=name), attr=method)):
            # The supported unconditional append/extend cases have already
            # been consumed. Do not execute other methods to derive membership.
            return name if method not in {"copy", "count", "index"} else None
    return None


def _all_value_children(node: ast.AST) -> Iterator[ast.AST]:
    discarded: ast.AST | None = None
    if isinstance(node, ast.Expr):
        discarded = node.value
    elif isinstance(node, (ast.If, ast.While, ast.Assert)):
        discarded = node.test
    for child in _binding_children(node):
        if child is discarded:
            # Discarding or truth-testing a generator only constructs its
            # outermost iterable. Stored or passed generators can be consumed.
            while isinstance(child, ast.GeneratorExp):
                child = child.generators[0].iter
        yield child


def _mutates_module_all(
    node: ast.AST, module_receivers: set[str] | None, visible: set[str] | None = None
) -> bool:
    if visible is None:
        visible = module_receivers or {"__all__"}
    if _export_mutation_receiver(node) in visible:
        return True
    if isinstance(node, ast.ClassDef) and _class_mutates_module_all(
        node, module_receivers
    ):
        return True
    if isinstance(node, (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)):
        # Only the first iterable reads the enclosing class namespace.
        return (
            _mutates_module_all(node.generators[0].iter, module_receivers, visible)
            or any(
                _mutates_module_all(g.target, module_receivers) for g in node.generators
            )
            or any(
                _mutates_module_all(expr, module_receivers)
                for expr in _comprehension_body(node)
            )
        )
    return any(
        _mutates_module_all(child, module_receivers, visible)
        for child in _all_value_children(node)
    )


def _class_mutates_module_all(
    node: ast.ClassDef, module_receivers: set[str] | None
) -> bool:
    # A fresh class-local container is independent of module membership.
    module_names = module_receivers or {"__all__"}
    visible = set(module_names)
    globals_in_class = _class_global_names(node) if module_receivers is not None else ()
    for statement in node.body:
        rebinds = module_names.intersection(
            _binding_writes(statement, annotation_targets_bind=False)
        )
        # A simple augmented assignment reads the previous class-local
        # receiver. Its right-hand expression can still affect the module.
        if (
            isinstance(statement, ast.AugAssign)
            and isinstance(statement.target, ast.Name)
            and statement.target.id not in visible
        ):
            expression = statement.value
        else:
            expression = statement
        visible.update(rebinds)
        if module_receivers is not None:
            _add_possible_aliases(statement, visible)
            # Only explicit global bindings can publish a receiver outside
            # this class namespace. A possible store does not prove a detach.
            module_receivers.update(
                name for name in globals_in_class if name in visible
            )
        if _mutates_module_all(expression, module_receivers, visible):
            return True
        _discard_fresh_bindings(statement, visible)
    return False


def _extend_all_exports(
    exports: list[str] | AllExportStatus, value: ast.expr
) -> list[str] | AllExportStatus:
    names = static_string_names(value)
    if not isinstance(exports, list) or names is None:
        return AllExportStatus.UNKNOWN
    exports.extend(names)
    return exports


def _call_all_exports(
    exports: list[str] | AllExportStatus, call: ast.Call, method: str
) -> list[str] | AllExportStatus:
    if not isinstance(exports, list) or call.keywords or len(call.args) != 1:
        return AllExportStatus.UNKNOWN
    if method == "extend":
        return _extend_all_exports(exports, call.args[0])
    arg = call.args[0]
    if not isinstance(arg, ast.Constant) or not isinstance(arg.value, str):
        return AllExportStatus.UNKNOWN
    exports.append(arg.value)
    return exports
