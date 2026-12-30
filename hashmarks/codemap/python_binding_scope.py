"""Lexical scope qualification over an already admitted Python AST.

The existing export owner supplies Python's binding-write semantics. This
operation-local index does not parse, read files, or resolve repository imports.
"""

from __future__ import annotations

import ast
import re
import sys
from bisect import bisect_right
from collections import defaultdict
from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from enum import Enum
from itertools import chain
from time import perf_counter_ns
from typing import TYPE_CHECKING
from weakref import ReferenceType, ref

from hashmarks.python_ast_cache import known_python_children

from .python_exports import (
    BodyWrites,
    _binding_children,
    _binding_nodes,
    _binding_writes,
    _node_binding_writes,
    current_export_costs,
)
from .source_binding_contract import (
    MAX_ALIAS_DEPTH,
    MAX_BINDING_NODES,
    BindingObservationBound,
)

if TYPE_CHECKING:
    from hashmarks.python_ast_cache import PythonAstSnapshot, PythonSourceSnapshot

FunctionNode = ast.FunctionDef | ast.AsyncFunctionDef | ast.Lambda
SubmoduleImport = tuple[str, tuple[int, int] | None]
_BuiltinPath = Callable[[ast.expr], tuple[str, ...] | None]
_ScopeNames = set[str] | frozenset[str]
_FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)
_COMPREHENSIONS = (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)


def _count_node_type(counts: dict[str, int], node: ast.AST) -> None:
    # Restrict labels to the native grammar. Never report custom class names.
    kind = type(node)
    name = kind.__name__ if getattr(ast, kind.__name__, None) is kind else "other"
    counts[name] = counts.get(name, 0) + 1


class _Missing(Enum):
    """Why a direct entry has no complete visitor write list."""

    DEFERRED = "invalidated"
    ANNOTATION = "annotation_only"
    CLASS = "class_globals"
    COMPREHENSION = "comprehension"
    EXCEPTION = "exception_handler"
    MATCH = "pattern_match"


@dataclass(slots=True)
class _RescanCosts:
    entries: int = 0
    empty: int = 0
    writes: int = 0
    elapsed_ns: int = 0
    by_entry_type: dict[str, int] = field(default_factory=dict)
    by_scope: dict[str, int] = field(default_factory=dict)

    def measure(
        self, statement: ast.AST, scope: str, names: Iterator[str]
    ) -> Iterator[str]:
        # Include consumption of the lazy write stream. Never drain it early.
        started = perf_counter_ns()
        writes = 0
        for name in names:
            writes += 1
            yield name
        self.elapsed_ns += perf_counter_ns() - started
        self.entries += 1
        self.empty += writes == 0
        self.writes += writes
        _count_node_type(self.by_entry_type, statement)
        self.by_scope[scope] = self.by_scope.get(scope, 0) + 1

    def record(self) -> dict[str, object]:
        return {
            "entries": self.entries,
            "empty": self.empty,
            "writes": self.writes,
            "seconds": self.elapsed_ns / 1e9,
            "by_entry_type": dict(sorted(self.by_entry_type.items())),
            "by_scope": dict(sorted(self.by_scope.items())),
        }


@dataclass(slots=True)
class _EntrySites:
    """Occurrences grouped by direct entry position during a single scope visit."""

    classes: dict[int, tuple[int, int]] = field(default_factory=dict)
    handlers: dict[int, tuple[int, int]] = field(default_factory=dict)
    annotations: dict[int, tuple[int, int]] = field(default_factory=dict)


@dataclass(slots=True)
class _EntryCosts:
    """Count syntax occurrences separately from the entries that own them."""

    visits: int = 0
    named: int = 0
    visitor_entries: int = 0
    visitor_writes: int = 0
    visitor_empty: int = 0
    supplied_entries: int = 0
    rescans: dict[str, int] = field(default_factory=dict)

    def record_entries(
        self, entries: list[_BodyEntry], sites: dict[int, tuple[int, int]]
    ) -> None:
        for position, (visits, named) in sites.items():
            self.visits += visits
            self.named += named
            _, observed = entries[position]
            if isinstance(observed, list):
                self.visitor_entries += 1
                self.visitor_writes += len(observed)
                self.visitor_empty += not observed
            elif isinstance(observed, _Missing):
                self.rescans[observed.value] = self.rescans.get(observed.value, 0) + 1
            else:
                self.supplied_entries += 1

    def record(self, *, named_key: str = "named") -> dict[str, object]:
        return {
            "visits": self.visits,
            named_key: self.named,
            "visitor_entries": self.visitor_entries,
            "visitor_writes": self.visitor_writes,
            "visitor_empty": self.visitor_empty,
            "supplied_entries": self.supplied_entries,
            "rescans_by_reason": dict(sorted(self.rescans.items())),
        }


