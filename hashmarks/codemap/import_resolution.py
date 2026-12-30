from __future__ import annotations

import ast
import os
import posixpath
from collections import OrderedDict, deque
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from itertools import islice, pairwise
from pathlib import Path, PurePosixPath
from time import perf_counter_ns
from typing import TYPE_CHECKING, overload

from hashmarks.paths import is_canonical_member_path
from hashmarks.python_ast_cache import (
    current_source_costs,
    note_computed_receiver_proof,
    note_receiver,
    observe_parse_origin,
    parse_python_ast,
    read_python_ast,
    read_python_source,
)

from .decision_session import diagnostic_stage
from .go_module_declaration import declared_go_module
from .model import symbol_occurrence_parts
from .parsers import artifact_key_for
from .python_call_bindings import (
    python_import_member_changed,
    python_local_call_bindings,
)
from .python_exports import (
    AllExportStatus,
    PythonExportBinding,
    current_export_costs,
    python_class_export_binding,
    python_export_bindings,
    python_expression_call_scope,
    python_import_alias_targets,
    python_import_target,
    python_may_reexport,
    python_reexport_targets,
    share_binding_writes,
    static_all_exports,
)
from .python_receiver import ReceiverGroup, local_receiver, note_scope

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

    from hashmarks.python_ast_cache import PythonAstSnapshot, PythonSourceSnapshot

    from .python_binding_scope import SubmoduleImport
    from .python_exports import ExportCosts
    from .repository_file_discovery import RepositoryFiles
    from .repository_source import RepositorySource


PythonImportSites = dict[tuple[int, str], ast.Import | ast.ImportFrom | None]


def python_import_spelling(path: str, module: str, target: str) -> str:
    """Expand leading dots only when the indexed source package contains that level."""
    suffix = target.lstrip(".")
    level = len(target) - len(suffix)
    if not level:
        return target
    if not module:
        return ""
    package = module.split(".")
    if PurePosixPath(path).stem != "__init__":
        package.pop()
    if len(package) < level:
        return ""
    retained = package[: len(package) - level + 1]
    return ".".join([*retained, suffix] if suffix else retained)


def python_module_prefixes(target: str) -> tuple[str, ...]:
    """Return qualified module spellings in longest-first resolution order."""
    prefixes = []
    while target:
        prefixes.append(target)
        target = target.rpartition(".")[0]
    return tuple(prefixes)


def unique_python_module_owner(
    prefixes: tuple[str, ...], paths_for: Callable[[str], Sequence[str] | None]
) -> str | None:
    """A collision at the longest observed prefix cannot qualify a shorter one."""
    for prefix in prefixes:
        if paths := paths_for(prefix):
            return paths[0] if len(paths) == 1 else None
    return None


@dataclass
class _OwnerWalk:
    """Request-local re-export traversal with one ambiguity owner."""

    resolver: RepositoryImports
    pythonpath: tuple[str, ...] = ()
    declarations_only: bool = False
    leaves: set[str] = field(default_factory=set)
    symbol_leaves: set[tuple[str, str]] = field(default_factory=set)
    visited: set[tuple[str, str]] = field(default_factory=set)
    unresolved: bool = False
    symbol_unresolved: bool = False

    def _binding_targets(
        self, facade_path: str, exported_name: str
    ) -> list[str] | None:
        resolver = self.resolver
        decision = resolver.files.decide(facade_path)
        qualified = decision.index and decision.evidence_visibility.value == "source"
        if not qualified:
            self.symbol_unresolved = True
        symbols = resolver.reads.symbols_for_path(facade_path)
        has_local_symbol = any(
            str(symbol.get("name") or "") == exported_name for symbol in symbols
        )
        observed = (
            resolver._python_export_observation(facade_path, exported_name)
            if facade_path.endswith(".py")
            else PythonExportBinding("unknown")
        )
        kind, binding_targets = observed.kind, list(observed.targets)
        if kind in {"local", "module"}:
            self.leaves.add(facade_path)
            if qualified and observed.declaration is not None:
                rows = observed.declaration_rows(exported_name, symbols)
                if len(rows) == 1:
                    self.symbol_leaves.add((facade_path, str(rows[0]["qualname"])))
                else:
                    self.symbol_unresolved = True
            return None
        targets = (
            binding_targets
            if kind in {"reexport", "ambiguous"}
            else resolver._python_reexport_targets(facade_path, exported_name)
        )
        if kind == "star" and (
            not binding_targets
            or any(
                resolver._python_star_export_authority(
                    facade_path, target, exported_name
                )
                is not True
                for target in binding_targets
            )
        ):
            self.unresolved = True
            targets = []
        if kind == "ambiguous" or (has_local_symbol and kind in {"unknown", "star"}):
            self.unresolved = True
        return targets

    def _edge_targets(self, facade_path: str, exported_name: str) -> list[str]:
        # Compact edges from Python nested scopes cannot prove a re-export.
        resolver = self.resolver
        return [
            str(edge.get("target") or "")
            for edge in resolver.store.edges_from(facade_path)
            if str(edge.get("kind") or "") == "import"
            and str(edge.get("target_short") or "") == exported_name
            and str(edge.get("target") or "")
        ][:16]

    def _follow_target(self, facade_path: str, target: str, depth: int) -> bool:
        resolver = self.resolver
        nested_name = target.lstrip(".").rsplit(".", 1)[-1]
        if self.declarations_only:
            # A parent package may be a valid file-level dependency even when
            # the module named by this from-import supplies no declaration.
            owners = resolver._python_from_target_paths(facade_path, target)
            if len(owners) != 1:
                self.symbol_unresolved = True
        else:
            owners = resolver._resolve_import_paths(
                facade_path, target, pythonpath=self.pythonpath
            )[:20]
        if len(owners) > 1:
            self.unresolved = True
        progress = False
        for owner in owners:
            if owner == facade_path:
                continue
            progress = True
            self.visit(owner, nested_name, depth + 1)
        return progress

    def visit(self, facade_path: str, exported_name: str, depth: int) -> None:
        key = (facade_path, exported_name)
        if key in self.visited:
            self.unresolved = True
            return
        self.visited.add(key)
        targets = self._binding_targets(facade_path, exported_name)
        if targets is None:
            return
        if not targets and not facade_path.endswith((".py", ".pyi")):
            targets = self._edge_targets(facade_path, exported_name)
        if not targets or depth >= 8:
            self.unresolved = True
            return
        progress = [
            self._follow_target(facade_path, target, depth) for target in targets
        ]
        if not any(progress):
            self.unresolved = True


