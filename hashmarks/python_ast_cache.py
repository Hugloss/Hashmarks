from __future__ import annotations

import ast
import hashlib
import re
import sys
import tokenize
from codecs import BOM_UTF8
from collections import Counter, OrderedDict, deque
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from functools import cached_property, lru_cache
from itertools import chain, pairwise
from pathlib import Path
from time import perf_counter_ns
from types import MappingProxyType
from typing import TYPE_CHECKING, Any, get_args

from .digest import FILE_DOMAIN, hash_bytes
from .paths import absolute_file_path
from .python_parse_inputs import (
    ParseInputs,
    ParseOrigin,
    ReceiverFallback,
    ReceiverKind,
    TreeConsumer,
)

if TYPE_CHECKING:
    from functools import _CacheInfo

_FileIdentity = tuple[int, int, int, int, int]
_MAX_SOURCE_TREES = 32
_MAX_SOURCE_BYTES = 8 * 1024 * 1024
_PHYSICAL_LINE = re.compile(rb"[^\r\n]*(?:\r\n?|\n|$)")

# Leaf statement types have no nested declaration suites. Unknown/future
# statement kinds deliberately fall back to the complete filtered walk.
_DECLARATION_FREE_STATEMENTS: tuple[type[ast.stmt], ...] = (
    ast.Assign,
    ast.AnnAssign,
    ast.AugAssign,
    ast.Return,
    ast.Raise,
    ast.Delete,
    ast.Assert,
    ast.Expr,
    ast.Import,
    ast.ImportFrom,
    ast.Pass,
    ast.Break,
    ast.Continue,
    ast.Global,
    ast.Nonlocal,
)

UNQUALIFIED_SOURCE_ENCODING = "python-source-encoding-unqualified"


class PythonSourceEncodingError(SyntaxError):
    """The authored encoding cannot qualify syntax in the admitted UTF-8 bytes."""


@dataclass(slots=True)
class PythonSourceCosts:
    """Bounded counters for a consumer's source and syntax lookups."""

    failures: int = 0
    metadata_checks: int = 0
    metadata_ns: int = 0
    path_reuses: int = 0
    grammar_checks: int = 0
    signature_builds: int = 0
    lookups: int = 0
    forced: int = 0
    read_attempts: int = 0
    read_ns: int = 0
    bytes_read: int = 0
    unstable_reads: int = 0
    snapshot_reuses: int = 0
    tree_hits: int = 0
    parse_misses: int = 0
    parse_ns: int = 0
    longest_parse_ns: int = 0

    def record(self, total_ns: int) -> dict[str, int | float]:
        if not total_ns and not self.metadata_checks and not self.failures:
            return {}
        return {
            "failures": self.failures,
            "metadata_checks": self.metadata_checks,
            "metadata_seconds": self.metadata_ns / 1e9,
            "path_reuses": self.path_reuses,
            "grammar_checks": self.grammar_checks,
            "signature_builds": self.signature_builds,
            "lookups": self.lookups,
            "forced_lookups": self.forced,
            "source_cache_hits": self.lookups - self.read_attempts,
            "read_attempts": self.read_attempts,
            "read_seconds": self.read_ns / 1e9,
            "bytes_read": self.bytes_read,
            "unstable_reads": self.unstable_reads,
            "snapshot_reuses": self.snapshot_reuses,
            "tree_hits": self.tree_hits,
            "parse_misses": self.parse_misses,
            "parse_seconds": self.parse_ns / 1e9,
            "longest_parse_seconds": self.longest_parse_ns / 1e9,
            "other_seconds": (
                total_ns - self.metadata_ns - self.read_ns - self.parse_ns
            )
            / 1e9,
        }


current_source_costs: ContextVar[PythonSourceCosts | None] = ContextVar(
    "python_source_costs", default=None
)


@dataclass(slots=True)
class _ParseCounters:
    phase: str = "other"
    hits: int = 0
    snapshot_hits: int = 0
    misses: int = 0
    streamed: int = 0
    elapsed_ns: int = 0

    def record(self) -> dict[str, int | float]:
        return {
            "hits": self.hits,
            "snapshot_hits": self.snapshot_hits,
            "misses": self.misses,
            "streamed": self.streamed,
            "miss_seconds": self.elapsed_ns / 1e9,
        }