@dataclass(slots=True)
class _ScopeCosts:
    line_indexes: int = 0
    line_bytes: int = 0
    line_index_ns: int = 0
    universal_indexes: int = 0
    builds: int = 0
    bounded: int = 0
    nodes: int = 0
    scopes: int = 0
    reused_entries: int = 0
    rescans: dict[str, _RescanCosts] = field(default_factory=dict)
    comprehension_resumes: int = 0
    classes: _EntryCosts = field(default_factory=_EntryCosts)
    nested_class_declarations: int = 0
    writing_classes: int = 0
    class_global_bindings: int = 0
    exception_handlers: _EntryCosts = field(default_factory=_EntryCosts)
    annotation_only: dict[str, _EntryCosts] = field(default_factory=dict)
    visitor_from_export: int = 0
    visitor_from_function: int = 0
    visitor_writes_saved: int = 0
    visitor_empty_reuses: int = 0
    visitor_duplicate_writes: int = 0
    visitor_invalidated: int = 0
    visitor_ordered_exports: int = 0
    function_reuses: int = 0
    function_empty_reuses: int = 0
    function_duplicate_writes: int = 0
    function_reuses_by_type: dict[str, int] = field(default_factory=dict)
    export_reuses: int = 0
    export_reuses_by_type: dict[str, int] = field(default_factory=dict)
    handler_lookups: int = 0
    generic_walks_by_type: dict[str, int] = field(default_factory=dict)
    elapsed_ns: int = 0

    @property
    def rescanned_entries(self) -> int:
        return sum(row.entries for row in self.rescans.values())

    @property
    def generic_walks(self) -> int:
        return sum(self.generic_walks_by_type.values())

    def record_build(self, nodes: int, scopes: int, started: int) -> None:
        self.builds += 1
        self.nodes += nodes
        self.scopes += scopes
        self.elapsed_ns += perf_counter_ns() - started

    def record_visitor_reuse(
        self, names: tuple[str, ...] | frozenset[str], *, module: bool
    ) -> None:
        if module:
            self.visitor_from_export += 1
            self.visitor_ordered_exports += len(names) > 1
        else:
            self.visitor_from_function += 1
        self.visitor_writes_saved += len(names)
        self.visitor_empty_reuses += not names
        if len(names) > 1:
            self.visitor_duplicate_writes += len(names) - len(set(names))

    def record_entries(
        self, entries: list[_BodyEntry], kind: str, sites: _EntrySites | None
    ) -> None:
        if sites is not None:
            self.classes.record_entries(entries, sites.classes)
            self.exception_handlers.record_entries(entries, sites.handlers)
            if sites.annotations:
                if kind not in self.annotation_only:
                    self.annotation_only[kind] = _EntryCosts()
                self.annotation_only[kind].record_entries(entries, sites.annotations)
        for _, observed in entries:
            if type(observed) is list:
                self.reused_entries += 1
            elif observed is _Missing.DEFERRED:
                self.visitor_invalidated += 1

    def record_function_reuse(self, statement: ast.AST, names: tuple[str, ...]) -> None:
        self.function_reuses += 1
        _count_node_type(self.function_reuses_by_type, statement)
        if not names:
            self.function_empty_reuses += 1
        elif len(names) > 1:
            self.function_duplicate_writes += len(names) - len(set(names))

    def record(self) -> dict[str, object]:
        record: dict[str, object] = {
            "line_indexes": self.line_indexes,
            "line_bytes": self.line_bytes,
            "line_index_seconds": self.line_index_ns / 1e9,
            "universal_indexes": self.universal_indexes,
            "builds": self.builds,
            "bounded": self.bounded,
            "nodes": self.nodes,
            "scopes": self.scopes,
            "reused_entries": self.reused_entries,
            "rescanned_entries": self.rescanned_entries,
            "rescan_seconds": sum(row.elapsed_ns for row in self.rescans.values())
            / 1e9,
            "comprehension_resumes": self.comprehension_resumes,
            "export_reuses": self.export_reuses,
            "visitor_from_export": self.visitor_from_export,
            "visitor_from_function": self.visitor_from_function,
            "visitor_writes_saved": self.visitor_writes_saved,
            "visitor_empty_reuses": self.visitor_empty_reuses,
            "visitor_duplicate_writes": self.visitor_duplicate_writes,
            "visitor_invalidated": self.visitor_invalidated,
            "visitor_ordered_exports": self.visitor_ordered_exports,
            "function_reuses": self.function_reuses,
            "function_empty_reuses": self.function_empty_reuses,
            "function_duplicate_writes": self.function_duplicate_writes,
            "handler_lookups": self.handler_lookups,
            "generic_walks": self.generic_walks,
            "seconds": self.elapsed_ns / 1e9,
        }
        if self.classes.visits:
            record["class_globals"] = {
                **self.classes.record(named_key="with_declarations"),
                "with_nested_declarations": self.nested_class_declarations,
                "with_global_writes": self.writing_classes,
                "global_bindings": self.class_global_bindings,
            }
        if self.annotation_only:
            record["annotation_only"] = {
                kind: row.record() for kind, row in sorted(self.annotation_only.items())
            }
        if self.exception_handlers.visits:
            record["exception_handlers"] = self.exception_handlers.record()
        if self.rescanned_entries:
            record["rescans_by_reason"] = {
                name: row.record()
                for name, row in sorted(self.rescans.items())
                if row.entries
            }
        if self.function_reuses_by_type:
            record["function_reuses_by_type"] = dict(
                sorted(self.function_reuses_by_type.items())
            )
        if self.export_reuses_by_type:
            record["export_reuses_by_type"] = dict(
                sorted(self.export_reuses_by_type.items())
            )
        if self.generic_walks_by_type:
            record["generic_walks_by_type"] = dict(
                sorted(self.generic_walks_by_type.items())
            )
        return record


_scope_costs: ContextVar[_ScopeCosts | None] = ContextVar(
    "python_scope_costs", default=None
)


@contextmanager
def observe_scope_costs() -> Iterator[_ScopeCosts]:
    """Count work in one observation, including partial visits at the syntax bound."""
    costs = _ScopeCosts()
    token = _scope_costs.set(costs)
    try:
        yield costs
    finally:
        _scope_costs.reset(token)


@dataclass(frozen=True, slots=True)
class PythonBindingSource:
    """Key detached binding facts by exact source, grammar and observation bound."""

    syntax_key: tuple[str, bytes]
    node_bound: int
    # Borrow the caller's stable read or admitted tree only on a miss.
    # Neither the key nor the facts may extend its lifetime.
    snapshot: ReferenceType[PythonAstSnapshot | PythonSourceSnapshot] = field(
        compare=False, repr=False
    )

    @classmethod
    def from_snapshot(
        cls, snapshot: PythonAstSnapshot | PythonSourceSnapshot
    ) -> PythonBindingSource | None:
        key = snapshot.syntax_key
        if key is None:
            return None
        return cls(key, MAX_BINDING_NODES, ref(snapshot))


def binding_line_offsets(raw: bytes) -> list[int]:
    """Keep UTF-8 byte columns and count CRLF as one physical line ending."""
    costs = _scope_costs.get()
    started = perf_counter_ns() if costs is not None else 0
    universal = b"\r" in raw
    pattern = rb"\r\n?|\n" if universal else rb"\n"
    offsets = [0, *(match.end() for match in re.finditer(pattern, raw))]
    if costs is not None:
        costs.line_indexes += 1
        costs.line_bytes += len(raw)
        costs.universal_indexes += int(universal)
        costs.line_index_ns += perf_counter_ns() - started
    return offsets


