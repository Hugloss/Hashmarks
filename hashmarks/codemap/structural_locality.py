from __future__ import annotations

import ast
import json
from collections.abc import Mapping, Sequence
from typing import TYPE_CHECKING, cast

from hashmarks._version import __version__
from hashmarks.operation_contract import (
    operation_response,
    operation_schema,
    validate_operation_response,
)
from hashmarks.paths import normalize_relative_path
from hashmarks.producer_identity import native_producer_implementation_identity
from hashmarks.records import EvidenceVisibility

from .absence import absence_query
from .decision_session import ReadScopeOwner, decision_scoped, diagnostic_stage
from .noncode_verification import nominate_noncode_verifiers
from .ownership.filesystem_lifecycle import locality_lifecycle
from .python_call_bindings import (
    PythonMethodCall,
    python_direct_method,
    python_function_import,
    python_initializer_effect,
    python_local_call_bindings,
    python_nested_call_site,
)
from .python_exports import (
    PythonExportBinding,
    python_class_node,
    python_export_bindings,
    python_function_scope_binds,
)
from .python_receiver import ReceiverGroup, note_module_receiver, receiver_groups
from .repository_domains import is_test_path
from .signature_preview import signature_disclosure
from .structural_dependents import structural_dependents
from .structural_locality_measurement import (
    LocalityReadReuse,
    call_candidates,
    calls_with_candidates,
)
from .structural_locality_model import (
    DEFAULT_CALL_LIMIT,
    DEFAULT_REF_LIMIT,
    LOCALITY_SCHEMA,
    VERIFICATION_MAX_DEPTH,
    LocalityCallTarget,
    LocalityCandidateSearch,
    LocalityNode,
    LocalityNodeFacts,
    LocalityVerification,
    NamedSymbolCandidateEvidence,
    body_without_docstring,
    locality_coordinate,
    locality_dimensions,
    locality_edge_record,
    locality_identity,
    locality_measurement_identity,
    locality_parser_provenance,
    locality_symbol_id,
    locality_target_parts,
    plain_call_target,
)
from .structural_search import AstGrepSearchProvider

if TYPE_CHECKING:
    from hashmarks.python_ast_cache import PythonAstSnapshot

    from .decision_session import DecisionScope
    from .evidence_graph import RepositoryRelationships
    from .import_resolution import RepositoryImports
    from .native_evidence import RepositoryNativeEvidence
    from .repository_source import RepositorySource

STRUCTURAL_LOCALITY_SCHEMA = LOCALITY_SCHEMA
_LOCALITY_SYMBOL_CANDIDATE_LIMIT = 64


def _is_call_value(node: ast.AST | None) -> bool:
    return isinstance(node.value if isinstance(node, ast.Await) else node, ast.Call)


def _freshness(stale: object) -> str:
    if type(stale) is bool:
        return "stale" if stale else "current"
    return "unknown"


def _binding_result(
    rows: Sequence[dict[str, object]],
    fallback: Sequence[dict[str, object]],
    *,
    unresolved: bool,
    direct_callable: bool = True,
) -> tuple[dict[str, object] | None, list[str], bool]:
    if len(rows) == 1 and direct_callable:
        return rows[0], [locality_symbol_id(rows[0])], False
    return None, sorted(locality_symbol_id(row) for row in rows or fallback), unresolved