class _ParseCosts:
    """One counter per fixed phase. Each lookup writes to exactly one counter."""

    def __init__(self) -> None:
        self.phases = {
            name: _ParseCounters(phase=name)
            for name in ("target_measurement", "overlap_analysis", "other")
        }
        self.active = self.phases["other"]
        self.inputs = ParseInputs()

    @property
    def hits(self) -> int:
        return sum(phase.hits for phase in self.phases.values())

    @property
    def snapshot_hits(self) -> int:
        return sum(phase.snapshot_hits for phase in self.phases.values())

    @property
    def misses(self) -> int:
        return sum(phase.misses for phase in self.phases.values())

    @property
    def streamed(self) -> int:
        return sum(phase.streamed for phase in self.phases.values())

    @property
    def elapsed_ns(self) -> int:
        return sum(phase.elapsed_ns for phase in self.phases.values())

    def phase_records(self) -> dict[str, dict[str, int | float]]:
        return {
            name: phase.record()
            for name, phase in self.phases.items()
            if phase.hits or phase.misses
        }

    def record(self) -> dict[str, object]:
        totals = _ParseCounters(
            hits=self.hits,
            snapshot_hits=self.snapshot_hits,
            misses=self.misses,
            streamed=self.streamed,
            elapsed_ns=self.elapsed_ns,
        )
        return {
            **totals.record(),
            "by_phase": self.phase_records(),
            "inputs": self.inputs.record(),
            "computed_receiver_proofs": self.inputs.computed_receiver_proofs,
        }


@dataclass(slots=True)
class _SourceTrees:
    entries: OrderedDict[tuple[str, str], ast.Module] = field(
        default_factory=OrderedDict
    )
    size: int = 0
    active: bool = True
    costs: _ParseCosts | None = None

    def get(
        self, key: tuple[str, str], snapshot: PythonSourceSnapshot | None = None
    ) -> ast.Module | None:
        if not self.active:
            return None
        if key in self.entries:
            self.entries.move_to_end(key)
            return self.entries[key]
        # Never insert a borrowed tree into this independent LRU.
        tree = snapshot._matching_tree(key) if snapshot is not None else None
        if tree is not None and self.costs is not None:
            self.costs.active.snapshot_hits += 1
        return tree

    def retain(self, key: tuple[str, str], tree: ast.Module) -> None:
        size = len(key[1].encode("utf-8"))
        if not self.active or size > _MAX_SOURCE_BYTES:
            return
        self.entries[key] = tree
        self.size += size
        while len(self.entries) > _MAX_SOURCE_TREES or self.size > _MAX_SOURCE_BYTES:
            old, _ = self.entries.popitem(last=False)
            self.size -= len(old[1].encode("utf-8"))

    def clear(self) -> None:
        self.entries.clear()
        self.size = 0
        self.active = False


_source_trees: ContextVar[_SourceTrees | None] = ContextVar(
    "hashmarks_python_source_trees", default=None
)


_PARSE_ORIGINS = get_args(ParseOrigin)
_FALLBACKS = get_args(ReceiverFallback)
_RECEIVER_KINDS = get_args(ReceiverKind)


@contextmanager
def observe_parse_origin(
    origin: ParseOrigin, *, fallback: ReceiverFallback = "outside_caller_group"
) -> Iterator[None]:
    """Attribute misses only to the requesting operation, never to a path."""
    trees = _source_trees.get()
    if trees is None or not trees.active or trees.costs is None:
        yield
        return
    inputs = trees.costs.inputs
    previous = inputs.origin, inputs.fallback
    inputs.fallback = fallback if fallback in _FALLBACKS else "outside_caller_group"
    inputs.origin = origin if origin in _PARSE_ORIGINS else None
    try:
        yield
    finally:
        inputs.origin, inputs.fallback = previous


def _share_nearby_ranges(
    lines: list[str], spans: list[tuple[int, int]], excess: int
) -> list[tuple[int, int]]:
    """Cut the largest gaps first to fit the budget with the fewest parses."""
    gaps = []
    for (_, end), (start, _) in pairwise(spans):
        # One newline separates adjacent spans, even with no gap lines.
        size = 1 + sum(len(line.encode("utf-8")) + 1 for line in lines[end : start - 1])
        gaps.append((size, end))
    cuts = set()
    for gap, end in sorted(gaps, reverse=True)[:3]:
        cuts.add(end)
        excess -= gap
        if excess <= 0:
            break
    ranges = []
    first = spans[0][0]
    for (_, end), (start, _) in pairwise(spans):
        if end in cuts:
            ranges.append((first, end))
            first = start
    ranges.append((first, spans[-1][1]))
    return ranges


def _note_half_file(reason: str) -> None:
    trees = _source_trees.get()
    if trees is not None and trees.active and trees.costs is not None:
        trees.costs.inputs.half_file_groups[reason] += 1


def note_receiver_group(
    reason: ReceiverFallback | None, calls: int, owners: int, size: int
) -> None:
    """Count first syntax decisions for paths with more than four selected calls."""
    trees = _source_trees.get()
    if trees is None or not trees.active or trees.costs is None:
        return
    if reason is not None and reason not in _FALLBACKS:
        return
    groups = trees.costs.inputs.large_groups
    key = reason or "qualified"
    if key not in groups:
        groups[key] = Counter()
    row = groups[key]
    row["groups"] += 1
    row["calls"] += calls
    row["owners"] += owners
    row["bytes"] += size