def _record_scope_names(names: _ScopeNames, additions: Iterable[str]) -> set[str]:
    """Allocate mutable scope sets only when a declaration needs one."""
    result = names if isinstance(names, set) else set(names)
    result.update(additions)
    return result


@dataclass(eq=False, slots=True)
class PythonScope:
    node: ast.AST
    kind: str
    name: str | None
    parent: PythonScope | None = None
    defining: PythonScope | None = None
    bindings: dict[str, PythonBinding] = field(default_factory=dict)
    globals: _ScopeNames = frozenset()
    nonlocals: _ScopeNames = frozenset()
    external_writes: _ScopeNames = frozenset()
    possible_namespace_aliases: _ScopeNames = frozenset()
    star_import: bool = False
    dynamic_namespace: bool = False
    invalid_declarations: _ScopeNames = frozenset()


@dataclass(frozen=True, slots=True)
class PythonBinding:
    name: str
    node: ast.AST
    scope: PythonScope
    kind: str
    value: ast.AST | None = None
    imported: ast.Import | ast.ImportFrom | None = None
    reason: str | None = None
    writes: tuple[tuple[ast.stmt, PythonBinding | None], ...] = field(
        default=(), repr=False, compare=False
    )

    def published_after(self, node: ast.Name, scope: PythonScope) -> bool:
        """Only immediate reads require the source binding to precede the read."""
        while scope is not self.scope:
            if scope.kind == "function" or scope.parent is None:
                return False
            scope = scope.parent
        position = (
            (
                getattr(self.node, "end_lineno", 0),
                getattr(self.node, "end_col_offset", 0),
            )
            if self.kind == "declaration"
            else (getattr(self.node, "lineno", 0), getattr(self.node, "col_offset", 0))
        )
        return position > (node.lineno, node.col_offset)

    def mutation_operand(self, node: ast.Name, scope: PythonScope) -> PythonBinding:
        """Recover only a completed direct binding in the same suite as this read."""
        if not self.writes or self.scope is not scope:
            return self
        position = (node.lineno, node.col_offset)
        index = bisect_right(
            self.writes, position, key=lambda row: (row[0].lineno, row[0].col_offset)
        )
        if not index:
            return self
        statement, binding = self.writes[index - 1]
        if (
            binding is None
            or statement.end_lineno is None
            or statement.end_col_offset is None
        ):
            return self
        if (statement.end_lineno, statement.end_col_offset) > position:
            return self
        return binding


def annotations_are_deferred(tree: ast.Module) -> bool:
    """Whether this module's annotations are separate from definition-time evaluation."""
    if sys.version_info >= (3, 14):
        return True
    start = 1 if ast.get_docstring(tree, clean=False) is not None else 0
    for index in range(start, len(tree.body)):
        node = tree.body[index]
        if (
            not isinstance(node, ast.ImportFrom)
            or node.module != "__future__"
            or node.level
        ):
            break
        if any(alias.name == "annotations" for alias in node.names):
            return True
    return False


def definition_time_expressions(
    node: ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef, *, deferred: bool
) -> Iterator[ast.AST]:
    """Keep evaluated defaults, decorators and bases in their defining scope."""
    for field, value in ast.iter_fields(node):
        # PEP 695/696 bounds, constraints and parameter defaults evaluate on access.
        if field in {"body", "type_params"} or (deferred and field == "returns"):
            continue
        if deferred and isinstance(value, ast.arguments):
            yield from value.defaults
            yield from (default for default in value.kw_defaults if default is not None)
        elif isinstance(value, list):
            yield from (item for item in value if isinstance(item, ast.AST))
        elif isinstance(value, ast.AST):
            yield value


def annotated_assignment_expressions(
    node: ast.AnnAssign, scope: ast.AST | None, *, deferred: bool
) -> Iterator[ast.expr]:
    """Expose possible evaluated expressions separately from annotation evidence."""
    yield node.target
    if node.value is not None:
        yield node.value
    # A function's local variable annotation never evaluates its expression.
    if not deferred and isinstance(scope, (ast.ClassDef, ast.Module)):
        yield node.annotation


def unfiltered_literal_comprehension(
    node: ast.AST, *, simple_targets: bool = False
) -> bool:
    """An eager comprehension whose iterables contain explicit literal members."""
    return isinstance(node, (ast.ListComp, ast.SetComp, ast.DictComp)) and all(
        not generator.is_async
        and not generator.ifs
        and (not simple_targets or isinstance(generator.target, ast.Name))
        and isinstance(generator.iter, (ast.List, ast.Tuple, ast.Set))
        and bool(generator.iter.elts)
        and all(isinstance(item, ast.Constant) for item in generator.iter.elts)
        for generator in node.generators
    )


def visit_discarded_value(value: ast.expr, visit: Callable[[ast.AST], object]) -> None:
    """Visit construction-time inputs when a lambda or generator is discarded."""
    if isinstance(value, ast.Lambda):
        for _parameter, default in function_defaults(value):
            visit_discarded_value(default, visit)
    elif isinstance(value, ast.GeneratorExp):
        visit_discarded_value(value.generators[0].iter, visit)
    else:
        visit(value)


class PythonReferenceVisitor(ast.NodeVisitor):
    """Observe expressions that can contribute call and verifier references."""

    def visit_Expr(self, node: ast.Expr) -> None:
        visit_discarded_value(node.value, self.visit)

    def visit_Assert(self, node: ast.Assert) -> None:
        if isinstance(node.test, (ast.Lambda, ast.GeneratorExp)):
            # Both object types are truthy. Testing truth neither consumes them
            # nor evaluates the assertion's failure message.
            visit_discarded_value(node.test, self.visit)
        else:
            self.generic_visit(node)


def function_parameters(node: FunctionNode) -> list[ast.arg]:
    arguments = node.args
    return [
        *arguments.posonlyargs,
        *arguments.args,
        *arguments.kwonlyargs,
        *(arg for arg in (arguments.vararg, arguments.kwarg) if arg is not None),
    ]