@dataclass
class _CallReferenceSearch:
    """Bounded request-local reverse nomination over the existing edge index."""

    resolver: RepositoryImports
    target: tuple[str, str]
    remaining: int
    frontier: deque[tuple[str, int]]
    visited: set[str] = field(default_factory=set)
    rows: list[dict[str, object]] = field(default_factory=list)
    reasons: set[str] = field(default_factory=set)

    def _aliases(self, path: str, name: str, local: bool, depth: int) -> None:
        aliases, reasons = self.resolver._python_reverse_import_aliases(
            path, name, self.target, include_local=local
        )
        self.reasons.update(reasons)
        for alias in aliases:
            if alias in self.visited:
                continue
            if depth >= 8:
                self.reasons.add("alias-depth-limit")
            else:
                self.frontier.append((alias, depth + 1))

    def _read(self, name: str, depth: int) -> None:
        # The shared reference reader supports one lookahead row even at 1,024.
        # Charge the observed prefix before filtering kinds or visibility.
        refs = self.resolver.reads.refs_many(
            [name], limit_per_target=self.remaining + 1
        )[name]
        if len(refs) > self.remaining:
            self.reasons.add("reference-limit")
        selected = refs[: self.remaining]
        self.remaining -= len(selected)
        imports: dict[str, bool] = {}
        members: set[str] = set()
        for row in selected:
            path = str(row["path"])
            if str(row.get("evidence_visibility")) != "source":
                self.reasons.add("source-unavailable")
                continue
            if row.get("kind") == "call":
                self.rows.append(row)
                members.add(path)
            elif row.get("kind") == "import" and self.target[0].endswith(".py"):
                imports[path] = imports.get(path, False) or bool(row.get("source"))
        # Only the selected, visible prefix contributes to this lookup.
        self.resolver.store.preload_reconciliation_rows(members | imports.keys())
        for path, local in imports.items():
            self._aliases(path, name, local, depth)

    def run(self) -> tuple[list[dict[str, object]], list[str]]:
        while self.frontier:
            name, depth = self.frontier.popleft()
            if name in self.visited:
                continue
            if not self.remaining:
                self.reasons.add("reference-limit")
                break
            self.visited.add(name)
            self._read(name, depth)
        return self.rows, sorted(self.reasons)


_MAX_CACHED_CALL_INPUTS = 512
# Operation-local snapshot memo: byte-bound like the session tree cache,
# without its 32-entry count cap, which thrashed on many small files.
# Dropped with the inputs when the enclosing read finishes.
_MAX_CALL_SNAPSHOT_BYTES = 8 * 1024 * 1024


@dataclass(slots=True)
class _PythonCallInputs:
    """Track actual syntax inputs, including aliases and rejected candidates."""

    keys: dict[str, tuple[str, bytes]] = field(default_factory=dict)
    snapshots: OrderedDict[str, PythonSourceSnapshot] = field(
        default_factory=OrderedDict
    )
    snapshot_bytes: int = 0
    overlap_paths: frozenset[str] | None = None
    reusable: bool = True
    active: bool = True

    def _memoize(self, path: str, source: PythonSourceSnapshot) -> None:
        if source.size_bytes > _MAX_CALL_SNAPSHOT_BYTES:
            return
        self.snapshots[path] = source
        self.snapshot_bytes += source.size_bytes
        while (
            len(self.snapshots) > _MAX_CACHED_CALL_INPUTS
            or self.snapshot_bytes > _MAX_CALL_SNAPSHOT_BYTES
        ):
            _evicted, snapshot = self.snapshots.popitem(last=False)
            self.snapshot_bytes -= snapshot.size_bytes

    def take_snapshots(self) -> dict[str, PythonSourceSnapshot]:
        """Move the bounded memo to the remaining consumers of this read."""
        snapshots, self.snapshots = self.snapshots, OrderedDict()
        self.snapshot_bytes = 0
        return snapshots

    def read(self, files: RepositoryFiles, path: str) -> PythonAstSnapshot:
        return self.source(files, path).parsed

    def source(self, files: RepositoryFiles, path: str) -> PythonSourceSnapshot:
        # A previous parser hit cannot establish readability for this request.
        previous = self.keys.get(path)
        member = files._spelled_path(path)
        source = read_python_source(member, fresh=previous is None)
        if previous is not None and source.syntax_key != previous:
            # The cached parse and the first stable read disagree.
            self.reusable = False
            source = read_python_source(member, fresh=True)
        if previous is not None:
            memoized = self.snapshots.get(path)
            if (
                memoized is not None
                and memoized.identity == source.identity
                and memoized.syntax_key == source.syntax_key
            ):
                self.snapshots.move_to_end(path)
                if (costs := current_source_costs.get()) is not None:
                    costs.snapshot_reuses += 1
                return memoized
        if previous is None:
            if len(self.keys) < _MAX_CACHED_CALL_INPUTS and is_canonical_member_path(
                path
            ):
                self.keys[path] = source.syntax_key
                self._memoize(path, source)
            else:
                # Literal host spellings can still inform locality, but cannot
                # be revalidated through a different repository lookup key.
                self.reusable = False
        return source