class RepositoryStructure(ReadScopeOwner):
    """Own bounded structural searches and exact source/call locality evidence."""

    def __init__(
        self,
        source: RepositorySource,
        imports: RepositoryImports,
        native: RepositoryNativeEvidence,
        relationships: RepositoryRelationships,
        *,
        search_provider: AstGrepSearchProvider | None = None,
    ) -> None:
        if any(
            owner.reads is not source.reads
            for owner in (imports, native, relationships)
        ):
            raise ValueError("Structural inputs must share one repository read scope")
        self.source = source
        self.imports = imports
        self.native = native
        self.relationships = relationships
        self.files = source.files
        self.index = source.index
        self.store = source.store
        self.workspace = source.workspace
        self._navigation_overlap_snapshot: object | None = None  # Derived only.
        self._navigation_target_snapshot: object | None = None
        self.search_provider = (
            AstGrepSearchProvider(self.workspace)
            if search_provider is None
            else search_provider
        )

    @property
    def reads(self) -> DecisionScope:
        return self.source.reads

    @staticmethod
    def _validate_locality_bounds(
        max_depth: int, call_limit_per_symbol: int, ref_limit_per_symbol: int
    ) -> None:
        if max_depth < 0 or max_depth > 8:
            raise ValueError("max_depth must be between 0 and 8")
        if call_limit_per_symbol < 1 or call_limit_per_symbol > 1024:
            raise ValueError("call_limit_per_symbol must be between 1 and 1024")
        if ref_limit_per_symbol < 1 or ref_limit_per_symbol > 1024:
            raise ValueError("ref_limit_per_symbol must be between 1 and 1024")

    def _exact_locality_target(self, target: str) -> dict[str, object]:
        path, qualname = locality_target_parts(target)
        self.source.ensure_current(path)
        row = self.store.symbol_at(path, qualname)
        if row is None:
            raise KeyError(f"symbol not found: {target}")
        if (
            EvidenceVisibility(str(row["evidence_visibility"]))
            is EvidenceVisibility.DENY
        ):
            raise PermissionError(
                f"symbol exists but repository evidence is denied: {target}"
            )
        return dict(row)

    def _qualified_path_symbols(self, path: str) -> list[dict[str, object]]:
        """Observe the complete admitted file scope before binding a declaration."""
        decision = self.source.files.decide(path)
        if (
            not decision.index
            or decision.evidence_visibility is not EvidenceVisibility.SOURCE
        ):
            return []
        self.source.ensure_current(path)
        return self.reads.symbols_for_path(path)

    def _python_snapshot(self, path: str) -> PythonAstSnapshot | None:
        try:
            return self.imports._read_python_ast(path)
        except (OSError, SyntaxError, UnicodeError, ValueError):
            return None

    def _python_call_root_binding(
        self, path: str, source: str, name: str, line: int, snapshot: PythonAstSnapshot
    ) -> PythonExportBinding:
        if source and python_function_scope_binds(
            snapshot, source, name, absolute_path=str(self.workspace / path)
        ):
            if self.files.decide(path).evidence_visibility is EvidenceVisibility.SOURCE:
                binding = python_function_import(snapshot, source, name, line)
                note_module_receiver(binding.kind, local=True)
                return binding
            return PythonExportBinding("unknown")
        if python_local_call_bindings(snapshot).module_name_changed(name):
            return PythonExportBinding("ambiguous")
        return self.imports._python_export_observation(
            path, name, before_line=None if source else line
        )

    def _python_plain_call_binding(
        self,
        edge: Mapping[str, object],
        short: str,
        evidence: NamedSymbolCandidateEvidence,
        snapshot: PythonAstSnapshot,
    ) -> tuple[dict[str, object] | None, list[str], bool, str | None]:
        candidates = evidence.rows
        candidate_ids = sorted(locality_symbol_id(row) for row in candidates)
        source_path = str(edge["path"])
        source_qualname = str(edge.get("source") or "")
        line = locality_coordinate(edge.get("line") or 0)
        if not source_path.endswith(".py"):
            return None, candidate_ids, False, None
        visible = (
            self.files.decide(source_path).evidence_visibility
            is EvidenceVisibility.SOURCE
        )
        observed = self._python_call_root_binding(
            source_path, source_qualname, short, line, snapshot
        )
        if source_qualname and observed.kind == "unknown":
            site = (
                python_nested_call_site(snapshot, source_qualname, short, line)
                if visible
                else None
            )
            owned = (
                [
                    row
                    for row in self._qualified_path_symbols(source_path)
                    if (row.get("parent"), row.get("start_line")) == site
                    and row.get("name") == short
                ]
                if site is not None
                else []
            )
            return (
                *_binding_result(owned, candidates, unresolved=site is not None),
                None,
            )
        if observed.kind in {"ambiguous", "star"} or (
            observed.kind == "local" and not evidence.complete
        ):
            return None, candidate_ids, True, None
        if observed.kind == "local":
            local = (
                observed.declaration_rows(
                    short, [row for row in candidates if row.get("path") == source_path]
                )
                if visible
                else []
            )
            direct_callable = self.imports.python_direct_callable(source_path, observed)
            # Keep the authored declaration navigable without strengthening the
            # failed direct-call proof. A decorator can replace its class.
            limitation = (
                "decorated-class-identity-not-qualified"
                if len(local) == 1
                and not direct_callable
                and isinstance(observed.declaration, ast.ClassDef)
                and observed.declaration.decorator_list
                else None
            )
            return (
                *_binding_result(
                    local, candidates, unresolved=True, direct_callable=direct_callable
                ),
                limitation,
            )
        if observed.kind == "reexport" and len(observed.targets) == 1:
            witnesses = {(source_path, short)}
            symbols, unresolved = self.imports._python_from_call_evidence(
                source_path,
                observed.targets[0],
                caller=snapshot,
                supporting_bindings=witnesses,
            )
            return (
                *self._python_imported_symbol_binding(
                    symbols, unresolved, candidates, witnesses
                ),
                None,
            )
        return None, candidate_ids, False, None

    def _python_imported_symbol_binding(
        self,
        symbols: list[tuple[str, str]],
        unresolved: bool,
        candidates: list[dict[str, object]],
        witnesses: set[tuple[str, str]],
    ) -> tuple[dict[str, object] | None, list[str], bool]:
        if unresolved:
            return _binding_result([], candidates, unresolved=True)
        owned = [
            row
            for path, qualname in symbols
            for row in self._qualified_path_symbols(path)
            if row.get("qualname") == qualname
        ]
        direct_callable = True
        if len(owned) == 1 and owned[0].get("kind") in {"function", "class"}:
            row = owned[0]
            path = str(row["path"])
            observed = self.imports._python_export_observation(path, str(row["name"]))
            direct_callable = self.imports.python_direct_callable(
                path, observed, witnesses
            )
        return _binding_result(
            owned, candidates, unresolved=bool(symbols), direct_callable=direct_callable
        )

    def _python_class_node(self, path: str, qualname: str) -> ast.ClassDef | None:
        if not path.endswith(".py") or not qualname:
            return None
        snapshot = self._python_snapshot(path)
        if snapshot is None:
            return None
        exports = python_export_bindings(
            str(self.workspace / path), snapshot.identity, snapshot.tree
        )
        return python_class_node(exports, qualname, require_unwrapped=True)

    def _python_class_bases(
        self,
        path: str,
        qualname: str,
        member: str,
        *,
        selected: tuple[ast.expr, ...] | None = None,
        witnesses: set[tuple[str, str]] | None = None,
    ) -> tuple[list[tuple[str, str]], bool]:
        if selected is None:
            node = self._python_class_node(path, qualname)
            if node is None:
                return [], True
            selected = tuple(node.bases)
        enclosing, _, _ = qualname.rpartition(".")
        parent = self._python_class_node(path, enclosing) if enclosing else None
        if enclosing and parent is None:
            return [], True
        bases: list[tuple[str, str]] = []
        incomplete = False
        for base in selected:
            if not isinstance(base, (ast.Name, ast.Attribute)):
                incomplete = True
                continue
            owner = self._python_class_header_base(
                path, base, enclosing, parent, member, witnesses
            )
            if owner is None:
                incomplete = True
            else:
                bases.append(owner)
        return list(dict.fromkeys(bases)), incomplete

    def _python_class_header_base(
        self,
        path: str,
        base: ast.Name | ast.Attribute,
        enclosing: str,
        parent: ast.ClassDef | None,
        member: str,
        witnesses: set[tuple[str, str]] | None,
    ) -> tuple[str, str] | None:
        snapshot = self._python_snapshot(path)
        if snapshot is None:
            return None
        observed, local_name = self.imports.python_base_binding(
            path, base, enclosing, parent, snapshot
        )
        if (
            isinstance(observed.declaration, ast.ClassDef)
            and observed.unwrapped_declaration
        ):
            return path, local_name
        if observed.kind != "reexport" or len(observed.targets) != 1:
            return None
        symbols, unresolved = self.imports._resolve_import_symbol_evidence(
            path,
            observed.targets[0],
            caller=snapshot,
            member=member,
            supporting_bindings=witnesses,
        )
        if unresolved or len(symbols) != 1:
            return None
        owner = symbols[0]
        return owner if self._python_class_node(*owner) is not None else None

    def _python_method_owner(
        self,
        *,
        path: str,
        class_qualname: str,
        method: str,
        witnesses: set[tuple[str, str]],
        seen: frozenset[tuple[str, str]] = frozenset(),
    ) -> tuple[dict[str, object] | None, bool]:
        key = (path, class_qualname)
        if key in seen:
            return None, True
        witnesses.add(key)
        direct, unresolved = self._python_direct_method_owners(
            path, class_qualname, method
        )
        if unresolved:
            return None, True
        if direct:
            return (direct[0], False) if len(direct) == 1 else (None, True)

        bases, unresolved = self._python_class_bases(
            path, class_qualname, method, witnesses=witnesses
        )
        if unresolved:
            return None, True
        owners: dict[str, dict[str, object]] = {}
        ambiguous = False
        for base_path, base_qualname in bases:
            owner, base_ambiguous = self._python_method_owner(
                path=base_path,
                class_qualname=base_qualname,
                method=method,
                witnesses=witnesses,
                seen=seen | {key},
            )
            ambiguous = ambiguous or base_ambiguous
            if owner is not None:
                owners[locality_symbol_id(owner)] = owner
        # A caller may patch a class reached only through a later base header.
        if (
            ambiguous
            or len(owners) > 1
            or (not seen and self.imports._python_witnesses_changed(witnesses, method))
        ):
            return None, True
        owner = next(iter(owners.values())) if owners else None
        return owner, False

    def _python_direct_method_owners(
        self,
        path: str,
        class_qualname: str,
        method: str,
    ) -> tuple[list[dict[str, object]], bool]:
        snapshot = self._python_snapshot(path) if path.endswith(".py") else None
        declaration, unresolved = python_direct_method(
            snapshot, class_qualname, method, absolute_path=str(self.workspace / path)
        )
        if declaration is None:
            return [], unresolved
        owners = [
            row
            for row in self._qualified_path_symbols(path)
            if str(row.get("path") or "") == path
            and str(row.get("qualname") or "") == f"{class_qualname}.{method}"
            and locality_coordinate(row["start_line"])
            <= declaration.lineno
            <= locality_coordinate(row["end_line"])
        ]
        return owners, not owners

    def _python_initializer_may_shadow(
        self,
        path: str,
        class_name: str,
        member: str,
        seen: frozenset[tuple[str, str]] = frozenset(),
        witnesses: set[tuple[str, str]] | None = None,
    ) -> bool:
        key = (path, class_name)
        if key in seen:
            return True
        effect = python_initializer_effect(
            self._python_snapshot(path),
            class_name,
            member,
            absolute_path=str(self.workspace / path),
        )
        if effect.may_shadow or not effect.bases:
            return effect.may_shadow
        witnesses = set() if witnesses is None else witnesses
        witnesses.add(key)
        bases, incomplete = self._python_class_bases(
            path, class_name, "__init__", selected=effect.bases, witnesses=witnesses
        )
        return (
            (effect.delegated and incomplete)
            or self.imports._python_witnesses_changed(witnesses, "__init__")
            or any(
                self._python_initializer_may_shadow(
                    base_path, base_name, member, seen | {key}, witnesses
                )
                for base_path, base_name in bases
            )
        )

    def _python_self_cls_call_binding(
        self,
        *,
        source_path: str,
        source_qualname: str,
        line: int,
        target: str,
        candidates: list[dict[str, object]],
    ) -> tuple[dict[str, object] | None, list[str], bool] | None:
        call_target = PythonMethodCall.from_source(source_qualname, target)
        if (
            call_target is None
            or not source_path.endswith(".py")
            or (snapshot := self._python_snapshot(source_path)) is None
        ):
            return None
        exports = python_export_bindings(
            str(self.workspace / source_path), snapshot.identity, snapshot.tree
        )
        # Decoration can replace the class without erasing its authored method.
        owner_class = python_class_node(exports, call_target.class_qualname)
        source_node = (
            call_target.receiver_method(owner_class, exports=exports)
            if owner_class
            else None
        )
        if source_node is None:
            return None
        candidate_ids = sorted(locality_symbol_id(row) for row in candidates)
        bindings = python_local_call_bindings(snapshot)
        receiver = bindings.method_receiver(source_node, call_target.method, line)
        if receiver != call_target.receiver:
            return (None, candidate_ids, True) if receiver is None else None
        if exports.function_body_binds(source_node, call_target.receiver, snapshot):
            return None, candidate_ids, True

        owner, unresolved = self._python_method_owner(
            path=source_path,
            class_qualname=call_target.class_qualname,
            method=call_target.method,
            witnesses=set(),
        )
        if (
            owner is not None
            and receiver == "self"
            and self._python_initializer_may_shadow(
                source_path, call_target.class_qualname, call_target.method
            )
        ):
            owner, unresolved = None, True
        if owner is None:
            return None, candidate_ids, unresolved
        return owner, [locality_symbol_id(owner)], False

    def _python_qualified_call_binding(
        self,
        *,
        source_path: str,
        source_qualname: str,
        line: int,
        target: str,
        candidates: list[dict[str, object]],
    ) -> tuple[dict[str, object] | None, list[str], bool, bool]:
        self_cls_binding = self._python_self_cls_call_binding(
            source_path=source_path,
            source_qualname=source_qualname,
            line=line,
            target=target,
            candidates=candidates,
        )
        if self_cls_binding is not None:
            resolved, ids, unresolved = self_cls_binding
            return resolved, ids, unresolved, True
        return self._python_repository_qualified_call_binding(
            source_path=source_path,
            source_qualname=source_qualname,
            line=line,
            target=target,
            candidates=candidates,
        )

    def _python_class_member_call_binding(
        self,
        source_path: str,
        target: str,
        candidates: list[dict[str, object]],
    ) -> tuple[dict[str, object] | None, list[str], bool, bool]:
        class_name, method = target.rsplit(".", 1)
        qualified, _unresolved = self._python_direct_method_owners(
            source_path, class_name, method
        )
        resolved, ids, unresolved = _binding_result(
            qualified, candidates, unresolved=True
        )
        return resolved, ids, unresolved, True

    def _python_reexport_qualified_call_binding(
        self,
        source_path: str,
        target: str,
        import_target: str,
        candidates: list[dict[str, object]],
        snapshot: PythonAstSnapshot,
    ) -> tuple[dict[str, object] | None, list[str], bool, bool]:
        candidate_ids = sorted(locality_symbol_id(row) for row in candidates)
        member = target.split(".", 1)[1]
        symbols, unresolved = self.imports._resolve_import_symbol_evidence(
            source_path, import_target, caller=snapshot, member=member
        )
        if unresolved or len(symbols) != 1:
            data_binding = self._python_imported_data_binding(
                source_path, import_target
            )
            return None, candidate_ids, not data_binding, data_binding
        path, class_name = symbols[0]
        return self._python_class_member_call_binding(
            path, f"{class_name}.{member}", candidates
        )

    def _python_imported_data_binding(self, path: str, target: str) -> bool:
        """Keep admitted imported data in the existing external/unindexed category."""
        owners, unresolved = self.imports._resolve_import_owner_evidence(path, target)
        if unresolved:
            return False
        name = target.rsplit(".", 1)[-1]
        return any(
            self.imports._python_export_binding(owner, name)[0] == "local"
            and not self.imports._python_export_is_declaration(owner, name)
            for owner in owners
        )

    def _python_repository_qualified_call_binding(
        self,
        *,
        source_path: str,
        source_qualname: str,
        line: int,
        target: str,
        candidates: list[dict[str, object]],
    ) -> tuple[dict[str, object] | None, list[str], bool, bool]:
        candidate_ids = sorted(locality_symbol_id(row) for row in candidates)
        root = target.split(".", 1)[0]
        if (
            not root.isidentifier()
            or not source_path.endswith(".py")
            or (snapshot := self._python_snapshot(source_path)) is None
        ):
            return None, candidate_ids, False, True
        observed = self._python_call_root_binding(
            source_path, source_qualname, root, line, snapshot
        )
        kind, targets = observed.kind, observed.targets
        note_module_receiver(kind)
        if kind == "module":
            witnesses = {(source_path, root)}
            symbols, unresolved = self.imports._python_module_call_evidence(
                source_path, observed, target, snapshot, supporting_bindings=witnesses
            )
            return (
                *self._python_imported_symbol_binding(
                    symbols, unresolved, candidates, witnesses
                ),
                True,
            )
        if kind == "local" and observed.declaration is not None:
            return self._python_class_member_call_binding(
                source_path, target, candidates
            )
        if kind == "reexport" and len(targets) == 1:
            return self._python_reexport_qualified_call_binding(
                source_path, target, targets[0], candidates, snapshot
            )
        return None, candidate_ids, kind in {"local", "ambiguous", "star"}, True

    @diagnostic_stage("target.call_resolution")
    def _resolve_call_target(
        self, edge: Mapping[str, object], *, group: ReceiverGroup | None = None
    ) -> LocalityCallTarget:
        target = str(edge.get("target") or "").strip()
        short = target.rsplit(".", 1)[-1]
        if not short:
            return None, [], False, LocalityCandidateSearch()
        source_path = str(edge.get("path") or "")
        evidence = call_candidates(
            self,
            source_path,
            target,
            short,
            _LOCALITY_SYMBOL_CANDIDATE_LIMIT,
            incoming=group is not None,
        )
        source_qualname = str(edge.get("source") or "")
        source_row = self.reads.file_row(source_path)
        line = locality_coordinate(edge.get("line") or 0)
        snapshot, scope = (
            self.imports._python_call_scope(
                source_path, source_qualname, target, line, group=group
            )
            if source_row and source_row["language"] == "python"
            else (None, "uncertain")
        )
        if scope == "outer" and target != short:
            resolved, ids, unresolved, receiver_qualified = (
                self._python_qualified_call_binding(
                    source_path=source_path,
                    source_qualname=source_qualname,
                    line=line,
                    target=target,
                    candidates=evidence.rows,
                )
            )
            search = LocalityCandidateSearch(
                truncated=resolved is None and not evidence.complete,
                receiver_unresolved=not receiver_qualified,
            )
            return resolved, ids, unresolved or search.truncated, search
        if snapshot is not None and scope == "outer":
            return plain_call_target(
                self._python_plain_call_binding(edge, short, evidence, snapshot),
                complete=evidence.complete,
            )
        # An unrelated class's same-named member cannot own a local receiver.
        ids = sorted(locality_symbol_id(row) for row in evidence.rows)
        dynamic = scope == "local" and target != short
        search = LocalityCandidateSearch(truncated=not evidence.complete)
        unresolved = search.truncated or (bool(ids) and not dynamic)
        return None, ids, unresolved, search

    @diagnostic_stage("target.callers")
    def _locality_callers(
        self, row: Mapping[str, object], *, ref_limit: int
    ) -> tuple[list[dict[str, object]], list[str], list[dict[str, object]]]:
        target_id = locality_symbol_id(row)
        refs, reasons = self.imports._python_call_reference_candidates(row, ref_limit)
        self.store.begin_caller_group()
        paths = receiver_groups(refs)
        self.reads.file_rows(paths)
        callers: dict[tuple[str, str], dict[str, object]] = {}
        unresolved: list[dict[str, object]] = []
        for ref in refs:
            resolved, candidates, uncertain, search = self._resolve_call_target(
                ref, group=paths[str(ref["path"])]
            )
            if resolved is None or locality_symbol_id(resolved) != target_id:
                candidate_ids = list(candidates)
                if not search.complete and target_id not in candidate_ids:
                    candidate_ids.append(target_id)
                    candidate_ids.sort()
                if uncertain and (target_id in candidate_ids or not search.complete):
                    unresolved.append(
                        {
                            "path": str(ref.get("path") or ""),
                            "source": ref.get("source"),
                            "line": ref.get("line"),
                            "target": ref.get("target"),
                            "candidate_symbol_ids": candidate_ids,
                            "candidate_search": search.contract(),
                            **(
                                {"binding_limitation": search.binding_limitation}
                                if search.binding_limitation
                                else {}
                            ),
                        }
                    )
                continue
            key = (str(ref.get("path") or ""), str(ref.get("source") or "<module>"))
            callers[key] = {
                "path": key[0],
                "source": None if key[1] == "<module>" else key[1],
                "line": ref.get("line"),
                "confidence": ref.get("confidence"),
            }
        return (
            [callers[key] for key in sorted(callers)],
            reasons,
            sorted(
                unresolved,
                key=lambda item: (
                    str(item["path"]),
                    locality_coordinate(item["line"] or 0),
                    str(item["source"] or ""),
                ),
            ),
        )

    @staticmethod
    def _python_forwarding_facts(
        tree: ast.Module,
    ) -> dict[tuple[int, str], bool | None]:
        """Classify each function once. Duplicate source locators stay ambiguous."""
        facts: dict[tuple[int, str], bool | None] = {}
        for node in ast.walk(tree):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            key = (node.lineno, node.name)
            if key in facts:
                facts[key] = None
                continue
            body = body_without_docstring(node)
            facts[key] = (
                len(body) == 1
                and isinstance(body[0], (ast.Return, ast.Expr))
                and _is_call_value(body[0].value)
            )
        return facts

    def _locality_node(
        self,
        row: Mapping[str, object],
        *,
        navigation_depth: int,
        ref_limit: int,
        reuse: LocalityReadReuse,
    ) -> LocalityNode:
        path = str(row["path"])
        key = (path, str(row["qualname"]), navigation_depth, ref_limit)
        if key in reuse.nodes:
            return reuse.nodes[key]
        start, end = reuse.declaration_span(self, row)
        file_row = self.reads.file_row(path)
        digest = "" if file_row is None else str(file_row["file_digest"])
        forwarding: bool | None = None
        forwarding_provider = "unsupported-language"
        language = "" if file_row is None else str(file_row["language"])
        if language == "python":
            forwarding, forwarding_provider = reuse.forwarding_only(
                path,
                start_line=start,
                name=str(row["name"]),
            )
        callers, reasons, unresolved_callers = reuse.callers(
            self, row, navigation_depth, ref_limit
        )
        source_semantic = {
            "path": path,
            "qualname": str(row["qualname"]),
            "file_digest": digest,
            "lines": [start, end],
        }
        semantic: LocalityNodeFacts = {
            "path": path,
            "qualname": str(row["qualname"]),
            "name": str(row["name"]),
            "kind": str(row["kind"]),
            **signature_disclosure(path, str(row["signature"])),
            "lines": [start, end],
            "navigation_depth": navigation_depth,
            "file_digest": digest,
            "forwarding_only": forwarding,
            "forwarding_provider": forwarding_provider,
            "exact_callers": callers,
            "exact_caller_count": len(callers),
            "caller_reference_bound_complete": not reasons,
            "unresolved_caller_candidates": unresolved_callers,
        }
        if reasons:
            semantic["caller_reference_incomplete_reasons"] = reasons
        node: LocalityNode = {
            "symbol_id": locality_symbol_id(row),
            **semantic,
            "symbol_source_identity": locality_identity(source_semantic),
            "symbol_evidence_identity": locality_identity(semantic),
        }
        reuse.nodes[key] = node
        return node

    def _locality_graph(
        self,
        target_row: Mapping[str, object],
        *,
        max_depth: int,
        call_limit_per_symbol: int,
        ref_limit_per_symbol: int,
        reuse: LocalityReadReuse,
    ) -> tuple[
        list[LocalityNode],
        list[dict[str, object]],
        list[dict[str, object]],
        list[dict[str, object]],
    ]:
        queue: list[tuple[dict[str, object], int]] = [(dict(target_row), 0)]
        nodes: dict[str, LocalityNode] = {}
        edges: list[dict[str, object]] = []
        unresolved_calls: list[dict[str, object]] = []
        external_calls: list[dict[str, object]] = []
        while queue:
            row, depth = queue.pop(0)
            symbol_id = locality_symbol_id(row)
            if symbol_id in nodes:
                continue
            nodes[symbol_id] = self._locality_node(
                row, navigation_depth=depth, ref_limit=ref_limit_per_symbol, reuse=reuse
            )
            if depth >= max_depth:
                continue
            outgoing = [
                dict(edge)
                for edge in self.store.edges_from(
                    str(row["path"]), str(row["qualname"])
                )
                if edge.get("kind") == "call" and edge.get("source") == row["qualname"]
            ]
            for edge in calls_with_candidates(
                self,
                outgoing[:call_limit_per_symbol],
                _LOCALITY_SYMBOL_CANDIDATE_LIMIT + 1,
            ):
                resolved, candidates, uncertain, search = self._resolve_call_target(
                    edge
                )
                record = locality_edge_record(
                    symbol_id, edge, resolved, candidates, search=search
                )
                edges.append(record)
                if resolved is not None:
                    queue.append((resolved, depth + 1))
                elif uncertain:
                    unresolved_calls.append(record)
                else:
                    external_calls.append(record)
            if len(outgoing) > call_limit_per_symbol:
                unresolved_calls.append(
                    {
                        "source_symbol_id": symbol_id,
                        "reason": "call-limit-reached",
                        "limit": call_limit_per_symbol,
                        "truncated": len(outgoing) - call_limit_per_symbol,
                    }
                )
        ordered_nodes = sorted(nodes.values(), key=_locality_node_sort_key)
        return ordered_nodes, edges, unresolved_calls, external_calls

    def absence(self, prefix: str, *, kind: str, value: str) -> dict[str, object]:
        """Check an exact indexed Python symbol name or import edge target."""
        return absence_query(self, prefix, kind=kind, value=value)

    def noncode_verifiers(self, path: str) -> list[dict[str, object]]:
        """Nominate co-located test files for a changed non-code path."""
        return nominate_noncode_verifiers(self, path)

    def navigation_profile(  # noqa: PLR0913 - explicit scan and preview bounds
        self,
        targets: Sequence[str] | None = None,
        *,
        path: str | None = None,
        limit: int | None = None,
        overlap: bool = False,
        overlap_cursor: str | None = None,
        overlap_file_limit: int | None = None,
        overlap_preview: str | None = None,
        result_mode: str = "default",
    ) -> dict[str, object]:
        """Measure selected symbols and their direct calls in one fresh read."""
        from .navigation_profile import navigation_profile

        result = navigation_profile(
            self,
            targets,
            path=path,
            limit=limit,
            overlap=overlap,
            overlap_cursor=overlap_cursor,
            overlap_file_limit=overlap_file_limit,
            overlap_preview=overlap_preview,
            result_mode=result_mode,
        )
        return validate_operation_response(
            "navigation_profile", result, mode=result_mode
        )

    def locality(  # noqa: PLR0913 - retain traversal bounds alongside explicit observation inputs
        self,
        target: str,
        *,
        max_depth: int = 2,
        call_limit_per_symbol: int = DEFAULT_CALL_LIMIT,
        ref_limit_per_symbol: int = DEFAULT_REF_LIMIT,
        refresh: bool = True,
        result_mode: str = "default",
        supplied_observations: Sequence[Mapping[str, object]] | None = None,
    ) -> dict[str, object]:
        """Return one generation-scoped structural-locality observation."""
        from .lsp_relationship_adapter import normalize_lsp_captures
        from .semantic_relationship_observation import (
            exact_relationship_target,
            semantic_relationship_observation,
        )

        captures = normalize_lsp_captures(supplied_observations)
        if result_mode not in ("default", "relationships", "dependents"):
            raise ValueError("unsupported structural locality result_mode")
        if result_mode == "dependents" and captures:
            raise ValueError("dependents does not accept supplied observations")
        self._validate_locality_bounds(
            max_depth, call_limit_per_symbol, ref_limit_per_symbol
        )
        if refresh:
            self.index.sync()
        with self.reads.session() as scope, self.imports._observe_call_inputs():
            scope._source_member_reads.discard_members()
            if result_mode == "dependents":
                result = structural_dependents(
                    self, target, ref_limit=ref_limit_per_symbol
                )
            elif result_mode == "relationships":
                result = semantic_relationship_observation(
                    self, exact_relationship_target(self, target), captures
                )
            else:
                result = self._structural_locality_impl(
                    target,
                    max_depth=max_depth,
                    call_limit_per_symbol=call_limit_per_symbol,
                    ref_limit_per_symbol=ref_limit_per_symbol,
                    refresh=refresh,
                )
                if captures:
                    result["supplied_relationship_observation"] = (
                        semantic_relationship_observation(
                            self, self._exact_locality_target(target), captures
                        )
                    )
                    result["evidence_identity"] = locality_identity(
                        {
                            key: value
                            for key, value in result.items()
                            if key != "evidence_identity"
                        }
                    )
            return validate_operation_response(
                "structural_locality", result, mode=result_mode
            )

    @staticmethod
    def _scip_relationship_payload(
        row: Mapping[str, object],
    ) -> tuple[list[Mapping[str, object]], str | None]:
        value = json.loads(str(row["relationships_json"]))
        if isinstance(value, list):
            # Old disposable CodeMap state has no import-time source revision.
            return [item for item in value if isinstance(item, Mapping)], None
        if not isinstance(value, Mapping):
            return [], None
        raw = value.get("relationships", [])
        relationships = (
            [item for item in raw if isinstance(item, Mapping)]
            if isinstance(raw, list)
            else []
        )
        revision = value.get("source_revision_observation")
        return relationships, revision if isinstance(revision, str) else None

    def _scip_target_resolution(
        self, producer: str, target_symbol: str, source_path: str
    ) -> dict[str, object]:
        fresh, _reason = self.native._evidence_fresh("scip", producer)
        candidates = self.store.native_definitions_for_symbol(
            target_symbol,
            producer=producer,
            limit=65,
            document_path=source_path if target_symbol.startswith("local ") else None,
        )
        truncated = len(candidates) >= 65
        current = candidates[:64] if fresh else []
        projected: list[dict[str, object]] = []
        mapped: set[str] = set()
        for candidate in current:
            path = str(candidate["path"])
            symbols = [
                row
                for row in self.reads.symbols_for_path(path)
                if str(row["name"]) == str(candidate["display_name"])
                and locality_coordinate(row["start_line"]) == int(candidate["line"])
            ]
            symbol_ids = sorted(locality_symbol_id(row) for row in symbols)
            mapped.update(symbol_ids)
            _relationships, revision = self._scip_relationship_payload(candidate)
            projected.append(
                {
                    "producer": producer,
                    "scip_symbol": target_symbol,
                    "path": path,
                    "line": int(candidate["line"]),
                    "code_map_symbol_ids": symbol_ids,
                    "source_revision_observation": revision,
                }
            )
        if truncated:
            state = "incomplete-candidate-search"
        elif len(projected) == 1 and len(mapped) == 1:
            state = "unique-candidate"
        elif len(projected) > 1 or len(mapped) > 1:
            state = "ambiguous-candidates"
        else:
            state = "unresolved"
        return {
            "state": state,
            "candidates": projected,
            "candidate_search": {
                "scope": "retained-fresh-definitions-from-same-scip-producer",
                "complete_within_scope": not truncated,
                "truncated": truncated,
                "negative_evidence_admissible": False,
            },
            "negative_evidence_admissible": False,
        }

    def _scip_provider_freshness(
        self, raw_rows: Sequence[Mapping[str, object]]
    ) -> tuple[dict[str, tuple[bool, str | None]], bool]:
        freshness = {
            producer: self.native._evidence_fresh("scip", producer)
            for producer in {str(row["producer"]) for row in raw_rows}
        }
        statuses = [row for row in self.native.status() if row.get("kind") == "scip"]
        for row in statuses[:64]:
            producer = str(row["producer"])
            freshness.setdefault(
                producer,
                (
                    bool(row["fresh"]),
                    None if row["reason"] is None else str(row["reason"]),
                ),
            )
        return freshness, len(statuses) > 64

    def _scip_decoded_relationships(
        self, rows: Sequence[Mapping[str, object]]
    ) -> tuple[
        dict[int, tuple[list[Mapping[str, object]], str | None]],
        dict[str, set[str]],
        list[str],
        bool,
    ]:
        decoded = {id(row): self._scip_relationship_payload(row) for row in rows}
        observed: dict[str, set[str]] = {}
        revisions: set[str] = set()
        truncated = False
        for row in rows:
            producer = str(row["producer"])
            relationships, revision = decoded[id(row)]
            observed.setdefault(producer, set()).update(
                str(item["kind"])
                for item in relationships
                if isinstance(item.get("kind"), str)
            )
            if revision is not None:
                revisions.add(revision)
            truncated = truncated or bool(row["relationships_truncated"])
        return decoded, observed, sorted(revisions), truncated

    def _scip_target_resolutions(
        self,
        rows: Sequence[Mapping[str, object]],
        decoded: Mapping[int, tuple[list[Mapping[str, object]], str | None]],
    ) -> tuple[dict[tuple[str, str], dict[str, object]], bool]:
        by_producer: dict[str, set[str]] = {}
        for row in rows:
            producer = str(row["producer"])
            by_producer.setdefault(producer, set()).update(
                str(item["target_symbol"])
                for item in decoded[id(row)][0]
                if isinstance(item.get("target_symbol"), str)
            )
        projected: dict[tuple[str, str], dict[str, object]] = {}
        truncated = False
        for producer, targets in by_producer.items():
            ordered = sorted(targets)
            for target in ordered[:128]:
                source_path = next(
                    str(row["path"]) for row in rows if str(row["producer"]) == producer
                )
                projected[(producer, target)] = self._scip_target_resolution(
                    producer, target, source_path
                )
            for target in ordered[128:]:
                truncated = True
                projected[(producer, target)] = {
                    "state": "not-searched-budget",
                    "candidates": [],
                    "candidate_search": {
                        "scope": "retained-fresh-definitions-from-same-scip-producer",
                        "complete_within_scope": False,
                        "truncated": True,
                        "negative_evidence_admissible": False,
                    },
                    "negative_evidence_admissible": False,
                }
        return projected, truncated

    @staticmethod
    def _scip_projected_relation_rows(
        rows: Sequence[Mapping[str, object]],
        decoded: Mapping[int, tuple[list[Mapping[str, object]], str | None]],
        target_node: Mapping[str, object],
    ) -> list[dict[str, object]]:
        relations: list[dict[str, object]] = []
        for row in rows:
            producer = str(row["producer"])
            source_revision = decoded[id(row)][1]
            for item in decoded[id(row)][0]:
                target = item.get("target_symbol")
                if not isinstance(target, str):
                    continue
                relations.append(
                    {
                        "producer": producer,
                        "path": row["path"],
                        "line": row["line"],
                        "source_symbol": row["symbol"],
                        "kind": item.get("kind"),
                        "target_symbol": target,
                        "source_identity": target_node["symbol_source_identity"],
                        "source_revision": {
                            "observed_at_import": source_revision,
                            "observed_current": target_node.get("file_digest"),
                            "same_as_current_observation": (
                                source_revision == target_node.get("file_digest")
                                if source_revision is not None
                                else None
                            ),
                            "producer_claimed_revision": None,
                            "producer_claim_state": "not-captured-by-scip-adapter",
                            "binding_state": "unknown",
                        },
                        "target_resolution_ref": {
                            "producer": producer,
                            "target_symbol": target,
                        },
                    }
                )
        return sorted(
            relations,
            key=lambda item: (
                str(item["producer"]),
                str(item["source_symbol"]),
                str(item["kind"]),
                str(item["target_symbol"]),
            ),
        )

    def _scip_compact_discovery(
        self, row: Mapping[str, object]
    ) -> dict[str, object] | None:
        """Summarize observed SCIP flags without relationship graph traversal.

        Used only to describe available evidence for an already-selected exact
        repository symbol. It neither resolves owners nor proves absent edges.
        """
        definitions, definition_truncated = (
            self.native._fresh_native_definitions_for_path(
                str(row["path"]),
                name=str(row["name"]),
                line=locality_coordinate(row["start_line"]),
            )
        )
        if not definitions:
            return None
        decoded, kinds, revisions, relation_truncated = (
            self._scip_decoded_relationships(definitions[:128])
        )
        count = sum(len(decoded[id(item)][0]) for item in definitions[:128])
        file_row = self.reads.file_row(str(row["path"]))
        current_revision = (
            str(file_row["file_digest"])
            if file_row is not None and file_row.get("file_digest")
            else None
        )
        if not revisions or current_revision is None:
            revision_observation = "unknown"
        elif all(revision == current_revision for revision in revisions):
            revision_observation = "same-as-import-observation"
        else:
            revision_observation = "differs-from-import-observation"
        return {
            "authority": "scip-producer-claim-only",
            "subject": f"{row['path']}::{row['qualname']}",
            "observation_state": (
                "direct-claims-observed"
                if count
                else "definition-observed-no-direct-claims"
            ),
            "observed_relationship_count": count,
            "observed_kinds": sorted(set().union(*kinds.values())),
            "producer_bindings": sorted(kinds),
            "truncated": definition_truncated or relation_truncated,
            "completeness": "unknown",
            "source_equivalence": "unknown",
            "repository_revision_observation": revision_observation,
            "negative_evidence_admissible": False,
            "detail_surface": "structural_locality",
            "detail_arguments": {
                "target": f"{row['path']}::{row['qualname']}",
                "result_mode": "relationships",
            },
        }

    def _scip_direct_relationships(
        self,
        target_row: Mapping[str, object],
        target_node: Mapping[str, object],
    ) -> dict[str, object]:
        """Project bounded SCIP claims with revision and coverage provenance."""
        raw_rows = self.store.native_definitions_for_path(
            str(target_row["path"]),
            name=str(target_row["name"]),
            line=locality_coordinate(target_row["start_line"]),
            limit=129,
        )
        source_truncated = len(raw_rows) >= 129
        freshness, provider_status_truncated = self._scip_provider_freshness(raw_rows)
        fresh_rows = [row for row in raw_rows if freshness[str(row["producer"])][0]][
            :128
        ]
        decoded, observed_kinds, revisions, relationship_truncated = (
            self._scip_decoded_relationships(fresh_rows)
        )
        target_resolutions, target_resolution_truncated = self._scip_target_resolutions(
            fresh_rows, decoded
        )
        truncated = source_truncated or relationship_truncated
        relations = self._scip_projected_relation_rows(fresh_rows, decoded, target_node)
        target_resolution_records = [
            {
                "producer": producer,
                "target_symbol": target_symbol,
                **resolution,
            }
            for (producer, target_symbol), resolution in sorted(
                target_resolutions.items()
            )
        ]
        providers = sorted(freshness)
        return {
            "native_semantic_relationships": {
                "authority": "scip-producer-claim-only",
                "scope": "target-definition-start-line-only",
                "producer_bindings": sorted(
                    {str(row["producer"]) for row in fresh_rows}
                ),
                "provider_capabilities": [
                    {
                        "producer": producer,
                        "declared_relationship_capability": None,
                        "declared_capability_state": "not-captured-by-scip-adapter",
                        "adapter_recognized_relationship_kinds": [
                            "definition",
                            "implementation",
                            "reference",
                            "type_definition",
                        ],
                        "observed_relationship_kinds_for_scope": sorted(
                            observed_kinds.get(producer, set())
                        ),
                        "unobserved_kinds_meaning": "unknown-not-unsupported",
                        "freshness": "current" if freshness[producer][0] else "stale",
                        "freshness_reason": freshness[producer][1],
                    }
                    for producer in providers
                ],
                "provider_status_truncated": provider_status_truncated,
                "target_resolution_truncated": target_resolution_truncated,
                "target_resolutions": target_resolution_records,
                "source_revision": {
                    "observed_at_import": revisions,
                    "observed_current": target_node.get("file_digest"),
                    "same_as_current_observation": (
                        all(
                            revision == target_node.get("file_digest")
                            for revision in revisions
                        )
                        if revisions
                        else None
                    ),
                    "producer_claimed_revision": None,
                    "producer_claim_state": "not-captured-by-scip-adapter",
                    "binding_state": "unknown",
                },
                "observation_coverage": {
                    "state": "current-bounded-observation"
                    if fresh_rows
                    else "stale-provider-observation"
                    if any(not value[0] for value in freshness.values())
                    else "provider-observed-target-definition-not-found"
                    if freshness
                    else "no-provider-observation",
                    "definition_scope": ("exact-admitted-path-display-name-start-line"),
                    "definitions_observed": len(fresh_rows),
                    "definition_limit": 128,
                    "relationship_limit_per_definition": 64,
                    "truncated": (
                        truncated
                        or target_resolution_truncated
                        or provider_status_truncated
                    ),
                    "producer_response_completeness": "unknown",
                    "negative_evidence_admissible": False,
                },
                "truncated": truncated,
                "negative_evidence_admissible": False,
                "relationships": relations,
            }
        }

    def _structural_locality_impl(
        self,
        target: str,
        *,
        max_depth: int = 2,
        call_limit_per_symbol: int = DEFAULT_CALL_LIMIT,
        ref_limit_per_symbol: int = DEFAULT_REF_LIMIT,
        refresh: bool = True,
    ) -> dict[str, object]:
        """Return bounded structural facts reachable from one exact symbol.

        The projection deliberately does not label a refactor good/bad, propose an
        edit, or infer semantic responsibility. Ambiguous static call targets stay
        unresolved instead of being counted as reuse or ownership.
        """
        self.reads.ready()
        target_row = self._exact_locality_target(target)

        (
            ordered_nodes,
            edges,
            unresolved_calls,
            external_or_unindexed_calls,
        ) = self._locality_graph(
            target_row,
            reuse=LocalityReadReuse(),
            max_depth=max_depth,
            call_limit_per_symbol=call_limit_per_symbol,
            ref_limit_per_symbol=ref_limit_per_symbol,
        )
        target_node = next(
            row
            for row in ordered_nodes
            if row["symbol_id"] == locality_symbol_id(target_row)
        )
        verification = self._locality_verification(target_node)
        verification_paths = verification.paths()
        dimensions = locality_dimensions(
            ordered_nodes,
            target_node,
            unresolved_calls=unresolved_calls,
            external_count=len(external_or_unindexed_calls),
            verifier_count=len(verification_paths),
        )
        repository_identity = "sha256:" + self.index._workspace_fingerprint_from_store()
        configuration = {
            "max_depth": max_depth,
            "call_limit_per_symbol": call_limit_per_symbol,
            "ref_limit_per_symbol": ref_limit_per_symbol,
            "verification_max_depth": VERIFICATION_MAX_DEPTH,
            "target_resolution": "exact-path-qualname",
            "call_resolution": "unambiguous-indexed-symbol-only",
            "refresh": refresh,
        }
        parser_provenance = locality_parser_provenance(self.index.range_provider)
        freshness_fields = self.reads.freshness_fields()
        freshness_state = (
            "current" if refresh else _freshness(freshness_fields.get("stale"))
        )
        semantic = {
            "schema": STRUCTURAL_LOCALITY_SCHEMA,
            "provider": "hashmarks",
            "provider_version": __version__,
            "provider_implementation_identity": native_producer_implementation_identity(),
            "parser_provenance": parser_provenance,
            "repository_identity": repository_identity,
            "source_identity": target_node["symbol_source_identity"],
            "measurement_configuration_identity": locality_measurement_identity(
                configuration, parser_provenance
            ),
            "target": target,
            "target_symbol_id": locality_symbol_id(target_row),
            "freshness": {
                **freshness_fields,
                "state": freshness_state,
                "basis": "explicit-sync" if refresh else "observer-status",
            },
            "bounds": configuration,
            "nodes": ordered_nodes,
            "edges": sorted(
                edges,
                key=lambda item: (
                    str(item["source_symbol_id"]),
                    locality_coordinate(item["line"] or 0),
                    str(item["target_text"]),
                ),
            ),
            "unresolved_calls": sorted(
                unresolved_calls,
                key=lambda item: (
                    str(item.get("source_symbol_id") or ""),
                    locality_coordinate(item.get("line") or 0),
                    str(item.get("target_text") or item.get("reason") or ""),
                ),
            ),
            "external_or_unindexed_calls": sorted(
                external_or_unindexed_calls,
                key=lambda item: (
                    str(item.get("source_symbol_id") or ""),
                    locality_coordinate(item.get("line") or 0),
                    str(item.get("target_text") or ""),
                ),
            ),
            "verification_paths": verification_paths,
            "verification_path_reasons": verification.reasons(verification_paths),
            "dimensions": dimensions,
            "claims": {
                "refactor_recommendation": False,
                "semantic_responsibility_inferred": False,
                "ambiguous_calls_promoted_to_exact": False,
                "execution_authority": False,
            },
        }
        # Unavailable or stale provider coverage proves no negative relationship.
        semantic.update(self._scip_direct_relationships(target_row, target_node))
        semantic["resource_lifecycle"] = locality_lifecycle(
            self, ordered_nodes, max_depth, call_limit_per_symbol, ref_limit_per_symbol
        )
        return {**semantic, "evidence_identity": locality_identity(semantic)}

    @operation_response("structural")
    @decision_scoped
    def search(
        self, pattern: str, *, language: str | None = None, limit: int = 100
    ) -> dict[str, object]:
        """Syntax-aware search through an optional local ast-grep authority."""
        self.reads.ready()
        raw, warnings = self.search_provider.search(
            self.workspace, pattern, language=language, limit=max(limit * 4, limit)
        )
        matches: list[dict[str, object]] = []
        for row in raw:
            raw_path = row.get("file")
            if not raw_path:
                continue
            try:
                rel = normalize_relative_path(
                    str(raw_path).replace("\\", "/"), allow_root=False
                )
            except ValueError:
                continue
            mapped = self.reads.file_row(rel)
            if mapped is None:
                continue
            visibility = EvidenceVisibility(str(mapped["evidence_visibility"]))
            if visibility is not EvidenceVisibility.SOURCE:
                continue
            range_value = row.get("range") if isinstance(row.get("range"), dict) else {}
            start_value = (
                range_value.get("start") if isinstance(range_value, dict) else {}
            )
            end_value = range_value.get("end") if isinstance(range_value, dict) else {}
            matches.append(
                {
                    "path": rel,
                    "text": str(row.get("text") or ""),
                    "language": row.get("language"),
                    "range": [
                        int((start_value or {}).get("line", 0)) + 1,
                        int((end_value or {}).get("line", 0)) + 1,
                    ],
                    "producer": "ast-grep",
                }
            )
            if len(matches) >= limit:
                break
        return {
            "schema": operation_schema("structural"),
            **self.reads.freshness_fields(),
            "pattern": pattern,
            "available": self.search_provider.available,
            "provider": self.search_provider.status().as_dict(),
            "matches": matches,
            "warnings": list(warnings),
        }

    def _locality_verification(
        self, node: LocalityNode, reuse: LocalityReadReuse | None = None
    ) -> LocalityVerification:
        """Only file impact is shared. Exact callers belong to the selected symbol."""
        path = node["path"]
        impacts = reuse.impacts if reuse is not None else {}
        if path not in impacts:
            result = self.relationships.tests(path, max_depth=VERIFICATION_MAX_DEPTH)
            tests = cast("Sequence[str]", result["tests"])
            impacts[path] = LocalityVerification.members(tests)
        callers = (str(row["path"]) for row in node["exact_callers"])
        direct = LocalityVerification.members(filter(is_test_path, callers))
        return LocalityVerification(impacts[path], direct)


def _locality_node_sort_key(item: LocalityNode) -> tuple[int, str, int, str]:
    return (
        item["navigation_depth"],
        item["path"],
        item["lines"][0],
        item["qualname"],
    )