def note_receiver(
    kind: ReceiverKind,
    *,
    function: tuple[str, bytes] | None = None,
    grouped: bool = False,
    large: bool = False,
    disjoint: bool = False,
) -> None:
    """Attribute a pending named miss once, or count a verified shortcut."""
    trees = _source_trees.get()
    if trees is not None and trees.active and trees.costs is not None:
        inputs = trees.costs.inputs
        if kind not in _RECEIVER_KINDS:
            return
        if function:
            inputs.track_proof(function)
            inputs.function_proofs[kind] += 1
            inputs.group_proofs += int(grouped)
            inputs.large_proofs += int(large)
            inputs.disjoint_proofs += int(disjoint)
        else:
            inputs.classify(kind)


def note_overlap_indexed_only(size: int) -> None:
    trees = _source_trees.get()
    if trees is not None and trees.active and trees.costs is not None:
        inputs = trees.costs.inputs
        inputs.indexed_only_files += 1
        inputs.indexed_only_bytes += size


def note_computed_receiver_proof() -> None:
    trees = _source_trees.get()
    if trees is not None and trees.active and trees.costs is not None:
        trees.costs.inputs.computed_receiver_proofs += 1


def note_python_tree_use(tree: ast.Module, consumer: TreeConsumer) -> None:
    """Count consumers of this exact tree only within its parse observer."""
    trees = _source_trees.get()
    if trees is not None and trees.active and trees.costs is not None:
        trees.costs.inputs.note_use(tree, consumer)


@contextmanager
def observe_parse_costs() -> Iterator[_ParseCosts]:
    """Measure exact-source reuse within the active syntax session."""
    trees = _source_trees.get()
    costs = _ParseCosts()
    if trees is None or not trees.active:
        yield costs
        return
    previous = trees.costs
    trees.costs = costs
    try:
        yield costs
    finally:
        trees.costs = previous
        costs.inputs.clear_keys()


@contextmanager
def observe_parse_phase(phase: str) -> Iterator[_ParseCounters]:
    """Attribute lookups to the innermost phase of the current observer."""
    trees = _source_trees.get()
    if trees is None or not trees.active or trees.costs is None:
        yield _ParseCounters()
        return
    costs = trees.costs
    previous = costs.active
    costs.active = costs.phases.get(phase, costs.phases["other"])
    try:
        yield costs.active
    finally:
        costs.active = previous


def parse_phase_costs() -> dict[str, dict[str, int | float]]:
    """Report only the active observer's nonempty phase subtotals."""
    trees = _source_trees.get()
    if trees is None or trees.costs is None:
        return {}
    return trees.costs.phase_records()


def python_ast_signature() -> str:
    """Identify the canonical Python grammar and source parsing implementation."""
    if (costs := current_source_costs.get()) is not None:
        costs.grammar_checks += 1
    return _runtime_signature(sys.implementation.name, sys.version_info[:3])


@lru_cache(maxsize=1)
def _runtime_signature(implementation: str, version: tuple[object, ...]) -> str:
    """Reuse only formatting, never the choice of grammar for a lookup."""
    if (costs := current_source_costs.get()) is not None:
        costs.signature_builds += 1
    return f"hashmarks.python-source.v3:{implementation}:{'.'.join(map(str, version))}"


def python_syntax_key(raw: bytes, *, grammar: str | None = None) -> tuple[str, bytes]:
    """Identify exact parser input before decoding or normalizing newlines."""
    return (
        python_ast_signature() if grammar is None else grammar,
        hashlib.sha256(raw).digest(),
    )


def qualify_python_source_encoding(
    text: str, *, raw: bytes | None = None, filename: str = "<unknown>"
) -> None:
    """Only interpret syntax when the authored decoding agrees with this UTF-8 view."""
    if text.startswith("\ufeff\ufeff"):
        raise PythonSourceEncodingError(
            "multiple UTF-8 byte-order marks", (filename, 1, 1, None)
        )
    if "coding" not in text:
        return
    if raw is None:
        raw = text.encode("utf-8")
    # detect_encoding reads at most the two eligible physical header lines.
    # Supply universal newlines without changing the member or its cache key.
    lines = (m[0].rstrip(b"\r\n") + b"\n" for m in _PHYSICAL_LINE.finditer(raw))
    try:
        encoding, _ = tokenize.detect_encoding(lambda: next(lines, b""))
        if encoding in {"utf-8", "utf-8-sig"} or raw.decode(encoding) == text:
            return
    except (SyntaxError, LookupError, UnicodeError) as exc:
        raise PythonSourceEncodingError(str(exc), (filename, 1, 1, None)) from exc
    raise PythonSourceEncodingError(
        f"declared {encoding} source differs from the observed UTF-8 text",
        (filename, 1, 1, None),
    )