def function_defaults(node: FunctionNode) -> list[tuple[ast.arg, ast.expr]]:
    arguments = node.args
    positional = [*arguments.posonlyargs, *arguments.args]
    defaults = list(
        zip(
            positional[len(positional) - len(arguments.defaults) :],
            arguments.defaults,
            strict=True,
        )
    )
    defaults.extend(
        (parameter, value)
        for parameter, value in zip(
            arguments.kwonlyargs, arguments.kw_defaults, strict=True
        )
        if value is not None
    )
    return defaults


def _enclosing(scope: PythonScope) -> PythonScope:
    """Functions, lambdas and comprehensions never close over class namespaces."""
    while scope.kind == "class" and scope.parent is not None:
        scope = scope.parent
    return scope


def _scope_body(scope: PythonScope) -> list[ast.AST]:
    node = scope.node
    if isinstance(
        node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)
    ):
        return list(node.body)
    if isinstance(node, ast.Lambda):
        return [node.body]
    if isinstance(node, _COMPREHENSIONS):
        return [
            *(generator.iter for generator in node.generators[1:]),
            *(
                condition
                for generator in node.generators
                for condition in generator.ifs
            ),
            *(
                (node.key, node.value)
                if isinstance(node, ast.DictComp)
                else (node.elt,)
            ),
        ]
    return []


def _statement_candidates(node: ast.AST, scope: PythonScope) -> list[PythonBinding]:
    if isinstance(node, (ast.Import, ast.ImportFrom)):
        return [
            PythonBinding(
                alias.asname or alias.name.split(".")[0],
                alias,
                scope,
                "import",
                imported=node,
            )
            for alias in node.names
            if alias.name != "*"
        ]
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
        return [PythonBinding(node.name, node, scope, "declaration")]
    if isinstance(node, getattr(ast, "TypeAlias", ())):
        name = getattr(node, "name", None)
        if isinstance(name, ast.Name):
            return [PythonBinding(name.id, node, scope, "type-alias")]
    if isinstance(node, ast.Assign):
        return [
            PythonBinding(target.id, target, scope, "alias", value=node.value)
            for target in node.targets
            if isinstance(target, ast.Name)
        ]
    if (
        isinstance(node, ast.AnnAssign)
        and isinstance(node.target, ast.Name)
        and node.value is not None
    ):
        return [
            PythonBinding(node.target.id, node.target, scope, "alias", value=node.value)
        ]
    return []


def _scope_parameters(scope: PythonScope) -> list[PythonBinding]:
    if isinstance(scope.node, _FUNCTIONS):
        return [
            PythonBinding(arg.arg, arg, scope, "parameter")
            for arg in function_parameters(scope.node)
        ]
    if isinstance(scope.node, _COMPREHENSIONS):
        return [
            PythonBinding(name, generator.target, scope, "parameter")
            for generator in scope.node.generators
            for name in _binding_writes(generator.target)
        ]
    return []


def _mutation_sites(
    statements: list[ast.AST], candidates: list[tuple[ast.AST, PythonBinding]]
) -> tuple[tuple[ast.stmt, PythonBinding | None], ...]:
    # Other writes, including del and conditional assignments, cut off an
    # earlier origin. They cannot themselves prove a replacement receiver.
    direct = {stmt: b for stmt, b in candidates if b.kind in {"alias", "import"}}
    if not direct:
        return ()
    return tuple(
        (stmt, direct.get(stmt)) for stmt in statements if isinstance(stmt, ast.stmt)
    )


_BodyEntry = tuple[ast.AST, list[str] | tuple[str, ...] | frozenset[str] | _Missing]


def _visitor_sources(
    tree: ast.Module, collector: BodyWrites
) -> dict[ast.AST, dict[int, ast.AST]]:
    # Eligibility only. Never read names or construct an export index here.
    sources: dict[ast.AST, dict[int, ast.AST]] = {}
    if (module := collector.module_fallbacks(tree)) is not None:
        index, flags, ordered = module
        sources[tree] = {
            i: stmt for i, stmt in enumerate(index.body) if flags[i] or i in ordered
        }
    if (rows := collector.function_fallbacks(tree)) is not None:
        for owner, position, original, _ in rows.rows:
            function, statement = owner(), original()
            if function is not None and statement is not None:
                sources.setdefault(function, {})[position] = statement
    return sources


def _reuse_module_fallbacks(
    tree: ast.Module,
    entries: list[_BodyEntry],
    collector: BodyWrites,
    costs: _ScopeCosts | None,
) -> None:
    source = collector.module_fallbacks(tree)
    if source is None or len(tree.body) != len(entries):
        return
    index, flags, ordered = source
    for i, (statement, observed) in enumerate(entries):
        original = index.body[i]
        if original is not statement or not (flags[i] or i in ordered):
            continue
        if observed is _Missing.DEFERRED:
            names = index.writes[original] if flags[i] else ordered[i]
            entries[i] = statement, names
            if costs is not None:
                costs.record_visitor_reuse(names, module=True)
        elif isinstance(observed, _Missing) and flags[i]:
            entries[i] = statement, index.writes[original]
            if costs is not None:
                costs.export_reuses += 1
                _count_node_type(costs.export_reuses_by_type, statement)


def _rescan_writes(
    statement: ast.AST, scope: str, reason: _Missing, annotations: bool
) -> Iterator[str]:
    names = _binding_writes(statement, annotation_targets_bind=annotations)
    costs = _scope_costs.get()
    if costs is None:
        return names
    row = costs.rescans.get(reason.value)
    if row is None:
        row = costs.rescans[reason.value] = _RescanCosts()
    return row.measure(statement, scope, names)