class RepositoryImports:
    """Own bounded repository import, alias and re-export identity."""

    def __init__(
        self,
        source: RepositorySource,
    ) -> None:
        self.files = source.files
        self.source = source
        self.reads = source.reads
        self.store = source.store
        self.workspace = source.workspace
        self._call_inputs: ContextVar[_PythonCallInputs | None] = ContextVar(
            "python_call_inputs", default=None
        )

    @contextmanager
    def _observe_call_inputs(self) -> Iterator[_PythonCallInputs]:
        inputs = _PythonCallInputs()
        token = self._call_inputs.set(inputs)
        try:
            with share_binding_writes():
                yield inputs
        finally:
            inputs.active = False
            inputs.snapshots.clear()
            inputs.snapshot_bytes = 0
            self._call_inputs.reset(token)

    @overload
    def _read_python_ast(self, path: str) -> PythonAstSnapshot: ...

    @overload
    def _read_python_ast(
        self, path: str, *, export_name: str
    ) -> PythonAstSnapshot | None: ...

    def _read_python_ast(
        self, path: str, *, export_name: str | None = None
    ) -> PythonAstSnapshot | None:
        """Both export probes independently check the live source before filtering."""
        inputs = self._call_inputs.get()
        if inputs is None or not inputs.active:
            return read_python_ast(self.workspace / path)
        try:
            if export_name is None:
                return inputs.read(self.files, path)
            source = inputs.source(self.files, path)
            # Even an out-of-sample export may supply a complete tree to
            # an identical sample input after its own byte and grammar checks.
            if (
                inputs.overlap_paths is None
                and not source.may_spell_binding(export_name)
                and self._indexed_python_source(path, source)
            ):
                return None
            return source.parsed
        except (OSError, UnicodeError, SyntaxError, ValueError):
            inputs.reusable = False
            raise

    def _indexed_python_source(self, path: str, source: PythonSourceSnapshot) -> bool:
        """Require a successful visible parse of this exact live input."""
        artifact = self.store.retained_python_artifact(path)
        return artifact is not None and artifact == artifact_key_for(
            source.file_digest,
            "python",
            path=path,
            range_provider=self.source.index.range_provider,
        )

    def _computed_scope_proven(
        self, path: str, source: PythonSourceSnapshot, owner: str
    ) -> bool:
        # The computed receiver marker cannot be a Python identifier. The
        # expression walker therefore finds no named receiver, but must still
        # report uncertainty if the enclosing callable is absent or ambiguous.
        if not self._indexed_python_source(path, source):
            return False
        if not owner:
            return True
        if symbol_occurrence_parts(owner)[1] is not None:
            return False
        rows = self.store.visible_symbol_candidates(owner, path=path, limit=2)
        return (
            len(rows) == 1
            and rows[0]["qualname"] == owner
            and rows[0]["kind"] in {"function", "method"}
        )

    def _call_syntax(
        self,
        inputs: _PythonCallInputs,
        path: str,
        owner: str,
        target: str,
        line: int,
        group: ReceiverGroup | None,
    ) -> tuple[PythonAstSnapshot | None, str]:
        source = inputs.source(self.files, path)
        computed = target.startswith("<expression>.")
        if "parsed" in vars(source):
            return source.parsed, ""
        sampled = inputs.overlap_paths is not None and path in inputs.overlap_paths
        if (
            computed
            and not sampled
            and self._computed_scope_proven(path, source, owner)
        ):
            note_computed_receiver_proof()
            return None, "outer"
        if group is not None and not computed:
            kind = None
            if sampled:
                group.reason = "overlap_sample"
            elif inputs.snapshots.get(path) is source:
                kind = local_receiver(self, path, source, (owner, target, line), group)
            else:
                group.reason = "snapshot_unavailable"
            # Qualified resolution rereads the source before deciding the
            # root binding. Preserve that live check even on a local proof.
            if (
                kind
                and inputs.source(self.files, path) is source
                and self.files.decide(path).evidence_visibility.value == "source"
            ):
                note_receiver(
                    kind,
                    function=source.syntax_key,
                    grouped=len(group.calls) > 1,
                    large=group.large,
                    disjoint=group.disjoint,
                )
                return None, "local"
            if kind:
                group.reason = "source_changed"
        with observe_parse_origin(
            "computed_receiver" if computed else "call_resolution",
            fallback=group.reason if group else "outside_caller_group",
        ):
            return source.parsed, ""

    def _python_call_scope(
        self,
        path: str,
        owner: str,
        target: str,
        line: int,
        *,
        group: ReceiverGroup | None = None,
    ) -> tuple[PythonAstSnapshot | None, str]:
        """Keep the live read even when the indexed callable suffices."""
        note_receiver("unresolved")  # Close any prior, unclassified request.
        inputs = self._call_inputs.get()
        try:
            if inputs is not None and inputs.active:
                snapshot, scope = self._call_syntax(
                    inputs, path, owner, target, line, group
                )
                if snapshot is None:
                    return None, scope
            else:
                snapshot = self._read_python_ast(path)
        except (OSError, SyntaxError, UnicodeError, ValueError):
            if inputs is not None and inputs.active:
                inputs.reusable = False
            note_receiver("unresolved")
            return None, "uncertain"
        scope = python_expression_call_scope(
            snapshot, owner, target.split(".", 1)[0], line
        )
        note_scope(target, scope)
        return snapshot, scope

    """Own repository import/re-export identity resolution for CodeMap evidence."""

    def module_for_path(self, path: str) -> str | None:
        target = PurePosixPath(path)
        if target.suffix not in {".py", ".pyi"}:
            return None
        parts = list(target.parts)
        if not parts:
            return None
        if target.stem == "__init__":
            parts = parts[:-1]
        else:
            parts[-1] = target.stem
        if not parts:
            return None
        # Package components above a non-top-level module must be backed by
        # __init__.py/__init__.pyi; otherwise do not invent import identity.
        if len(parts) > 1 and not self._python_package_chain_exists(parts[:-1]):
            return None
        return ".".join(parts)

    def _python_package_chain_exists(self, packages: list[str]) -> bool:
        current = PurePosixPath()
        for package in packages:
            current = current / package
            if not (
                (self.workspace / current / "__init__.py").is_file()
                or (self.workspace / current / "__init__.pyi").is_file()
            ):
                return False
        return True

    @diagnostic_stage("target.reverse_references")
    def _python_call_reference_candidates(
        self, row: Mapping[str, object], limit: int
    ) -> tuple[list[dict[str, object]], list[str]]:
        search = _CallReferenceSearch(
            self,
            (str(row["path"]), str(row["qualname"])),
            limit,
            deque([(str(row["name"]), 0)]),
        )
        return search.run()

    def _python_reverse_import_aliases(
        self, path: str, name: str, target: tuple[str, str], *, include_local: bool
    ) -> tuple[list[str], set[str]]:
        decision = self.files.decide(path)
        if (
            not path.endswith(".py")
            or not decision.index
            or decision.evidence_visibility.value != "source"
        ):
            return [], {"source-unavailable"}
        try:
            with observe_parse_origin("reverse_alias"):
                snapshot = self._read_python_ast(path)
        except (OSError, UnicodeError, SyntaxError, ValueError):
            return [], {"source-unavailable"}
        candidates = python_import_alias_targets(snapshot.tree, name)
        module_count = len(candidates)
        reasons: set[str] = set()
        # A file has one occurrence budget across all functions. Probe the
        # seventeenth occurrence before deduplicating repeated alias spellings.
        if include_local and module_count <= 16:
            facts = python_local_call_bindings(snapshot)
            if facts.imported_member_writes is None:
                reasons.add("binding-unavailable")
            candidates.extend(
                islice(facts.function_from_aliases(name), 17 - module_count)
            )
        if len(candidates) > 16:
            reasons.add("alias-occurrence-limit")
        aliases, unresolved = self._qualified_reverse_aliases(
            path, target, candidates[:16], module_count
        )
        if unresolved:
            reasons.add("alias-unresolved")
        return aliases, reasons

    def _qualified_reverse_aliases(
        self,
        path: str,
        target: tuple[str, str],
        candidates: Sequence[tuple[str, str]],
        module_count: int,
    ) -> tuple[list[str], bool]:
        """Only follow module aliases whose current export still identifies the target."""
        aliases = []
        uncertain = False
        for index, (alias, imported) in enumerate(candidates):
            symbols, unresolved = self._resolve_import_symbol_evidence(path, imported)
            if unresolved:
                uncertain = True
                continue
            if symbols != [target]:
                continue
            # Local aliases nominate calls only. The forward resolver must
            # still prove the binding at each call site in its own scope.
            if index >= module_count:
                aliases.append(alias)
                continue
            kind, targets = self._python_export_binding(path, alias)
            if kind == "reexport" and targets == [imported]:
                aliases.append(alias)
            elif kind in {"ambiguous", "unknown", "star"}:
                uncertain = True
        return sorted(set(aliases)), uncertain

    def _python_imported_call_name(self, source_path: str, called_name: str) -> str:
        """Nominate the declared imported spelling; this alone proves no owner."""
        kind, targets = self._python_export_binding(source_path, called_name)
        if kind == "reexport" and len(targets) == 1:
            symbols, unresolved = self._resolve_import_symbol_evidence(
                source_path, targets[0]
            )
            if not unresolved and len(symbols) == 1:
                return symbols[0][1]
        return called_name

    def _python_export_is_declaration(self, path: str, name: str) -> bool:
        decision = self.files.decide(path)
        if not decision.index or decision.evidence_visibility.value != "source":
            return False
        return self._python_export_observation(path, name).declaration is not None

    def _python_from_call_evidence(
        self,
        source_path: str,
        target: str,
        *,
        caller: PythonAstSnapshot,
        supporting_bindings: set[tuple[str, str]],
    ) -> tuple[list[tuple[str, str]], bool]:
        """Only direct calls may distinguish an unindexed import from an uncertain owner."""
        module, _, name = target.rpartition(".")
        if not target.startswith(".") and not self.reads.module_paths(module):
            return [], self._unindexed_python_call_uncertain(
                source_path, module, name, caller
            )
        return self._resolve_import_symbol_evidence(
            source_path, target, caller=caller, supporting_bindings=supporting_bindings
        )

    def _unindexed_python_call_uncertain(
        self, source_path: str, module: str, name: str, caller: PythonAstSnapshot | None
    ) -> bool:
        """An unindexed member can still belong to an indexed namespace."""
        root = module.partition(".")[0]
        if (
            not root
            or caller is None
            or self.files.decide(source_path).evidence_visibility.value != "source"
            or self.reads.has_python_import_root(root)
        ):
            return True
        return python_import_member_changed(
            caller,
            module,
            name,
            relative_package=lambda level: self._python_relative_module_candidate(
                source_path, "." * level
            ),
        )

    @diagnostic_stage("target.import_resolution")
    def _resolve_import_symbol_evidence(
        self,
        source_path: str,
        target: str,
        *,
        caller: PythonAstSnapshot | None = None,
        member: str | None = None,
        supporting_bindings: set[tuple[str, str]] | None = None,
    ) -> tuple[list[tuple[str, str]], bool]:
        """Expose exact declaration leaves from the existing bounded import walk."""
        paths = self._python_from_target_paths(source_path, target)
        name = target.lstrip(".").rsplit(".", 1)[-1]
        bindings = python_local_call_bindings(caller) if caller is not None else None
        if bindings is not None and bindings.imported_member_writes is None:
            return [], True
        writes = bindings is not None and (
            bindings.may_have_import_writes() or bool(bindings.submodule_imports)
        )
        supporting: set[tuple[str, str]] | None = (
            set() if writes or supporting_bindings is not None else None
        )
        symbols, unresolved = self._python_member_symbol_evidence(
            paths,
            name,
            unresolved=len(paths) != 1,
            supporting_bindings=supporting,
            member=member,
        )
        if supporting_bindings is not None and supporting:
            supporting_bindings.update(supporting)
        # A caller can patch the selected function through a different alias
        # of its defining module, even when it imports via a facade.
        if (
            writes
            and supporting
            and not unresolved
            and self._python_import_members_changed(
                source_path, caller, supporting, member=member
            )
        ):
            return [], True
        return symbols, unresolved

    def _python_import_members_changed(
        self,
        source_path: str,
        snapshot: PythonAstSnapshot | None,
        supporting: set[tuple[str, str]],
        *,
        member: str | None = None,
    ) -> bool:
        """Check writes to any witness, relative to the source making the write."""
        if snapshot is None:
            return True
        bindings = python_local_call_bindings(snapshot)
        packages = {
            path
            for path, _ in supporting
            if path != source_path and path.endswith("/__init__.py")
        }
        if not bindings.may_have_import_writes() and not (
            packages and bindings.submodule_imports
        ):
            return False
        rows = self.reads.file_rows(path for path, _ in supporting)
        for path, exported in supporting:
            module = str(rows.get(path, {}).get("module_name") or "")
            if path in packages and self._loads_package_member(
                source_path, bindings.submodule_imports, f"{module}.{exported}"
            ):
                return True
            if not module or python_import_member_changed(
                snapshot,
                module,
                f"{exported}.{member}" if member else exported,
                relative_package=lambda level: self._python_relative_module_candidate(
                    source_path, "." * level
                ),
            ):
                return True
        return False

    def _loads_package_member(
        self,
        source_path: str,
        imports: frozenset[SubmoduleImport],
        target: str,
        *,
        after: tuple[int, int] = (0, 0),
    ) -> bool:
        """A child module can occupy its parent's same-named attribute."""
        for spelling, position in imports:
            if position is not None and position <= after:
                continue
            module = (
                self._python_relative_module_candidate(source_path, spelling)
                if spelling.startswith(".")
                else spelling
            )
            if module == target or module.startswith(target + "."):
                return True
        return False

    def _package_child_conflict(self, owner: str, module: str) -> bool:
        """Check the parent binding independently of the child file's name."""
        parent, _, child = module.rpartition(".")
        self.source.ensure_current(owner)
        snapshot = self._python_binding_snapshot(owner, child)
        if snapshot is None:
            return True
        exports = python_export_bindings(
            os.path.abspath(self.files._spelled_path(owner)),
            snapshot.identity,
            snapshot.tree,
        )
        binding = exports.binding(child)
        if (
            binding.kind in {"ambiguous", "star"}
            or sum(child in names for names in exports.writes.values()) > 1
        ):
            return True
        if binding.kind == "unknown":
            return False
        if binding.module_import is not None:
            return binding.module_import.name != module
        # A package may explicitly publish the very module being requested.
        if binding.kind == "reexport" and len(binding.targets) == 1:
            return python_import_spelling(owner, parent, binding.targets[0]) != module
        imports = python_local_call_bindings(snapshot).submodule_imports
        # A prior 'from . import child' may precede a later reassignment.
        aliases = python_import_alias_targets(snapshot.tree, child)
        return (
            self._loads_package_member(owner, imports, module)
            or len(aliases) > 16
            or any(
                python_import_spelling(owner, parent, target) == module
                for _, target in aliases
            )
        )

    def _module_receiver_conflict(
        self, module: str, member: str, alias: ast.alias
    ) -> bool:
        """A module load and a package attribute can share a spelling."""
        requested = f"{module}.{member}"
        if alias.name == requested or alias.name.startswith(requested + "."):
            return True
        if "." not in module:
            return False
        prefixes = python_module_prefixes(module)
        self.reads.preload_module_paths(prefixes[1:])
        for qualified, parent in pairwise(prefixes):
            owners = self.reads.module_paths(parent)
            if owners and (
                len(owners) != 1
                or not owners[0].endswith("/__init__.py")
                or self.files.decide(owners[0]).evidence_visibility.value != "source"
                or self._package_child_conflict(owners[0], qualified)
            ):
                return True
        return False

    def _python_module_call_evidence(
        self,
        source_path: str,
        binding: PythonExportBinding,
        target: str,
        snapshot: PythonAstSnapshot | None,
        *,
        supporting_bindings: set[tuple[str, str]] | None = None,
        field_name: str | None = None,
    ) -> tuple[list[tuple[str, str]], bool]:
        """Qualify one member of a module named by an explicit Python import."""
        alias = binding.module_import
        if alias is None:
            return [], True
        receiver, _, member = target.rpartition(".")
        if alias.asname:
            if receiver != alias.asname:
                return [], False
            module = alias.name
        else:
            # 'import pkg.sub' binds pkg and loads pkg.sub. 'import pkg' alone
            # supplies no evidence that an arbitrary pkg.sub was loaded.
            if receiver != alias.name and not alias.name.startswith(receiver + "."):
                return [], False
            module = receiver
        paths = self.reads.module_paths(module)
        if len(paths) != 1:
            return [], bool(paths) or (
                field_name is None
                and self._unindexed_python_call_uncertain(
                    source_path, module, member, snapshot
                )
            )
        if self._module_receiver_conflict(
            module, member, alias
        ) or python_import_member_changed(
            snapshot,
            module,
            member if field_name is None else f"{member}.{field_name}",
            relative_package=lambda level: self._python_relative_module_candidate(
                source_path, "." * level
            ),
        ):
            return [], True
        supporting: set[tuple[str, str]] = set()
        symbols, unresolved = self._python_member_symbol_evidence(
            paths,
            member,
            supporting_bindings=supporting,
            start_depth=0 if field_name is None else 1,
            member=field_name,
        )
        if supporting_bindings is not None:
            supporting_bindings.update(supporting)
        return symbols, unresolved or self._python_import_members_changed(
            source_path, snapshot, supporting, member=field_name
        )

    def _python_binding_snapshot(
        self, path: str, name: str
    ) -> PythonAstSnapshot | None:
        """A syntactic export does not survive competing namespace writes."""
        try:
            snapshot = self._read_python_ast(path)
        except (OSError, UnicodeError, SyntaxError, ValueError):
            return None
        if python_local_call_bindings(snapshot).module_name_changed(name):
            return None
        return snapshot

    def python_direct_callable(
        self,
        path: str,
        binding: PythonExportBinding,
        witnesses: set[tuple[str, str]] | None = None,
    ) -> bool:
        """Qualify the published declaration for a direct call, never member lookup."""
        if binding.unwrapped_declaration:
            return True
        node = binding.declaration
        if not isinstance(node, ast.ClassDef):
            return False
        snapshot = self._python_binding_snapshot(path, node.name)
        if snapshot is None or node not in snapshot.tree.body:
            return False
        local = python_local_call_bindings(snapshot)
        if (
            node.lineno not in local.dataclass_constructors
            or local.dataclass_decorator_may_change()
        ):
            return False
        # A local module or ambiguous import cannot establish stdlib semantics.
        owners, uncertain = self._resolve_import_owner_evidence(path, "dataclasses")
        if owners or uncertain:
            return False
        return all(
            (witness := self._python_binding_snapshot(source, name)) is not None
            and not python_local_call_bindings(witness).dataclass_decorator_may_change()
            for source, name in witnesses or ()
            if source != path
        )

    def _field_binding_current(self, path: str, name: str, field_name: str) -> bool:
        """Check each witnessed export for rebinding or mutation of this field."""
        snapshot = self._python_binding_snapshot(path, name)
        if snapshot is None:
            return False
        binding = self._python_export_observation(path, name)
        if isinstance(binding.declaration, ast.ClassDef):
            local = python_local_call_bindings(snapshot)
            return (
                binding.unwrapped_declaration
                and not local.class_member_may_be_changed(
                    binding.declaration, field_name
                )
            )
        return (
            binding.kind in {"reexport", "star"}
            and len(binding.targets) == 1
            and not python_import_member_changed(
                snapshot,
                binding.targets[0],
                field_name,
                relative_package=lambda level: self._python_relative_module_candidate(
                    path, "." * level
                ),
            )
        )

    def python_class_field_origin(
        self, path: str, owner: str, field_name: str
    ) -> tuple[str, str, tuple[str, ...]] | None:
        """Follow one imported class spelling through the normal bounded symbol walk."""
        supporting: set[tuple[str, str]] = set()
        receiver, _, name = owner.rpartition(".")
        if receiver:
            root = receiver.split(".")[0]
            binding = self._python_export_observation(path, root)
            snapshot = self._python_binding_snapshot(path, root)
            if snapshot is None:
                return None
            symbols, unresolved = self._python_module_call_evidence(
                path,
                binding,
                owner,
                snapshot,
                supporting_bindings=supporting,
                field_name=field_name,
            )
        else:
            symbols, unresolved = self._python_member_symbol_evidence(
                [path], name, supporting_bindings=supporting, member=field_name
            )
        if unresolved or len(symbols) != 1:
            return None
        if not all(
            self._field_binding_current(p, n, field_name) for p, n in supporting
        ):
            return None
        file, symbol = symbols[0]
        return file, symbol, tuple(sorted({path, *(p for p, _ in supporting)}))

    def python_import_sites(self, path: str) -> PythonImportSites:
        """Identify authored import forms on the same revision as the indexed edges."""
        self.source.ensure_current(path)
        _, raw = self.source.member(path, include_bytes=True)
        if raw is None:
            return {}
        try:
            tree = parse_python_ast(raw, filename=path)
        except (SyntaxError, ValueError):
            return {}
        sites: PythonImportSites = {}
        for node in ast.walk(tree):
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                for alias in node.names:
                    target = (
                        python_import_target(node, alias.name)
                        if isinstance(node, ast.ImportFrom)
                        else alias.name
                    )
                    key = (alias.lineno, target)
                    # A plain import and a from-import can share both line and target.
                    sites[key] = (
                        node if type(sites.get(key, node)) is type(node) else None
                    )
        return sites

    def python_dependency_symbols(
        self, path: str, target: str, site: ast.Import | ast.ImportFrom | None
    ) -> tuple[list[dict[str, object]], str]:
        """Qualify a declaration in the authored module, including supported re-exports."""
        if isinstance(site, ast.Import):
            return [], "module-import"
        member = target.rsplit(".", 1)[-1]
        if site is None or member == "*":
            return [], "unresolved"
        paths = self._python_from_target_paths(path, target)
        if (
            len(paths) != 1
            or self.files.decide(paths[0]).evidence_visibility.value != "source"
        ):
            return [], "unresolved"
        symbols, unresolved = self._python_member_symbol_evidence(paths, member)
        if unresolved or len(symbols) != 1:
            kind, _ = self._python_export_binding(paths[0], member)
            if kind not in {"local", "ambiguous"}:
                return [], "unresolved"
            candidates = [
                row
                for row in self.reads.symbols_for_path(paths[0])
                if row["name"] == member and row["parent"] is None
            ]
            return candidates, "unresolved"
        owner, qualname = symbols[0]
        rows = [
            row
            for row in self.reads.symbols_for_path(owner)
            if row["qualname"] == qualname
        ]
        return (rows, "qualified-import") if len(rows) == 1 else ([], "unresolved")

    def _python_member_symbol_evidence(
        self,
        paths: list[str],
        name: str,
        *,
        unresolved: bool = False,
        supporting_bindings: set[tuple[str, str]] | None = None,
        start_depth: int = 0,
        member: str | None = None,
    ) -> tuple[list[tuple[str, str]], bool]:
        walk = _OwnerWalk(self, declarations_only=True, unresolved=unresolved)
        for path in paths[:20]:
            walk.visit(path, name, start_depth)
        if supporting_bindings is not None:
            supporting_bindings.update(walk.visited)
        unresolved = (
            walk.unresolved
            or walk.symbol_unresolved
            or len(paths) > 20
            or len(walk.symbol_leaves) > 1
            or (bool(paths) and not walk.symbol_leaves)
        )
        # A facade can change the defining member even when it imports
        # through a second facade under another spelling.
        if not unresolved and walk.symbol_leaves:
            unresolved = self._python_witnesses_changed(walk.visited, member)
        return sorted(walk.symbol_leaves), unresolved

    def _python_witnesses_changed(
        self, supporting: set[tuple[str, str]], member: str | None
    ) -> bool:
        """Check each admitted file for writes to any spelling of this member."""
        return any(
            self._python_import_members_changed(
                path,
                self._python_binding_snapshot(path, name),
                supporting,
                member=member,
            )
            for path, name in supporting
        )

    def _python_from_target_paths(self, path: str, target: str) -> list[str]:
        """Resolve the containing module exactly before looking up its imported member."""
        bare = target.lstrip(".")
        module = bare.rpartition(".")[0]
        if target.startswith("."):
            module = self._python_relative_module_candidate(
                path, target[: len(target) - len(bare)] + module
            )
        return self.reads.module_paths(module) if module else []

    def _python_reexport_targets(
        self, facade_path: str, exported_name: str
    ) -> list[str]:
        """Return bounded Python import targets that expose ``exported_name``.

        This is intentionally syntax-only repository evidence.  It preserves
        ``as`` aliases (which the compact edge store does not encode) and expands
        a star import only for the single name currently being qualified.  Parse
        failures simply contribute no extra authority.
        """
        if not facade_path.endswith(".py") or not exported_name:
            return []
        try:
            snapshot = self._read_python_ast(facade_path, export_name=exported_name)
        except (OSError, UnicodeError, SyntaxError, ValueError):
            return []
        costs = current_export_costs()
        if snapshot is None:
            if costs is not None:
                costs.reexport_filters += 1
            return []
        # The second read can see different bytes. Consult only the index
        # attached to this exact tree, path and stable snapshot identity.
        if not python_may_reexport(
            os.path.abspath(self.files._spelled_path(facade_path)),
            snapshot,
            exported_name,
        ):
            if costs is not None:
                costs.reexport_index_filters += 1
            return []
        if costs is not None:
            costs.reexport_scans += 1
        return python_reexport_targets(snapshot.tree, exported_name)

    def _python_export_binding(
        self, facade_path: str, exported_name: str, *, before_line: int | None = None
    ) -> tuple[str, list[str]]:
        """Return conservative top-level binding authority for one exported name.

        Multiple re-export statements remain ambiguous even though Python runtime
        ordering can overwrite a binding: repository ownership must not depend on
        import execution order.  A single direct re-export and a local binding can
        however be ordered exactly when both are unconditional top-level statements.
        """
        if not facade_path.endswith(".py") or not exported_name:
            return "unknown", []
        observed = self._python_export_observation(
            facade_path, exported_name, before_line=before_line
        )
        return observed.kind, list(observed.targets)

    def _export_snapshot(
        self, path: str, name: str, costs: ExportCosts | None
    ) -> PythonAstSnapshot | None:
        """Attribute only the source lookup, excluding package and binding work."""
        token = current_source_costs.set(costs.source) if costs is not None else None
        try:
            snapshot = self._read_python_ast(path, export_name=name)
            if snapshot is None and costs is not None:
                costs.requests += 1
                costs.source_filters += 1
            return snapshot
        except (OSError, UnicodeError, SyntaxError, ValueError):
            if costs is not None:
                costs.source.failures += 1
            return None
        finally:
            if token is not None:
                current_source_costs.reset(token)

    @diagnostic_stage("target.export_observation")
    def _python_export_observation(
        self, facade_path: str, exported_name: str, *, before_line: int | None = None
    ) -> PythonExportBinding:
        """Project binding and declaration facts from one stable AST snapshot."""
        if not exported_name:
            return PythonExportBinding("unknown")
        costs = current_export_costs()
        started = perf_counter_ns() if costs is not None else 0
        self.source.ensure_current(facade_path)
        if costs is not None:
            checked = perf_counter_ns()
            costs.freshness_ns += checked - started
            started = checked
        snapshot = self._export_snapshot(facade_path, exported_name, costs)
        if costs is not None:
            loaded = perf_counter_ns()
            costs.source_ns += loaded - started
            started = loaded
        if snapshot is None:
            return PythonExportBinding("unknown")
        exports = python_export_bindings(
            os.path.abspath(self.files._spelled_path(facade_path)),
            snapshot.identity,
            snapshot.tree,
        )
        observed = exports.binding(exported_name, before_line=before_line, costs=costs)
        if costs is not None:
            costs.requests += 1
            costs.binding_ns += perf_counter_ns() - started
        if facade_path.endswith("/__init__.py") and (
            observed.declaration is not None or observed.kind == "reexport"
        ):
            # A package's own publication can follow the child import, as in
            # 'from .worker import worker'. Only later or deferred loads compete.
            published = max(
                (
                    (stmt.lineno, stmt.col_offset)
                    for stmt, names in exports.writes.items()
                    if exported_name in names
                ),
                default=(0, 0),
            )
            package = self._python_relative_module_candidate(facade_path, ".")
            if self._loads_package_member(
                facade_path,
                python_local_call_bindings(snapshot).submodule_imports,
                f"{package}.{exported_name}",
                after=published,
            ):
                return PythonExportBinding("ambiguous", observed.targets)
        return observed

    def python_base_binding(
        self,
        path: str,
        base: ast.Name | ast.Attribute,
        enclosing: str,
        parent: ast.ClassDef | None,
        snapshot: PythonAstSnapshot,
    ) -> tuple[PythonExportBinding, str]:
        """Use header-qualified names first, then an exact alias from the same tree."""
        # The caller may have obtained the base before a source refresh. Its
        # coordinates alone cannot connect it to a different revision.
        self.source.ensure_current(path)
        if not any(
            base is item
            for node in ast.walk(snapshot.tree)
            if isinstance(node, ast.ClassDef)
            for item in node.bases
        ):
            return PythonExportBinding("unknown"), ""
        if isinstance(base, ast.Name):
            observed, name = self._python_named_base_binding(
                path, base, enclosing, parent
            )
            if observed.kind != "local" or observed.declaration is not None:
                return observed, name
        origin = python_local_call_bindings(snapshot).base_origin(snapshot.tree, base)
        if origin is None:
            return PythonExportBinding("unknown"), ""
        return origin, origin.declaration.name if origin.declaration else ""

    def _python_named_base_binding(
        self, path: str, base: ast.Name, enclosing: str, parent: ast.ClassDef | None
    ) -> tuple[PythonExportBinding, str]:
        """A class header reads the enclosing class namespace before the module."""
        if parent is not None:
            observed = python_class_export_binding(
                parent, base.id, before_line=base.lineno
            )
            if observed.kind != "unknown":
                return observed, f"{enclosing}.{base.id}"
        return self._python_export_observation(
            path, base.id, before_line=base.lineno
        ), base.id

    def _python_star_export_authority(
        self, facade_path: str, target: str, exported_name: str
    ) -> bool | None:
        """Prove whether a star-import target exports one name.

        ``from module import *`` is name-sensitive: a static ``__all__`` is
        authoritative, while absent ``__all__`` exports non-underscore names.
        Dynamic or ambiguous ``__all__`` remains unknown/fail-closed.
        """
        if not exported_name:
            return False
        module_target = (
            target.rsplit(".", 1)[0]
            if "." in target.lstrip(".")
            else target.rstrip(".")
        )
        owners = self._resolve_import_paths(facade_path, module_target)[:20]
        if len(owners) != 1 or not owners[0].endswith((".py", ".pyi")):
            return None
        owner = owners[0]
        try:
            tree = self._read_python_ast(owner).tree
        except (OSError, UnicodeError, SyntaxError, ValueError):
            return None

        exports = static_all_exports(tree)
        if exports is AllExportStatus.UNKNOWN:
            return None
        if isinstance(exports, list):
            return exported_name in exports
        return not exported_name.startswith("_") and any(
            str(symbol.get("name") or "") == exported_name
            for symbol in self.reads.symbols_for_path(owner)
        )

    def _resolve_import_owner_evidence(
        self,
        source_path: str,
        target: str,
        *,
        supporting_paths: set[str] | None = None,
        pythonpath: tuple[str, ...] = (),
    ) -> tuple[list[str], bool]:
        """Resolve bounded import-owner evidence and report unresolved identity.

        The boolean is true when the qualified re-export frontier is ambiguous,
        cyclic, or continues beyond the explicit eight-hop bound.  Callers that
        make safety decisions must preserve that uncertainty rather than treating
        a facade-only resolution as proof of the underlying owner.
        """
        resolved = list(
            self._resolve_import_paths(source_path, target, pythonpath=pythonpath)
        )
        if supporting_paths is not None:
            supporting_paths.update((source_path, *resolved))
        module_candidates = self._python_import_module_candidates(source_path, target)
        direct_module = module_candidates[0] if module_candidates else ""
        if len(resolved) == 1 and direct_module:
            file_row = self.reads.file_row(resolved[0])
            if (
                file_row is not None
                and str(file_row.get("module_name") or "") == direct_module
            ):
                return resolved, False
        short = target.lstrip(".").rsplit(".", 1)[-1]
        if not short or not resolved:
            ambiguous = source_path.endswith(
                (".py", ".pyi")
            ) and self._python_import_identity_ambiguous(source_path, target)
            return resolved, ambiguous

        walk = _OwnerWalk(self, pythonpath=pythonpath)
        for facade_path in resolved[:20]:
            walk.visit(facade_path, short, 0)
        if supporting_paths is not None:
            supporting_paths.update(path for path, _name in walk.visited)
        if len(walk.leaves) > 1:
            walk.unresolved = True
        qualified = (
            sorted(walk.leaves) if len(walk.leaves) == 1 and not walk.unresolved else []
        )
        return list(dict.fromkeys([*resolved, *qualified])), walk.unresolved

    def _resolve_import_owner_paths(self, source_path: str, target: str) -> list[str]:
        """Return bounded concrete import-owner paths without collapsing ambiguity."""
        resolved, _ = self._resolve_import_owner_evidence(source_path, target)
        return resolved

    def _python_relative_module_candidate(
        self, source_path: str, candidate: str
    ) -> str:
        """Resolve a relative module against the indexed source package."""
        source_row = self.reads.file_row(source_path)
        source_module = (
            "" if source_row is None else str(source_row.get("module_name") or "")
        )
        return python_import_spelling(source_path, source_module, candidate)

    def _python_import_module_candidates(
        self, source_path: str, target: str
    ) -> tuple[str, ...]:
        """Return exact Python module candidates in resolver fallback order."""
        candidate = target.strip()
        if candidate.startswith("."):
            candidate = self._python_relative_module_candidate(source_path, candidate)
        return python_module_prefixes(candidate)

    def _resolve_python_import_paths(
        self, source_path: str, target: str, *, pythonpath: tuple[str, ...] = ()
    ) -> list[str]:
        """Resolve only uniquely owned Python module evidence.

        Multiple repository paths exposing the same qualified import identity are
        ambiguity, not deterministic ownership.  Path ordering may stabilize the
        evidence but must never choose an owner.
        """
        candidates = self._python_import_module_candidates(source_path, target)
        if not pythonpath:
            owner = unique_python_module_owner(candidates, self.reads.module_paths)
            return [owner] if owner is not None else []
        for candidate in candidates:
            resolved = set(self.reads.module_paths(candidate))
            # An explicit caller-qualified native import context only applies to
            # this observation. It never changes Index's packaging/module roots.
            if not target.startswith("."):
                resolved.update(self._pythonpath_module_paths(candidate, pythonpath))
            if resolved:
                return sorted(resolved)
        return []

    def _pythonpath_module_paths(
        self, module: str, pythonpath: tuple[str, ...]
    ) -> list[str]:
        """Observe exact module members in an explicit source-qualified context."""
        member = module.replace(".", "/")
        paths = [
            (PurePosixPath(root) / (member + suffix)).as_posix()
            for root in pythonpath
            for suffix in (".py", ".pyi", "/__init__.py", "/__init__.pyi")
        ]
        return sorted(self.reads.file_rows(paths))

    def _python_import_identity_ambiguous(self, source_path: str, target: str) -> bool:
        """Report whether the first resolvable Python module identity has >1 owner."""
        for candidate in self._python_import_module_candidates(source_path, target):
            resolved = self.reads.module_paths(candidate)
            if resolved:
                return len(resolved) > 1
        return False

    @staticmethod
    def _js_import_path_candidates(source_path: str, target: str) -> list[str]:
        """Return lexical JS/TS import candidates without repository reads."""
        if target not in {".", ".."} and not target.startswith(("./", "../")):
            return []
        # URL components and escapes are not qualified filesystem paths.
        if any(marker in target for marker in "?#%"):
            return []
        base = (Path(source_path).parent / target).as_posix()
        normalized = posixpath.normpath(base)
        if (
            posixpath.isabs(normalized)
            or normalized in {"", ".."}
            or normalized.startswith("../")
        ):
            return []
        if normalized.startswith("./"):
            normalized = normalized[2:]
        candidates = [] if normalized == "." else [normalized]
        explicit_suffix = Path(normalized).suffix.lower()
        source_variant_suffixes = {
            ".js": (".ts", ".tsx"),
            ".jsx": (".tsx", ".ts"),
            ".mjs": (".mts", ".ts"),
            ".cjs": (".cts", ".ts"),
        }
        if explicit_suffix in source_variant_suffixes:
            stem = normalized[: -len(explicit_suffix)]
            candidates.extend(
                stem + suffix for suffix in source_variant_suffixes[explicit_suffix]
            )
        candidates.extend(
            normalized + suffix
            for suffix in (".ts", ".tsx", ".mts", ".cts", ".js", ".jsx", ".mjs", ".cjs")
            if normalized != "."
        )
        candidates.extend(
            posixpath.normpath(normalized.rstrip("/") + suffix)
            for suffix in (
                "/index.ts",
                "/index.tsx",
                "/index.mts",
                "/index.cts",
                "/index.js",
                "/index.jsx",
                "/index.mjs",
                "/index.cjs",
            )
        )
        return list(dict.fromkeys(candidates))

    def _resolve_js_import_paths(self, source_path: str, target: str) -> list[str]:
        """Resolve exact in-workspace JS/TS relative-import evidence."""
        candidates = self._js_import_path_candidates(source_path, target)
        existing = self.reads.file_rows(candidates)
        return [candidate for candidate in candidates if candidate in existing]

    def _resolve_go_import_paths(self, target: str) -> list[str]:
        """Resolve Go module/package evidence without broad repository guessing."""
        self.source.ensure_current("go.mod")
        member, raw = self.source.member("go.mod", include_bytes=True)
        if member.get("state") != "known-present" or raw is None:
            return []
        module_name = declared_go_module(raw)
        if not module_name or not (
            target == module_name or target.startswith(module_name + "/")
        ):
            return []
        rel_dir = target[len(module_name) :].lstrip("/")
        prefix = rel_dir.rstrip("/")
        package_paths = self.store.paths_under(prefix) if prefix else self.store.paths()
        candidates = [
            path
            for path in package_paths
            if path.endswith(".go")
            and not path.endswith("_test.go")
            and (
                (not prefix and "/" not in path)
                or (
                    prefix
                    and path.startswith(prefix + "/")
                    and "/" not in path[len(prefix) + 1 :]
                )
            )
        ]
        return sorted(candidates)

    def _resolve_import_paths(
        self, source_path: str, target: str, *, pythonpath: tuple[str, ...] = ()
    ) -> list[str]:
        """Resolve import evidence by language while preserving exact resolver semantics."""
        source_row = self.reads.file_row(source_path)
        language = None if source_row is None else str(source_row["language"])
        # ECMAScript specifiers are authored string values; whitespace can name
        # a different module or make a request non-relative.
        target = target if language in {"javascript", "typescript"} else target.strip()
        if not target:
            return []
        if language == "python":
            return self._resolve_python_import_paths(
                source_path, target, pythonpath=pythonpath
            )
        if language in {"javascript", "typescript"}:
            return self._resolve_js_import_paths(source_path, target)
        if language == "go":
            return self._resolve_go_import_paths(target)
        return []