def _bom_tree(raw: bytes, filename: str) -> ast.Module:
    # CPython checks any coding cookie against the BOM, then reports columns
    # relative to the source after the BOM. Bind first-line positions back to
    # the actual bytes before the immutable tree reaches any consumer.
    tree = ast.parse(raw, filename=filename)
    for node in ast.walk(tree):
        for line, column in (
            ("lineno", "col_offset"),
            ("end_lineno", "end_col_offset"),
        ):
            offset = getattr(node, column, None)
            if getattr(node, line, None) == 1 and isinstance(offset, int):
                setattr(node, column, offset + len(BOM_UTF8))
    return tree


def parse_python_ast(
    source: str | bytes,
    *,
    filename: str = "<unknown>",
    retain_on_miss: bool = True,
    snapshot: PythonSourceSnapshot | None = None,
) -> ast.Module:
    """Parse admitted UTF-8 source, reusing exact input within one observation.

    Consumers must treat returned trees as immutable. Filenames affect syntax
    diagnostics only; successful AST nodes contain coordinates in this source.
    A single-pass reader may decline retention on a miss while still
    consuming a matching tree. Within a session a previously parsed snapshot
    can supply that tree only for identical input. Reuse never establishes freshness.
    """
    text = source.decode("utf-8") if isinstance(source, bytes) else source
    key = (python_ast_signature(), text)
    trees = _source_trees.get()
    cached = trees.get(key, snapshot) if trees is not None else None
    observer = trees.costs if trees is not None else None
    costs = observer.active if observer is not None else None
    source_costs = current_source_costs.get()
    if cached is not None:
        if costs is not None:
            costs.hits += 1
        if source_costs is not None:
            source_costs.tree_hits += 1
        return cached
    tree = _parse_uncached(key, source, filename, observer, source_costs)
    if trees is not None and retain_on_miss:
        trees.retain(key, tree)
    elif costs is not None:
        costs.streamed += 1
    return tree


def _parse_uncached(
    key: tuple[str, str],
    source: str | bytes,
    filename: str,
    observer: _ParseCosts | None,
    source_costs: PythonSourceCosts | None,
) -> ast.Module:
    """Time qualification and parsing once, including failed attempts."""
    grammar, text = key
    timed = observer is not None or source_costs is not None
    tree = None
    started = perf_counter_ns() if timed else 0
    try:
        qualify_python_source_encoding(
            text, raw=source if isinstance(source, bytes) else None, filename=filename
        )
        if text.startswith("\ufeff"):
            raw = source if isinstance(source, bytes) else text.encode("utf-8")
            tree = _bom_tree(raw, filename)
        else:
            tree = ast.parse(text, filename=filename)
        return tree
    finally:
        elapsed = perf_counter_ns() - started if timed else 0
        if observer is not None:
            observer.active.misses += 1
            observer.active.elapsed_ns += elapsed
            raw = (
                source
                if isinstance(source, bytes)
                else str.encode(text, "utf-8", "surrogatepass")
            )
            observer.inputs.observe(
                python_syntax_key(raw, grammar=grammar),
                len(raw),
                elapsed,
                phase=observer.active.phase,
                export=source_costs is not None,
                tree=tree,
            )
        if source_costs is not None:
            source_costs.parse_misses += 1
            source_costs.parse_ns += elapsed
            source_costs.longest_parse_ns = max(source_costs.longest_parse_ns, elapsed)


def iter_python_child_nodes(node: ast.AST) -> Iterator[ast.AST]:
    """Visit direct children of an admitted tree in native parser order.

    Only skip scalar fields on known layouts. Context nodes still count,
    and argument lists stay lazy so callers can stop at their own bound.
    """
    children = known_python_children(node)
    return ast.iter_child_nodes(node) if children is None else children


def _present(nodes: list[ast.expr | None]) -> Iterator[ast.expr]:
    # Dict unpacking and required keyword-only parameters leave None slots.
    for node in nodes:
        if node is not None:
            yield node


def _argument_children(node: ast.arguments) -> Iterator[ast.AST]:
    return chain(
        node.posonlyargs,
        node.args,
        () if node.vararg is None else (node.vararg,),
        node.kwonlyargs,
        _present(node.kw_defaults),
        () if node.kwarg is None else (node.kwarg,),
        node.defaults,
    )