def _scope_bindings(
    scope: PythonScope,
    entries: list[_BodyEntry],
    collector: BodyWrites | None = None,
) -> None:
    writes: dict[str, list[ast.AST]] = defaultdict(list)
    candidates: dict[str, list[tuple[ast.AST, PythonBinding]]] = defaultdict(list)
    costs = current_export_costs()
    annotations = scope.kind not in {"module", "class"}
    for statement, observed in entries:
        # A deferred entry without a live source must take the full walk.
        names = (
            _rescan_writes(statement, scope.kind, observed, annotations)
            if isinstance(observed, _Missing)
            else observed
        )
        if costs is not None and type(observed) not in (tuple, frozenset):
            names = costs.writes.entry(
                scope.node,
                statement,
                "visitor" if type(observed) is list else "fallback",
                (True, annotations),
                names,
            )
        for name in names:
            writes[name].append(statement)
        for binding in _statement_candidates(statement, scope):
            candidates[binding.name].append((statement, binding))
    # The complete direct body has been consumed, including fallback walks.
    # Parameters alone must not count as assignments to self/cls.
    if collector is not None:
        collector.capture(scope.node, writes, entries)
    for binding in _scope_parameters(scope):
        writes[binding.name].append(binding.node)
        candidates[binding.name].append((binding.node, binding))
    for name, sites in writes.items():
        scope.bindings[name] = _site_binding(scope, name, sites, candidates[name])


def _site_binding(
    scope: PythonScope,
    name: str,
    sites: list[ast.AST],
    selected: list[tuple[ast.AST, PythonBinding]],
) -> PythonBinding:
    if len(sites) == 1 and len(selected) == 1:
        return selected[0][1]
    competing = len(sites) > 1
    return PythonBinding(
        name,
        selected[0][1].node if selected else scope.node,
        scope,
        "unknown",
        reason="competing-bindings"
        if competing
        else "conditional-or-unsupported-binding",
        writes=_mutation_sites(sites, selected) if competing else (),
    )


def _immediate_names(node: ast.AST) -> Iterator[ast.Name]:
    # Definitions can carry lazy annotations, type parameter bounds and
    # defaults. A later evaluation need not see the dictionary bound here.
    if isinstance(node, (*_FUNCTIONS, *_COMPREHENSIONS, ast.ClassDef)) or isinstance(
        node, getattr(ast, "TypeAlias", ())
    ):
        return
    if isinstance(node, ast.Name):
        yield node
    else:
        for child in _binding_children(node):
            yield from _immediate_names(child)


def _branch_dictionary_reads(statements: list[ast.stmt]) -> Iterator[ast.Name]:
    """Names read after a direct dictionary display in this arm only."""
    local: set[str] = set()
    for statement in statements:
        if local:
            # Check the whole statement first. Its RHS may rebind the target
            # before a store, or a later loop iteration may see another value.
            local.difference_update(_binding_writes(statement))
            yield from (
                node for node in _immediate_names(statement) if node.id in local
            )
        if isinstance(statement, ast.Assign) and len(statement.targets) == 1:
            target = statement.targets[0]
        elif isinstance(statement, ast.AnnAssign):
            target = statement.target
        else:
            continue
        if isinstance(target, ast.Name) and isinstance(statement.value, ast.Dict):
            local.add(target.id)


def _comprehension_can_resume(
    node: ast.ListComp | ast.SetComp | ast.DictComp | ast.GeneratorExp,
    entries: list[_BodyEntry],
) -> bool:
    # _scope_body groups later iterables, filters and results differently
    # from the lexical walk. Complete, empty streams are order independent.
    fields = (
        ("key", "value", "generators")
        if isinstance(node, ast.DictComp)
        else ("elt", "generators")
    )
    return (
        node._fields == fields
        and bool(entries)
        and all(type(names) is list and not names for _, names in entries)
    )