# Each reader is valid only for the paired exact class and field layout.
# Field order, including contexts and operators, follows ast.iter_fields.
_ChildLayout = tuple[tuple[str, ...], Callable[[Any], Iterator[ast.AST]]]
_CHILD_LAYOUTS: dict[type[ast.AST], _ChildLayout] = {
    ast.Attribute: (("value", "attr", "ctx"), lambda n: iter((n.value, n.ctx))),
    ast.Subscript: (
        ("value", "slice", "ctx"),
        lambda n: iter((n.value, n.slice, n.ctx)),
    ),
    ast.Name: (("id", "ctx"), lambda n: iter((n.ctx,))),
    ast.Constant: (("value", "kind"), lambda n: iter(())),
    ast.Call: (
        ("func", "args", "keywords"),
        lambda n: chain((n.func,), n.args, n.keywords),
    ),
    ast.Compare: (
        ("left", "ops", "comparators"),
        lambda n: chain((n.left,), n.ops, n.comparators),
    ),
    ast.Assign: (
        ("targets", "value", "type_comment"),
        lambda n: chain(n.targets, (n.value,)),
    ),
    ast.Tuple: (("elts", "ctx"), lambda n: chain(n.elts, (n.ctx,))),
    ast.List: (("elts", "ctx"), lambda n: chain(n.elts, (n.ctx,))),
    ast.keyword: (("arg", "value"), lambda n: iter((n.value,))),
    ast.Expr: (("value",), lambda n: iter((n.value,))),
    ast.Return: (
        ("value",),
        lambda n: iter(()) if n.value is None else iter((n.value,)),
    ),
    ast.Assert: (
        ("test", "msg"),
        lambda n: iter((n.test,)) if n.msg is None else iter((n.test, n.msg)),
    ),
    ast.If: (("test", "body", "orelse"), lambda n: chain((n.test,), n.body, n.orelse)),
    ast.arguments: (
        (
            "posonlyargs",
            "args",
            "vararg",
            "kwonlyargs",
            "kw_defaults",
            "kwarg",
            "defaults",
        ),
        _argument_children,
    ),
    ast.alias: (("name", "asname"), lambda n: iter(())),
    ast.BinOp: (("left", "op", "right"), lambda n: iter((n.left, n.op, n.right))),
    ast.BoolOp: (("op", "values"), lambda n: chain((n.op,), n.values)),
    ast.UnaryOp: (("op", "operand"), lambda n: iter((n.op, n.operand))),
    ast.Dict: (("keys", "values"), lambda n: chain(_present(n.keys), n.values)),
    ast.Import: (("names",), lambda n: iter(n.names)),
    ast.ImportFrom: (("module", "names", "level"), lambda n: iter(n.names)),
    ast.With: (
        ("items", "body", "type_comment"),
        lambda n: chain(n.items, n.body),
    ),
    ast.AsyncWith: (
        ("items", "body", "type_comment"),
        lambda n: chain(n.items, n.body),
    ),
    ast.withitem: (
        ("context_expr", "optional_vars"),
        lambda n: (
            iter((n.context_expr,))
            if n.optional_vars is None
            else iter((n.context_expr, n.optional_vars))
        ),
    ),
    ast.For: (
        ("target", "iter", "body", "orelse", "type_comment"),
        lambda n: chain((n.target, n.iter), n.body, n.orelse),
    ),
    ast.AsyncFor: (
        ("target", "iter", "body", "orelse", "type_comment"),
        lambda n: chain((n.target, n.iter), n.body, n.orelse),
    ),
    ast.While: (
        ("test", "body", "orelse"),
        lambda n: chain((n.test,), n.body, n.orelse),
    ),
    ast.Raise: (
        ("exc", "cause"),
        lambda n: _present([n.exc, n.cause]),
    ),
    ast.IfExp: (
        ("test", "body", "orelse"),
        lambda n: iter((n.test, n.body, n.orelse)),
    ),
    ast.JoinedStr: (("values",), lambda n: iter(n.values)),
    ast.FormattedValue: (
        ("value", "conversion", "format_spec"),
        lambda n: (
            iter((n.value,))
            if n.format_spec is None
            else iter((n.value, n.format_spec))
        ),
    ),
    ast.Set: (("elts",), lambda n: iter(n.elts)),
    ast.Starred: (("value", "ctx"), lambda n: iter((n.value, n.ctx))),
    ast.Slice: (
        ("lower", "upper", "step"),
        lambda n: _present([n.lower, n.upper, n.step]),
    ),
    ast.AugAssign: (
        ("target", "op", "value"),
        lambda n: iter((n.target, n.op, n.value)),
    ),
    ast.Delete: (("targets",), lambda n: iter(n.targets)),
    ast.Try: (
        ("body", "handlers", "orelse", "finalbody"),
        lambda n: chain(n.body, n.handlers, n.orelse, n.finalbody),
    ),
    ast.TryStar: (
        ("body", "handlers", "orelse", "finalbody"),
        lambda n: chain(n.body, n.handlers, n.orelse, n.finalbody),
    ),
    ast.ExceptHandler: (
        ("type", "name", "body"),
        lambda n: chain(_present([n.type]), n.body),
    ),
    ast.Await: (("value",), lambda n: iter((n.value,))),
    ast.Yield: (
        ("value",),
        lambda n: iter(()) if n.value is None else iter((n.value,)),
    ),
    ast.YieldFrom: (("value",), lambda n: iter((n.value,))),
    ast.NamedExpr: (("target", "value"), lambda n: iter((n.target, n.value))),
    ast.Match: (
        ("subject", "cases"),
        lambda n: chain((n.subject,), n.cases),
    ),
    ast.MatchAs: (
        ("pattern", "name"),
        lambda n: iter(()) if n.pattern is None else iter((n.pattern,)),
    ),
    ast.MatchOr: (("patterns",), lambda n: iter(n.patterns)),
    ast.MatchValue: (("value",), lambda n: iter((n.value,))),
    ast.MatchSequence: (("patterns",), lambda n: iter(n.patterns)),
    ast.MatchClass: (
        ("cls", "patterns", "kwd_attrs", "kwd_patterns"),
        lambda n: chain((n.cls,), n.patterns, n.kwd_patterns),
    ),
    ast.MatchMapping: (
        ("keys", "patterns", "rest"),
        lambda n: chain(n.keys, n.patterns),
    ),
    ast.MatchStar: (("name",), lambda n: iter(())),
    ast.MatchSingleton: (("value",), lambda n: iter(())),
    ast.match_case: (
        ("pattern", "guard", "body"),
        lambda n: chain(_present([n.pattern, n.guard]), n.body),
    ),
}


def known_python_children(node: ast.AST) -> Iterator[ast.AST] | None:
    """Return a lazy ordered iterator, or None to request the native field walk."""
    layout = _CHILD_LAYOUTS.get(type(node))
    if layout is None or node._fields != layout[0]:
        return None
    try:
        return layout[1](node)
    except AttributeError:
        # A partial node can lack a field. iter_fields skips missing values.
        return None


def iter_python_statement_contexts(tree: ast.Module) -> Iterator[tuple[ast.AST, str]]:
    """Yield parsed statement/suite nodes in BFS order with lexical owners.

    This public, read-free syntax primitive can be shared by declaration
    indexes and overlap observers. It does not qualify source freshness,
    symbol bindings, or behavior. Unknown statement kinds are traversed.
    """
    for node, owner, _scope in iter_python_scoped_statements(tree):
        yield node, owner


_StatementScope = ast.Module | ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef


def iter_python_scoped_statements(
    tree: ast.Module,
) -> Iterator[tuple[ast.AST, str, _StatementScope]]:
    """Keep the actual scope node across compound suites and repeated names."""
    pending: deque[tuple[ast.AST, str, _StatementScope]] = deque([(tree, "", tree)])
    while pending:
        node, owner, scope = pending.popleft()
        if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            owner = f"{owner}.{node.name}" if owner else node.name
            scope = node
        yield node, owner, scope
        if isinstance(node, _DECLARATION_FREE_STATEMENTS):
            continue
        pending.extend(
            (child, owner, scope)
            for child in ast.iter_child_nodes(node)
            if isinstance(child, (ast.stmt, ast.ExceptHandler, ast.match_case))
        )


@contextmanager
def python_ast_session() -> Iterator[None]:
    """Bound source-tree reuse to the existing outer observation lifetime."""
    existing = _source_trees.get()
    if existing is not None and existing.active:
        yield
        return
    trees = _SourceTrees()
    token = _source_trees.set(trees)
    try:
        yield
    finally:
        trees.clear()
        _source_trees.reset(token)


class UnstablePythonSourceError(OSError):
    """Raised when a Python source file changes while its parse snapshot is read."""