class PythonScopes(ast.NodeVisitor):
    """Index one syntax tree, preserving definition and body scope separately."""

    def __init__(
        self, tree: ast.Module, *, collector: BodyWrites | None = None
    ) -> None:
        self.root = PythonScope(tree, "module", None)
        self.current = self.root
        self.scopes = [self.root]
        self.nodes: list[ast.AST] = []
        # Both namespace and property qualification need every call and
        # attribute/subscript store or delete, in the original visitor order.
        self.mutation_candidates: list[ast.Call | ast.Subscript | ast.Attribute] = []
        self.owners: dict[ast.AST, PythonScope] = {}
        self.function_scopes: dict[FunctionNode, PythonScope] = {}
        self.type_nodes: set[ast.AST] = set()
        self.annotation_roots: set[ast.AST] = set()
        self.annotation_only_targets: set[ast.AST] = set()
        self.submodule_imports: set[SubmoduleImport] = set()
        self._dictionary_reads: dict[PythonScope, set[ast.Name]] = {}
        self.literal_arguments: dict[ast.AST, tuple[ast.Call, ast.AST]] = {}
        self.formatted_string_parts: set[ast.Constant] = set()
        self._argument_call: tuple[ast.Call, ast.AST] | None = None
        self._in_type = False
        self._entries: dict[PythonScope, list[_BodyEntry]] = {}
        self._current_writes: list[str] | _Missing = _Missing.DEFERRED
        self._resumes = 0
        self._nested_class_globals: set[PythonScope] = set()
        # Bound methods belong to this visitor only. Drop them on every exit.
        self._handlers: dict[type[ast.AST], Callable[[ast.AST], None]] = {}
        costs = self._costs = _scope_costs.get()
        started = perf_counter_ns() if costs is not None else 0
        if costs is not None:
            self._entry_sites: defaultdict[PythonScope, _EntrySites] = defaultdict(
                _EntrySites
            )
        self._sources = (
            _visitor_sources(tree, collector) if collector is not None else {}
        )
        try:
            self.visit(tree)
            self._bind_scopes(tree, collector)
            self._qualify_scope_declarations()
            self._qualify_external_writes()
        finally:
            self._sources.clear()
            self._handlers.clear()
            self._nested_class_globals.clear()
            self._costs = None
            if costs is not None:
                self._entry_sites.clear()
                costs.record_build(len(self.nodes), len(self.scopes), started)

    def _reuse_function_fallbacks(
        self, tree: ast.Module, collector: BodyWrites
    ) -> None:
        source = collector.function_fallbacks(tree)
        if source is None:
            return
        for owner, position, original, names in source.rows:
            function = owner()
            if (
                function is None
                or (scope := self.function_scopes.get(function)) is None
            ):
                continue
            entries = self._entries[scope]
            if position >= len(entries):
                continue
            statement, observed = entries[position]
            if statement is not original() or not isinstance(observed, _Missing):
                continue
            entries[position] = statement, names
            if self._costs is not None:
                if observed is _Missing.DEFERRED:
                    self._costs.record_visitor_reuse(names, module=False)
                else:
                    self._costs.record_function_reuse(statement, names)

    def _bind_scopes(self, tree: ast.Module, collector: BodyWrites | None) -> None:
        # Revalidate both sources after the complete node-budgeted traversal.
        if collector is not None:
            self._reuse_function_fallbacks(tree, collector)
            _reuse_module_fallbacks(
                tree, self._entries[self.root], collector, self._costs
            )
        for scope in self.scopes:
            entries = self._entries.pop(scope)
            _scope_bindings(scope, entries, collector)
            if self._costs is not None:
                self._costs.record_entries(
                    entries, scope.kind, self._entry_sites.get(scope)
                )
        if self._costs is not None:
            self._costs.comprehension_resumes += self._resumes
            self._costs.nested_class_declarations += len(self._nested_class_globals)

    def visit(self, node: ast.AST) -> None:
        if len(self.nodes) >= MAX_BINDING_NODES:
            self._node_limit()
        self.nodes.append(node)
        self.owners[node] = self.current
        if self._in_type:
            self.type_nodes.add(node)
        if self._argument_call and isinstance(node, (ast.Constant, ast.JoinedStr)):
            self.literal_arguments[node] = self._argument_call
        # Contexts and operator leaves still spend the node budget and get owners.
        if not node._fields or isinstance(node, ast.Constant):
            return
        if isinstance(node, (ast.Attribute, ast.Subscript)) and isinstance(
            node.ctx, (ast.Store, ast.Del)
        ):
            self.mutation_candidates.append(node)
        kind = type(node)
        handler = self._handlers.get(kind)
        if handler is None:
            handler = self._resolve_handler(kind)
        handler(node)

    def _node_limit(self) -> None:
        if self._costs is not None:
            self._costs.bounded += 1
        raise BindingObservationBound("Python syntax node bound")

    def _resolve_handler(self, kind: type[ast.AST]) -> Callable[[ast.AST], None]:
        if self._costs is not None:
            self._costs.handler_lookups += 1
        handler = getattr(self, "visit_" + kind.__name__, self.generic_visit)
        self._handlers[kind] = handler
        return handler

    def generic_visit(self, node: ast.AST) -> None:
        children = known_python_children(node)
        if children is None:
            if self._costs is not None:
                _count_node_type(self._costs.generic_walks_by_type, node)
            super().generic_visit(node)
            return
        for child in children:
            self.visit(child)

    def _visit_body(self) -> None:
        # Keep each write attached to its direct suite entry, even under
        # conditional statements. Bind only after the whole tree fits the bound.
        outer = self._current_writes
        entries: list[_BodyEntry] = []
        self._entries[self.current] = entries
        sources = self._sources.get(self.current.node)
        for statement in _scope_body(self.current):
            self._current_writes = (
                _Missing.DEFERRED
                if sources and sources.get(len(entries)) is statement
                else []
            )
            self.visit(statement)
            entries.append((statement, self._current_writes))
        self._current_writes = outer

    def visit_Module(self, node: ast.Module) -> None:
        self._visit_body()
        for ignore in getattr(node, "type_ignores", ()):
            self.visit(ignore)

    def visit_Name(self, node: ast.Name) -> None:
        if not isinstance(node.ctx, ast.Load) and isinstance(
            self._current_writes, list
        ):
            self._current_writes.extend(_binding_writes(node))
        self.visit(node.ctx)

    def _require_walk(self, reason: _Missing) -> None:
        # Attribute each direct entry to the first cause in visitor order.
        if self._current_writes is _Missing.DEFERRED or isinstance(
            self._current_writes, list
        ):
            self._current_writes = reason

    def _note_site(self, sites: dict[int, tuple[int, int]], *, named: bool) -> None:
        # A compound entry may contain several occurrences in the same scope.
        position = len(self._entries[self.current])
        visits, names = sites.get(position, (0, 0))
        sites[position] = (visits + 1, names + named)

    def visit_ExceptHandler(self, node: ast.ExceptHandler) -> None:
        # The lexical walk emits the alias before the exception type and
        # body. Keep it on the enclosing entry like any conditional write.
        if node._fields != ast.ExceptHandler._fields:
            self._require_walk(_Missing.EXCEPTION)
        elif isinstance(self._current_writes, list):
            self._current_writes.extend(_node_binding_writes(node))
        if self._costs is not None:
            self._note_site(
                self._entry_sites[self.current].handlers,
                named=isinstance(getattr(node, "name", None), str),
            )
        self.generic_visit(node)

    def visit_Match(self, node: ast.Match) -> None:
        self._require_walk(_Missing.MATCH)
        self.generic_visit(node)

    def visit_Call(self, node: ast.Call) -> None:
        self.mutation_candidates.append(node)
        self.visit(node.func)
        before = self._argument_call
        for argument in chain(node.args, node.keywords):
            self._argument_call = (node, argument)
            self.visit(argument)
        self._argument_call = before

    def visit_JoinedStr(self, node: ast.JoinedStr) -> None:
        self.formatted_string_parts.update(
            part for part in node.values if isinstance(part, ast.Constant)
        )
        self.generic_visit(node)

    def _visit_type(self, node: ast.AST | None) -> None:
        if node is None:
            return
        self.annotation_roots.add(node)
        before = self._in_type
        self._in_type = True
        self.visit(node)
        self._in_type = before

    def visit_arg(self, node: ast.arg) -> None:
        self._visit_type(node.annotation)

    def _note_alias(self, target: ast.expr, value: ast.expr) -> None:
        # Even a conditional assignment can supply a namespace. A loop
        # variable or an independently constructed dictionary is not evidence
        # of such an alias just because its binding cannot be resolved.
        if isinstance(target, ast.Name) and isinstance(
            value, (ast.Name, ast.Attribute, ast.Call)
        ):
            self.current.possible_namespace_aliases = _record_scope_names(
                self.current.possible_namespace_aliases, (target.id,)
            )

    def visit_Assign(self, node: ast.Assign) -> None:
        for target in node.targets:
            self._note_alias(target, node.value)
        self.generic_visit(node)

    def _visit_annotation_target(self, node: ast.AnnAssign) -> None:
        target = node.target
        self.annotation_only_targets.add(target)
        if self._costs is not None:
            self._note_site(
                self._entry_sites[self.current].annotations,
                named=isinstance(target, ast.Name),
            )
        if self.current.kind in {"module", "class"}:
            if node._fields != ast.AnnAssign._fields or type(target) not in (
                ast.Name,
                ast.Attribute,
                ast.Subscript,
            ):
                self._require_walk(_Missing.ANNOTATION)
            elif isinstance(target, ast.Name):
                # Match _binding_write_children: omit this one store only.
                # Visit the name and its context for ownership and node limits.
                outer = self._current_writes
                self._current_writes = _Missing.ANNOTATION
                try:
                    self.visit(target)
                finally:
                    self._current_writes = outer
                return
        # Function targets bind locally. Attribute bases and subscript
        # expressions can themselves contain writes in any scope.
        self.visit(target)

    def visit_AnnAssign(self, node: ast.AnnAssign) -> None:
        if node.value is None:
            self._visit_annotation_target(node)
        else:
            self._note_alias(node.target, node.value)
            self.visit(node.target)
        self._visit_type(node.annotation)
        if node.value is not None:
            self.visit(node.value)

    def _enter(self, node: ast.AST, kind: str, name: str | None) -> PythonScope:
        before = self.current
        self.current = PythonScope(node, kind, name, _enclosing(before), before)
        self.scopes.append(self.current)
        return before

    def _function(self, node: FunctionNode) -> None:
        # The declaration and header write to the enclosing entry. Its body
        # gets a separate collector, including for a lambda.
        if isinstance(self._current_writes, list):
            self._current_writes.extend(_node_binding_writes(node))
        for child in _binding_children(node):
            if child is getattr(node, "returns", None):
                self._visit_type(child)
            else:
                self.visit(child)
        before = self._enter(node, "function", getattr(node, "name", "<lambda>"))
        self.function_scopes[node] = self.current
        self._visit_body()
        self.current = before

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self._function(node)

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        self._function(node)

    def visit_Lambda(self, node: ast.Lambda) -> None:
        self._function(node)

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        # Keep the declaration and header in their enclosing entry. Its list
        # remains provisional until this entire class body has been visited.
        if isinstance(self._current_writes, list):
            self._current_writes.extend(_node_binding_writes(node))
        for child in _binding_children(node):
            self.visit(child)
        before = self._enter(node, "class", node.name)
        self._visit_body()
        body = self.current
        self.current = before
        if self._costs is not None:
            self._note_site(self._entry_sites[before].classes, named=bool(body.globals))
        if body.globals or body in self._nested_class_globals:
            # The lexical walker emits escaping writes *before* the class
            # name. Discard the whole prefix, propagating only through
            # immediately enclosing class suites. A method breaks this chain.
            self._require_walk(_Missing.CLASS)
            if before.kind == "class":
                self._nested_class_globals.add(before)

    def _comprehension(
        self, node: ast.ListComp | ast.SetComp | ast.DictComp | ast.GeneratorExp
    ) -> None:
        # The first iterable belongs to the enclosing scope. Never collect
        # generator targets into its write list, even for destructuring.
        self.visit(node.generators[0].iter)
        outer = self._current_writes
        self._require_walk(_Missing.COMPREHENSION)
        before = self._enter(node, "comprehension", None)
        for generator in node.generators:
            self.visit(generator.target)
        self._visit_body()
        # A walrus or an incomplete nested entry keeps the original walk.
        if isinstance(outer, list) and _comprehension_can_resume(
            node, self._entries[self.current]
        ):
            self._current_writes = outer
            self._resumes += 1
        self.current = before

    def visit_ListComp(self, node: ast.ListComp) -> None:
        self._comprehension(node)

    def visit_SetComp(self, node: ast.SetComp) -> None:
        self._comprehension(node)

    def visit_DictComp(self, node: ast.DictComp) -> None:
        self._comprehension(node)

    def visit_GeneratorExp(self, node: ast.GeneratorExp) -> None:
        self._comprehension(node)

    def visit_Global(self, node: ast.Global) -> None:
        self.current.globals = _record_scope_names(self.current.globals, node.names)

    def visit_Nonlocal(self, node: ast.Nonlocal) -> None:
        self.current.nonlocals = _record_scope_names(self.current.nonlocals, node.names)

    def visit_Import(self, node: ast.Import) -> None:
        # A deferred import can run after a later module-level declaration.
        position = (node.lineno, node.col_offset) if self.current is self.root else None
        self.submodule_imports.update(
            (alias.name, position) for alias in node.names if "." in alias.name
        )
        self._visit_import_names(node)

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        # The imported names may be ordinary attributes. Only the module
        # portion identifies a possible load of a package's child module.
        if node.module and (node.level or "." in node.module):
            position = (
                (node.lineno, node.col_offset) if self.current is self.root else None
            )
            self.submodule_imports.add(("." * node.level + node.module, position))
        self.current.star_import |= any(alias.name == "*" for alias in node.names)
        self._visit_import_names(node)

    def _visit_import_names(self, node: ast.Import | ast.ImportFrom) -> None:
        # Charge every alias to the node bound before retaining its spelling.
        self.generic_visit(node)
        if isinstance(self._current_writes, list):
            self._current_writes.extend(_node_binding_writes(node))

    def _qualify_external_writes(self) -> None:
        for scope in self.scopes:
            if not scope.globals and not scope.nonlocals:
                continue
            written = scope.globals & scope.bindings.keys()
            if self._costs is not None and scope.kind == "class" and written:
                self._costs.writing_classes += 1
                self._costs.class_global_bindings += len(written)
            for name in written:
                if scope.bindings[name].kind != "parameter":
                    self.root.external_writes = _record_scope_names(
                        self.root.external_writes, (name,)
                    )
            for name in scope.nonlocals & scope.bindings.keys():
                outer = self._nonlocal_scope(name, scope)
                if outer is not None and scope.bindings[name].kind != "parameter":
                    outer.external_writes = _record_scope_names(
                        outer.external_writes, (name,)
                    )

    def _qualify_scope_declarations(self) -> None:
        """AST parsing alone does not reject declarations after lexical use."""
        seen: dict[PythonScope, set[str]] = {
            scope: set() for scope in self.scopes if scope.globals or scope.nonlocals
        }
        if not seen:
            return
        for node in self.nodes:
            scope = self.owners[node]
            if scope not in seen:
                continue
            if isinstance(node, ast.Name):
                seen[scope].add(node.id)
            elif isinstance(node, (ast.Global, ast.Nonlocal)):
                scope.invalid_declarations = _record_scope_names(
                    scope.invalid_declarations, seen[scope].intersection(node.names)
                )

    def _nonlocal_scope(self, name: str, scope: PythonScope) -> PythonScope | None:
        current = scope.parent
        while current is not None and current.kind != "module":
            if name in current.globals:
                return None
            if name in current.bindings and name not in current.nonlocals:
                return current
            current = current.parent
        return None

    def _lookup_scope(
        self, name: str, scope: PythonScope
    ) -> tuple[PythonScope | None, str | None]:
        if name in scope.invalid_declarations:
            return None, "scope-declaration-after-use"
        if name not in scope.globals and name not in scope.nonlocals:
            return scope, None
        if name in scope.globals and name in scope.nonlocals:
            return None, "conflicting-scope-declarations"
        binding = scope.bindings.get(name)
        if binding is not None and binding.kind == "parameter":
            return None, "parameter-scope-declaration-conflict"
        if name in scope.globals:
            return self.root, None
        outer = self._nonlocal_scope(name, scope)
        return outer, "nonlocal-binding-unqualified" if outer is None else None

    def lookup(self, name: str, scope: PythonScope) -> PythonBinding | None:
        current: PythonScope | None = scope
        while current is not None:
            redirected, reason = self._lookup_scope(name, current)
            if reason is not None:
                return PythonBinding(
                    name, current.node, current, "unknown", reason=reason
                )
            assert redirected is not None
            current = redirected
            if current.dynamic_namespace:
                return PythonBinding(
                    name,
                    current.node,
                    current,
                    "unknown",
                    reason="dynamic-namespace-write",
                )
            if current.star_import or name in current.external_writes:
                return PythonBinding(
                    name,
                    current.node,
                    current,
                    "unknown",
                    reason="dynamic-or-external-binding-write",
                )
            if name in current.bindings:
                return current.bindings[name]
            current = current.parent
        return None

    def read_binding(
        self, node: ast.Name, scope: PythonScope, *, mutation: bool
    ) -> PythonBinding | None:
        binding = self.lookup(node.id, scope)
        if binding is not None and mutation:
            return binding.mutation_operand(node, scope)
        return binding

    def branch_dictionary_receiver(
        self, node: ast.Name, binding: PythonBinding
    ) -> bool:
        """Rule out a namespace only for this direct, immediate local read."""
        scope = self.owners[node]
        if (
            binding.scope is not scope
            or scope.kind != "function"
            or node in self.type_nodes
            or binding.reason
            not in {"competing-bindings", "conditional-or-unsupported-binding"}
        ):
            return False
        # Build once per affected function, only for otherwise uncertain writes.
        if scope not in self._dictionary_reads:
            self._dictionary_reads[scope] = {
                read
                for statement in _scope_body(scope)
                for branch in _binding_nodes(statement)
                if isinstance(branch, ast.If)
                for arm in (branch.body, branch.orelse)
                for read in _branch_dictionary_reads(arm)
            }
        return node in self._dictionary_reads[scope]

    def _namespace_owner(
        self,
        node: ast.AST | None,
        scope: PythonScope,
        builtin_path: _BuiltinPath,
        depth: int = 0,
    ) -> PythonScope | None:
        if isinstance(node, ast.Name):
            binding = self.read_binding(node, scope, mutation=True)
            if binding is None or binding.kind != "alias":
                return None
            if depth >= MAX_ALIAS_DEPTH:
                raise BindingObservationBound("namespace-alias-depth-bound")
            return self._namespace_owner(
                binding.value, binding.scope, builtin_path, depth + 1
            )
        if not isinstance(node, ast.Call) or node.args or node.keywords:
            return None
        origin = builtin_path(node.func)
        if origin == ("globals",):
            return self.root
        return scope if origin in {("locals",), ("vars",)} else None

    def _namespace_write(
        self, node: ast.AST, builtin_path: _BuiltinPath
    ) -> PythonScope | None:
        if isinstance(node, ast.Subscript) and isinstance(
            node.ctx, (ast.Store, ast.Del)
        ):
            return self._namespace_owner(node.value, self.owners[node], builtin_path)
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr
            in {
                "update",
                "clear",
                "pop",
                "popitem",
                "setdefault",
                "__setitem__",
                "__delitem__",
                "__ior__",
            }
        ):
            return self._namespace_owner(
                node.func.value, self.owners[node], builtin_path
            )
        return None

    def qualify_dynamic_namespace_writes(
        self, builtin_path: _BuiltinPath, *, namespace_builtin_path: _BuiltinPath
    ) -> None:
        """Resolve namespace operations through the same bounded aliases as all builtins."""
        changed: set[PythonScope] = set()
        for node in self.mutation_candidates:
            if node in self.annotation_only_targets:
                continue
            if (
                isinstance(node, ast.Call)
                and (
                    not isinstance(node.func, ast.Attribute) or node.func.attr == "exec"
                )
                and builtin_path(node.func) == ("exec",)
            ):
                changed.update((self.root, self.owners[node]))
            owner = self._namespace_write(node, namespace_builtin_path)
            if owner is not None:
                changed.add(owner)
        for scope in changed:
            scope.dynamic_namespace = True