@dataclass(frozen=True)
class PythonAstSnapshot:
    source: str
    tree: ast.Module
    identity: _FileIdentity
    # Pure syntax projections can outlive a tree without retaining its bytes.
    # This never replaces the stable read, repository digest or freshness proof.
    syntax_key: tuple[str, bytes] | None = field(
        default=None, repr=False, compare=False
    )

    @property
    def size_bytes(self) -> int:
        """Describe physical size at the stable read, never content identity."""
        return self.identity[2]

    @cached_property
    def function_definitions_by_name(
        self,
    ) -> Mapping[str, tuple[ast.FunctionDef | ast.AsyncFunctionDef, ...]]:
        """Index declarations once in this snapshot, preserving duplicate names.

        This is syntax acceleration only. Callers still own scope qualification,
        ambiguity and repository freshness; the index is not symbol authority.
        """
        definitions: dict[str, list[ast.FunctionDef | ast.AsyncFunctionDef]] = {}
        for node, _owner in iter_python_statement_contexts(self.tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                definitions.setdefault(node.name, []).append(node)
        return MappingProxyType(
            {name: tuple(nodes) for name, nodes in definitions.items()}
        )

    @cached_property
    def function_definitions_by_qualname(
        self,
    ) -> Mapping[str, tuple[ast.FunctionDef | ast.AsyncFunctionDef, ...]]:
        """Index exact lexical scopes, retaining duplicate declarations.

        Like the short-name index, this is acceleration within one stable AST
        snapshot. Consumers still qualify binding, ambiguity and freshness.
        """
        definitions: dict[str, list[ast.FunctionDef | ast.AsyncFunctionDef]] = {}

        def visit(node: ast.AST, scope: tuple[str, ...]) -> None:
            if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                scope = (*scope, node.name)
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    definitions.setdefault(".".join(scope), []).append(node)
            # The public qualified-name index retains its original DFS order,
            # but a known statement leaf cannot contain a nested declaration.
            if isinstance(node, _DECLARATION_FREE_STATEMENTS):
                return
            # Definitions occur only in statement suites, including handlers
            # and match cases. Expressions cannot introduce a def or class.
            for child in ast.iter_child_nodes(node):
                if isinstance(child, (ast.stmt, ast.ExceptHandler, ast.match_case)):
                    visit(child, scope)

        visit(self.tree, ())
        return MappingProxyType(
            {name: tuple(nodes) for name, nodes in definitions.items()}
        )


@dataclass(frozen=True, eq=False)
class PythonSourceSnapshot:
    """One stable UTF-8 read. Only a successful parse establishes syntax."""

    _filename: str
    _text: str = field(repr=False)
    identity: _FileIdentity
    _syntax_key: tuple[str, bytes]

    @property
    def size_bytes(self) -> int:
        return self.identity[2]

    def _check_grammar(self) -> None:
        if self._syntax_key[0] != python_ast_signature():
            raise UnstablePythonSourceError(
                f"Python grammar changed while reading: {self._filename}"
            )

    @property
    def syntax_key(self) -> tuple[str, bytes]:
        """Check the captured grammar even when a fact hit skips parsing."""
        self._check_grammar()
        return self._syntax_key

    @cached_property
    def file_digest(self) -> str:
        """Bind an indexed observation to these exact, unnormalized UTF-8 bytes."""
        return hash_bytes(self._text.encode("utf-8"), domain=FILE_DOMAIN).hash

    def function_sources(
        self, spans: list[tuple[int, int]], *, share: bool = False
    ) -> tuple[list[tuple[int, int, str]], ReceiverFallback | None]:
        """Read ordered, disjoint indexed lines once under one input budget."""
        self._check_grammar()
        trees = _source_trees.get()
        if trees is not None and (self._syntax_key[0], self._text) in trees.entries:
            return [], "cached_tree"
        if (
            not 1 <= len(spans) <= 8
            or self.size_bytes > 1024 * 1024
            or any(not 1 <= a <= b <= 16384 for a, b in spans)
        ):
            return [], "source_bounds"
        if any(left[1] >= right[0] for left, right in pairwise(spans)):
            return [], "overlapping_spans"
        start, end = spans[0][0], spans[-1][1]
        lines = self._text.replace("\r\n", "\n").replace("\r", "\n").split("\n", end)
        if end > len(lines):
            return [], "source_bounds"
        return self._bounded_parts(lines, spans, start, end, share)

    def _bounded_parts(
        self,
        lines: list[str],
        spans: list[tuple[int, int]],
        start: int,
        end: int,
        share: bool,
    ) -> tuple[list[tuple[int, int, str]], ReceiverFallback | None]:
        part = "\n".join(lines[start - 1 : end])
        size = len(part.encode("utf-8")) if len(part) <= 16384 else len(part)
        if not size or size > 16384:
            return [], "span_limit"
        limit = min(16384, self.size_bytes // 2)
        if size <= limit:
            return [(start, end, part)], None
        del part
        if len(spans) == 1:
            _note_half_file("single_owner")
            return [], "over_half_file"
        if share or len(spans) > 4:
            spans = _share_nearby_ranges(lines, spans, size - limit)
        parts = []
        for a, b in spans:
            text = "\n".join(lines[a - 1 : b])
            limit -= len(text.encode("utf-8"))
            if limit < 0:
                _note_half_file("combined_over_half")
                return [], "combined_over_half"
            parts.append((a, b, text))
        _note_half_file("separate_fit")
        return parts, None

    def may_spell_binding(self, name: str) -> bool:
        """A conservative prefilter, never evidence of a binding or its absence."""
        # Leave existing trees with the binding index. Never rescan their text.
        if "parsed" in vars(self):
            return True
        self._check_grammar()
        # Unicode normalization can introduce spellings missing from the text.
        # Star imports can supply names without spelling them at all.
        return (
            not self._text.isascii()
            or name in self._text
            or "*" in self._text
            or "\\" in self._text
        )

    def _matching_tree(self, key: tuple[str, str]) -> ast.Module | None:
        """Borrow only a completed parse of the exact grammar and unnormalized text."""
        # Do not evaluate the cached property here. An unparsed or failed
        # snapshot must leave parsing and its diagnostics to the current call.
        parsed = vars(self).get("parsed")
        if isinstance(parsed, PythonAstSnapshot) and key == (
            self._syntax_key[0],
            self._text,
        ):
            return parsed.tree
        return None

    @cached_property
    def parsed(self) -> PythonAstSnapshot:
        """Parse the captured text once, without reopening a possibly replaced file."""
        self._check_grammar()
        tree = parse_python_ast(self._text, filename=self._filename)
        return PythonAstSnapshot(
            source=self._text.replace("\r\n", "\n").replace("\r", "\n"),
            tree=tree,
            identity=self.identity,
            syntax_key=self.syntax_key,
        )


def _metadata(path: Path) -> _FileIdentity:
    costs = current_source_costs.get()
    started = perf_counter_ns() if costs is not None else 0
    try:
        stat = path.stat()
    finally:
        if costs is not None:
            costs.metadata_checks += 1
            costs.metadata_ns += perf_counter_ns() - started
    return (
        stat.st_dev,
        stat.st_ino,
        stat.st_size,
        stat.st_mtime_ns,
        stat.st_ctime_ns,
    )


def _stable_source(
    absolute_path: str,
    identity: _FileIdentity,
    encoding: str,
    errors: str,
    grammar: str,
) -> PythonSourceSnapshot:
    path = Path(absolute_path)
    costs = current_source_costs.get()
    started = perf_counter_ns() if costs is not None else 0
    try:
        raw = path.read_bytes()
    finally:
        if costs is not None:
            costs.read_attempts += 1
            costs.read_ns += perf_counter_ns() - started
    if costs is not None:
        costs.bytes_read += len(raw)
    if _metadata(path) != identity:
        if costs is not None:
            costs.unstable_reads += 1
        raise UnstablePythonSourceError(f"Python source changed while reading: {path}")
    # A diagnostic decoding preference cannot repair invalid source or supply
    # a different program. Qualify the exact member before normalizing the
    # text snapshot's newlines for its existing callers.
    text = raw.decode("utf-8")
    if (
        encoding != "utf-8"
        and not raw.startswith(BOM_UTF8)
        and raw.decode(encoding, errors) != text
    ):
        raise PythonSourceEncodingError(
            "requested decoding differs from the UTF-8 member",
            (absolute_path, 1, 1, None),
        )
    return PythonSourceSnapshot(
        _filename=absolute_path,
        _text=text,
        identity=identity,
        _syntax_key=python_syntax_key(raw, grammar=grammar),
    )


# Large modules expand to many times their source size in CPython nodes.
_cached_source = lru_cache(maxsize=16)(_stable_source)


def read_python_source(
    path: str | Path,
    *,
    encoding: str = "utf-8",
    errors: str = "strict",
    max_attempts: int = 3,
    fresh: bool = False,
) -> PythonSourceSnapshot:
    """Read the exact member before deciding whether syntax needs to be built.

    Filesystem metadata is only a process-local acceleration key. The cache
    never becomes repository identity authority: callers still observe a miss
    whenever device/inode/size/mtime/ctime changes, and a concurrent edit
    during the read is retried rather than cached as a stable snapshot.
    A fresh read also rechecks availability when the metadata is unchanged.
    """
    absolute, candidate = absolute_file_path(path)
    costs = current_source_costs.get()
    if costs is not None and candidate is path:
        costs.path_reuses += 1
    read = _stable_source if fresh else _cached_source
    last_error: UnstablePythonSourceError | None = None
    for _ in range(max_attempts):
        identity = _metadata(candidate)
        grammar = python_ast_signature()
        if costs is not None:
            costs.lookups += 1
            costs.forced += fresh
        try:
            return read(absolute, identity, encoding, errors, grammar)
        except UnstablePythonSourceError as exc:
            last_error = exc
    if last_error is not None:
        raise last_error
    raise UnstablePythonSourceError(f"could not read stable Python source: {candidate}")


def read_python_ast(
    path: str | Path,
    *,
    encoding: str = "utf-8",
    errors: str = "strict",
    max_attempts: int = 3,
) -> PythonAstSnapshot:
    """Return a parsed snapshot, reporting syntax and encoding failures eagerly."""
    return read_python_source(
        path, encoding=encoding, errors=errors, max_attempts=max_attempts
    ).parsed


def ast_cache_info() -> _CacheInfo:
    """Count stable snapshot lookups, including those satisfied without parsing."""
    return _cached_source.cache_info()


def clear_ast_cache() -> None:
    _cached_source.cache_clear()


__all__ = [
    "UNQUALIFIED_SOURCE_ENCODING",
    "PythonAstSnapshot",
    "PythonSourceSnapshot",
    "PythonSourceCosts",
    "PythonSourceEncodingError",
    "UnstablePythonSourceError",
    "ast_cache_info",
    "clear_ast_cache",
    "current_source_costs",
    "iter_python_statement_contexts",
    "note_computed_receiver_proof",
    "note_overlap_indexed_only",
    "note_receiver",
    "note_receiver_group",
    "note_python_tree_use",
    "observe_parse_origin",
    "observe_parse_costs",
    "observe_parse_phase",
    "parse_phase_costs",
    "parse_python_ast",
    "python_ast_session",
    "python_ast_signature",
    "qualify_python_source_encoding",
    "read_python_ast",
    "read_python_source",
]
