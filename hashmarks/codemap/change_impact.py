from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any, cast

from hashmarks.operation_contract import operation_schema, validate_operation_response
from hashmarks.paths import normalize_relative_path
from hashmarks.records import EvidenceVisibility

from .change_line_evidence import (
    normalize_changed_line_spans,
    observe_changed_line_spans,
)
from .change_relationship_projection import (
    CHANGE_IMPACT_SURFACES,
    change_impact_roles,
    reverse_impact_order,
)
from .decision_session import ReadScope, ReadScopeOwner, diagnostic_producer
from .project_impact_codec import compact_project_impact

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping, Sequence

    from .decision_session import DecisionScope
    from .ownership_relation_types import OwnershipPathHop
    from .repository_changes import RepositoryChanges
    from .repository_source import RepositorySource
    from .task_evidence_types import TaskActionMap


def _reported_change_paths(paths: Sequence[str | Path]) -> tuple[str, ...]:
    normalized = tuple(
        dict.fromkeys(normalize_relative_path(path, allow_root=False) for path in paths)
    )
    if not normalized:
        raise ValueError(
            "changed_paths must contain at least one repository-relative path"
        )
    return normalized


@dataclass
class _ImpactOwnerReuse:
    """Disposable impact owner reuse bound to one read scope."""

    scope: ReadScope | None = None
    entries: dict[
        tuple[int, str, int, int],
        tuple[
            str, dict[str, object] | None, str, list[str], dict[tuple[str, str], str]
        ],
    ] = field(default_factory=dict)


@dataclass(frozen=True)
class ChangeImpactOptions:
    """Bounds and encoding for one caller-reported change-impact projection."""

    impact_limit_per_surface: int = 6
    max_depth: int = 4
    project_impact_limit: int | None = None
    project_impact_encoding: str = "verbose"
    changed_line_spans: list[dict[str, object]] | None = None

    def validate(self) -> None:
        if self.impact_limit_per_surface < 1:
            raise ValueError("impact_limit_per_surface must be >= 1")
        if self.max_depth < 1:
            raise ValueError("max_depth must be >= 1")
        if self.project_impact_limit is not None and self.project_impact_limit < 1:
            raise ValueError("project_impact_limit must be >= 1")
        if self.project_impact_encoding not in {"verbose", "compact"}:
            raise ValueError("project_impact_encoding must be verbose or compact")

    @property
    def effective_project_impact_limit(self) -> int:
        return (
            self.impact_limit_per_surface
            if self.project_impact_limit is None
            else self.project_impact_limit
        )


CHANGE_IMPACT_DEFAULT_OPTIONS = ChangeImpactOptions()


@dataclass(frozen=True)
class ChangeImpactRequestDefaults:
    """Default retrieval bounds plus semantic options for change-impact requests."""

    limit: int = 20
    per_role: int = 3
    options: ChangeImpactOptions = CHANGE_IMPACT_DEFAULT_OPTIONS


CHANGE_IMPACT_DEFAULT_REQUEST = ChangeImpactRequestDefaults()


@dataclass(frozen=True)
class _ImpactCandidate:
    path: str
    depth: int
    reason: str
    relation: str | None = None
    force_role: str | None = None
    verification: dict[str, object] | None = None
    changed_symbol_reference: dict[str, object] | None = None

    def attach_route(self, row: dict[str, object]) -> None:
        previous = row.get("via")
        if previous == "reverse-impact" and self.reason == "task-owner-path":
            row["reverse_depth"] = row["depth"]
        elif previous is not None and (
            self.reason != previous or self.depth >= cast(int, row["depth"])
        ):
            return
        row.update(via=self.reason, depth=self.depth)
        if self.relation:
            row["relation"] = self.relation
        else:
            row.pop("relation", None)


@dataclass
class _ImpactState:
    """Request-local bounds and accumulated repository impact evidence."""

    reads: DecisionScope
    changed: tuple[str, ...]
    per_surface_limit: int
    excluded: set[str] = field(default_factory=set)
    surfaces: dict[str, list[dict[str, object]]] = field(
        default_factory=lambda: {role: [] for role in CHANGE_IMPACT_SURFACES}
    )
    by_role_path: dict[tuple[str, str], dict[str, object]] = field(default_factory=dict)
    adjacency: dict[str, dict[str, str | None]] = field(default_factory=dict)
    impacted_projects: set[str] = field(default_factory=set)
    project_roots: set[str] = field(default_factory=set)
    project_depths: dict[str, int] = field(default_factory=dict)
    project_edges: dict[tuple[str, str, str, str], dict[str, object]] = field(
        default_factory=dict
    )

    def visible(self, path: str) -> bool:
        row = self.reads.file_row(path)
        return (
            row is not None
            and EvidenceVisibility(str(row["evidence_visibility"]))
            is not EvidenceVisibility.DENY
        )

    def _eligible(self, path: str) -> bool:
        return bool(path) and path not in self.changed and self.visible(path)

    def add(self, candidate: _ImpactCandidate) -> None:
        path = candidate.path
        if not self._eligible(path):
            return
        roles = (
            (candidate.force_role,)
            if candidate.force_role is not None
            else change_impact_roles(path)
        )
        for role in roles:
            surface = self.surfaces.get(role)
            if surface is None:
                continue
            key = (role, path)
            row = self.by_role_path.get(key)
            if row is None:
                if (
                    candidate.reason != "reverse-impact"
                    and len(surface) >= self.per_surface_limit
                ):
                    continue
                row = dict[str, object](path=path)
                self.by_role_path[key] = row
                surface.append(row)
            candidate.attach_route(row)
            if candidate.changed_symbol_reference is not None:
                row["changed_symbol_reference"] = candidate.changed_symbol_reference
            if candidate.verification:
                row["verify"] = candidate.verification
                row["selected"] = True

    def merge_project_fragment(self, fragment: dict[str, Any]) -> None:
        self.project_roots.update(
            str(value) for value in fragment.get("roots", []) if value
        )
        for row in fragment.get("affected", []):
            if not isinstance(row, dict):
                continue
            project = str(row.get("project") or "")
            depth = int(row.get("depth") or 0)
            if project and depth > 0:
                self.project_depths[project] = min(
                    depth, self.project_depths.get(project, depth)
                )
        for row in fragment.get("edges", []):
            if not isinstance(row, dict):
                continue
            key = (
                str(row.get("from") or ""),
                str(row.get("to") or ""),
                str(row.get("kind") or ""),
                str(row.get("producer") or ""),
            )
            if key[0] and key[1]:
                self.project_edges[key] = dict(row)

    def _observe_route(self, role: str, row: Mapping[str, object]) -> None:
        path = str(row.get("path") or "")
        depth = row.get("depth")
        if type(depth) is not int or depth < 1:
            return
        provenance = row.get("provenance")
        relation = str(row.get("relation") or "") or None
        if provenance == "reverse-file-graph":
            witness = row.get("changed_symbol_reference")
            self.add(
                _ImpactCandidate(
                    path,
                    depth,
                    "reverse-impact",
                    relation=relation,
                    force_role=role,
                    changed_symbol_reference=witness
                    if isinstance(witness, dict)
                    else None,
                )
            )
        elif (
            provenance == "task-graph-adjacency" and depth == 1 and self._eligible(path)
        ):
            adjacent = self.adjacency.setdefault(role, {})
            # Different roots may supply different relations for the same path.
            if path in adjacent and adjacent[path] != relation:
                relation = None
            adjacent[path] = relation

    def _bound_surface_routes(self, role: str) -> None:
        # Merge one bounded root at a time. A later, nearer observation can
        # displace an earlier row without retaining every root's candidates.
        surface = self.surfaces[role]
        surface.sort(key=reverse_impact_order)
        for omitted in surface[self.per_surface_limit :]:
            del self.by_role_path[role, str(omitted["path"])]
        del surface[self.per_surface_limit :]
        if adjacent := self.adjacency.get(role):
            self.adjacency[role] = dict(
                sorted(adjacent.items())[: self.per_surface_limit]
            )

    def merge_impact(self, impact: Mapping[str, Any]) -> None:
        self.impacted_projects.update(
            str(value) for value in impact.get("affected_projects", [])
        )
        impact_surfaces = impact.get("surfaces")
        if not isinstance(impact_surfaces, dict):
            return
        for role, rows in impact_surfaces.items():
            if role not in self.surfaces or not isinstance(rows, list):
                continue
            for row in rows:
                if isinstance(row, dict):
                    self._observe_route(role, row)
            self._bound_surface_routes(role)

    def fill_from_adjacency(self) -> None:
        """One-hop neighbors can fill unused slots, never supply reverse distances."""
        for role, adjacent in self.adjacency.items():
            for path, relation in adjacent.items():
                self.add(
                    _ImpactCandidate(
                        path,
                        1,
                        "task-graph-adjacency",
                        relation=relation,
                        force_role=role,
                    )
                )

    def project_impact(self, encoding: str) -> dict[str, object] | None:
        if not self.project_depths:
            return None
        verbose: dict[str, object] = {
            "roots": sorted(self.project_roots),
            "affected": [
                {"project": project, "depth": self.project_depths[project]}
                for project in sorted(
                    self.project_depths,
                    key=lambda value: (self.project_depths[value], value),
                )
            ],
            "edges": [self.project_edges[key] for key in sorted(self.project_edges)],
            "reported_affected": len(self.project_depths),
            "total_affected": len(self.impacted_projects),
            "complete": set(self.project_depths) >= self.impacted_projects,
        }
        return compact_project_impact(verbose) if encoding == "compact" else verbose


def _observed_changed_function(
    source: RepositorySource,
    action: TaskActionMap,
    evidence: Mapping[str, object],
    path: str,
) -> tuple[str, str, str] | None:
    """One current, uniquely indexed top-level Python function at an edited span."""
    edit = action["edit"]
    if edit is None or edit["path"] != path or not path.endswith(".py"):
        return None
    name = edit.get("name")
    if not name or edit.get("qualname") != name or not name.isidentifier():
        return None
    # The canonical scoped occurrence query includes repeated Python names.
    # Its two-row lookahead avoids materializing every declaration in a file.
    if len(source.store.visible_symbol_candidates(name, path=path, limit=2)) != 1:
        return None
    for index, observed in enumerate(
        cast("list[dict[str, Any]]", evidence["observations"])
    ):
        if (
            observed["path"] != path
            or observed["state"] != "source-index-correspondence-observed"
            or observed["evidence_visibility"] != "source"
            or observed["symbol_coverage"] != "complete-index-range-query"
            or len(observed["symbols"]) != 1
        ):
            continue
        for symbol_index, symbol in enumerate(observed["symbols"]):
            if (
                symbol["qualname"] == name
                and symbol["kind"] == "function"
                and symbol["start_line"] == edit.get("start_line")
                and symbol["end_line"] == edit.get("end_line")
            ):
                return (
                    name,
                    observed["member_revision"],
                    (
                        f"/changed_line_evidence/observations/{index}/symbols/{symbol_index}"
                    ),
                )
    return None


def _reference_member_revision(
    members: list[dict[str, object]], path: str
) -> str | None:
    for member in members:
        if (
            member.get("path") == path
            and member.get("state") == "known-present"
            and member.get("index_state") == "indexed"
            and member.get("evidence_visibility") == "source"
        ):
            revision = member.get("member_revision")
            return revision if isinstance(revision, str) and revision else None
    return None


def _changed_symbol_verifier_references(
    source: RepositorySource,
    action: TaskActionMap,
    evidence: Mapping[str, object] | None,
    changed: tuple[str, ...],
) -> dict[str, dict[str, object]]:
    """Reuse positive task reference observations, never infer missing ones."""
    if evidence is None or len(changed) != 1:
        return {}
    path = changed[0]
    target = _observed_changed_function(source, action, evidence, path)
    if target is None:
        return {}
    name, revision, source_ref = target
    result: dict[str, dict[str, object]] = {}
    for candidate in action["verification_relevance"]["candidates"]:
        if (
            candidate.get("direct_reference") is not True
            or candidate.get("reference_strength") != "reachable-symbol-use"
            or candidate.get("reference_symbols") != [name]
        ):
            continue
        members = candidate.get("supporting_source_members", [])
        test_path = candidate["path"]
        test_revision = _reference_member_revision(members, test_path)
        if test_revision and _reference_member_revision(members, path) == revision:
            result[test_path] = {
                "target": f"{path}::{name}",
                "source_ref": source_ref,
                "test_revision": test_revision,
                "reference_strength": "reachable-symbol-use",
                "coverage": "not-asserted",
            }
    return result


class ChangeImpactMixin(ReadScopeOwner):
    def _refresh_declared_project_impact(
        self,
        normalized: tuple[str, ...],
        *,
        expected_generation: int,
    ) -> tuple[dict[str, object] | None, int | None]:
        if TYPE_CHECKING:
            self = cast("RepositoryChanges", self)
        provider = next(
            (
                candidate
                for candidate in self.native.producers.projects
                if candidate.supports_shared_input_freshness_rebind
                and candidate.topology_manifest is not None
            ),
            None,
        )
        if provider is None:
            return None, None
        producer = provider.name
        declared_file = provider.topology_manifest
        fresh, freshness_reason = self.native._evidence_fresh("project", producer)
        if (
            fresh
            or not freshness_reason
            or not freshness_reason.startswith("manifest changed: ")
        ):
            return None, None
        changed_manifests = self.native._evidence_manifest_changes("project", producer)
        reported = set(normalized)
        shared_only = bool(changed_manifests) and all(
            rel != declared_file
            and rel in reported
            and self.native._project_shared_input(rel, producer)
            for rel in changed_manifests
        )
        rebind_generation = (
            self.native._rebind_project_freshness(
                producer, expected_generation=expected_generation
            )
            if shared_only
            else None
        )
        if rebind_generation is not None:
            return (
                {
                    "producer": producer,
                    "reason": "caller-reported-shared-input-changed",
                    "changed": changed_manifests[0],
                    "changed_manifests": list(changed_manifests),
                    "mode": "freshness-rebind",
                    "warnings": [],
                },
                rebind_generation,
            )
        if declared_file not in changed_manifests or declared_file not in reported:
            return None, None
        if provider.detect(self.workspace):
            refreshed = self.native.enrich_projects(
                (producer,), expected_generation=expected_generation
            )
            return (
                {
                    "producer": producer,
                    "reason": "caller-reported-declaration-changed",
                    "changed": declared_file,
                    "changed_manifests": list(changed_manifests),
                    "mode": "topology-recollect",
                    "warnings": list(
                        cast("Sequence[object]", refreshed.get("warnings") or ())
                    ),
                },
                int(cast("int | str", refreshed["generation"])),
            )
        return None, None

    def _change_impact_surface_state(
        self,
        normalized: tuple[str, ...],
        *,
        max_depth: int,
        impact_limit_per_surface: int,
        effective_project_impact_limit: int,
        verification_references: Mapping[str, dict[str, object]] | None = None,
    ) -> _ImpactState:
        if TYPE_CHECKING:
            self = cast("RepositoryChanges", self)
        state = _ImpactState(self.reads, normalized, impact_limit_per_surface)
        for changed in normalized:
            # A caller-reported path is still accounted for when it cannot be
            # used as a relationship or project root, even without an index row.
            if (
                self.source.files.decide(changed).evidence_visibility
                is EvidenceVisibility.DENY
            ):
                state.excluded.add(changed)
                continue
            root_projects = {
                str(row.get("project_id") or "")
                for row in self.native._fresh_projects_for_path(changed)[:1]
                if str(row.get("project_id") or "")
            }
            if root_projects:
                fragment = self.native._fresh_project_dependents_with_provenance(
                    root_projects,
                    max_depth=max_depth,
                    limit=effective_project_impact_limit,
                )
                state.merge_project_fragment(fragment)
            try:
                # This private projection consumes only same-scope verified
                # reference witnesses. The public file-impact operation cannot
                # accept caller-supplied ranking evidence.
                impact = (
                    self.tasks._observe_change_relationships(
                        changed,
                        max_depth=max_depth,
                        limit_per_surface=impact_limit_per_surface,
                        verification_references=verification_references,
                    )
                    if verification_references
                    else self.impact(
                        changed,
                        max_depth=max_depth,
                        limit_per_surface=impact_limit_per_surface,
                    )
                )
            except KeyError:
                continue
            state.merge_impact(impact)
        return state

    def _change_impact_owner_cache_key(
        self, task: str, action: Mapping[str, object]
    ) -> tuple[int, str, int, int] | None:
        if TYPE_CHECKING:
            self = cast("RepositoryChanges", self)
        if self.reads.depth <= 0:
            return None
        if self._impact_owner_reuse.scope is not self.reads.scope:
            self._impact_owner_reuse.entries.clear()
            self._impact_owner_reuse.scope = self.reads.scope
        bounds = action.get("bounds")
        defaults = CHANGE_IMPACT_DEFAULT_REQUEST
        limit = (
            int(bounds.get("limit", defaults.limit))
            if isinstance(bounds, dict)
            else defaults.limit
        )
        per_role = (
            int(bounds.get("per_role", defaults.per_role))
            if isinstance(bounds, dict)
            else defaults.per_role
        )
        generation = int(self.reads.generation or self.store.generation())
        return generation, task, limit, per_role

    def _same_package_go_owner(
        self, verify_path: str, visible: Callable[[str], bool]
    ) -> str | None:
        if TYPE_CHECKING:
            self = cast("RepositoryChanges", self)
        parent = Path(verify_path).parent
        siblings = [
            candidate
            for candidate in self.store.paths_under(parent.as_posix())
            if candidate.endswith(".go")
            and not candidate.endswith("_test.go")
            and Path(candidate).parent == parent
            and visible(candidate)
        ]
        return siblings[0] if len(siblings) == 1 else None

    def _reconstruct_change_impact_owner_edges(
        self,
        task: str,
        edit_path: str,
        verify_path: str,
        visible: Callable[[str], bool],
    ) -> list[OwnershipPathHop] | None:
        if TYPE_CHECKING:
            self = cast("RepositoryChanges", self)
        starts = [verify_path]
        if verify_path.endswith("_test.go"):
            same_package = self._same_package_go_owner(verify_path, visible)
            if same_package is not None:
                starts.insert(0, same_package)
        for start in starts:
            try:
                reconstructed = self.ownership.relations(task, start, max_depth=3)
            except (KeyError, PermissionError, ValueError):
                continue
            candidate_edges = reconstructed.get("owner_path")
            if (
                str(reconstructed.get("selected") or "") == edit_path
                and isinstance(candidate_edges, list)
                and candidate_edges
            ):
                return candidate_edges
        return None

    @staticmethod
    def _owner_chain_from_edges(
        owner_edges: object,
    ) -> tuple[list[str], dict[tuple[str, str], str]]:
        chain: list[str] = []
        relations: dict[tuple[str, str], str] = {}
        if not isinstance(owner_edges, list):
            return chain, relations
        for index, edge in enumerate(owner_edges):
            if not isinstance(edge, dict):
                continue
            source = str(edge.get("from") or "")
            target = str(edge.get("to") or "")
            if index == 0 and source:
                chain.append(source)
            if target:
                chain.append(target)
            if source and target:
                relations[(source, target)] = str(edge.get("relation") or "related")
        return chain, relations

    def _change_impact_owner_chain(
        self, task: str, action: Mapping[str, object], visible: Callable[[str], bool]
    ) -> tuple[
        str, dict[str, object] | None, str, list[str], dict[tuple[str, str], str]
    ]:
        if TYPE_CHECKING:
            self = cast("RepositoryChanges", self)
        cache_key = self._change_impact_owner_cache_key(task, action)
        if cache_key is not None:
            cached = self._impact_owner_reuse.entries.get(cache_key)
            if cached is not None:
                self.reads.count("impact_owner_chain_hit")
                return deepcopy(cached)
            self.reads.count("impact_owner_chain_miss")

        ownership = action.get("ownership_resolution")
        owner_edges = (
            ownership.get("owner_path") if isinstance(ownership, dict) else None
        )
        raw_edit = action.get("edit")
        edit = raw_edit if isinstance(raw_edit, dict) else None
        edit_path = str(edit.get("path") or "") if edit else ""
        raw_verify = action.get("verify")
        verify = raw_verify if isinstance(raw_verify, dict) else None
        verify_path = str(verify.get("path") or "") if verify else ""
        if (
            (not isinstance(owner_edges, list) or not owner_edges)
            and edit_path
            and verify_path
        ):
            owner_edges = self._reconstruct_change_impact_owner_edges(
                task, edit_path, verify_path, visible
            )
        chain, relations = self._owner_chain_from_edges(owner_edges)
        result = (edit_path, verify, verify_path, chain, relations)
        if cache_key is not None:
            self._impact_owner_reuse.entries[cache_key] = deepcopy(result)
        return result

    @staticmethod
    def _apply_owner_path_impact(
        state: _ImpactState,
        chain: list[str],
        edge_relations: dict[tuple[str, str], str],
    ) -> None:
        for changed in state.changed:
            if changed not in chain:
                continue
            changed_index = chain.index(changed)
            for index in range(changed_index - 1, -1, -1):
                path = chain[index]
                state.add(
                    _ImpactCandidate(
                        path,
                        changed_index - index,
                        "task-owner-path",
                        relation=edge_relations.get((path, chain[index + 1])),
                    )
                )

    def _apply_selected_verification_impact(
        self,
        state: _ImpactState,
        edit_path: str,
        verify: dict[str, object] | None,
        verify_path: str,
        chain: list[str],
    ) -> None:
        if TYPE_CHECKING:
            self = cast("RepositoryChanges", self)
        changed_hits_task = edit_path in state.changed or any(
            path in state.changed for path in chain
        )
        if not changed_hits_task or verify is None:
            return
        plan = self.verification._task_selection_plan(verify)
        verification_meta: dict[str, object] = {
            "available": bool(plan.get("available"))
        }
        for key in ("runner", "scope", "confidence"):
            if key in plan:
                verification_meta[key] = plan.get(key)
        state.add(
            _ImpactCandidate(
                verify_path,
                1,
                "task-selected-verification",
                force_role="verification",
                verification=verification_meta,
            )
        )

    @staticmethod
    def _changed_path_evidence(
        state: _ImpactState,
    ) -> list[dict[str, object]]:
        evidence: list[dict[str, object]] = []
        for path in state.changed:
            visibility = EvidenceVisibility.DENY if path in state.excluded else None
            if visibility is None and (row := state.reads.file_row(path)) is not None:
                visibility = EvidenceVisibility(str(row["evidence_visibility"]))
            item: dict[str, object] = {
                "path": path,
                "state": "missing",
                "roles": list(change_impact_roles(path)),
            }
            if visibility is not None:
                item["state"] = (
                    "excluded" if visibility is EvidenceVisibility.DENY else "indexed"
                )
                item["evidence_visibility"] = visibility.value
            evidence.append(item)
        return evidence

    @staticmethod
    def _project_change_impact(
        state: _ImpactState,
        generation: int,
        options: ChangeImpactOptions,
        declared_refresh: dict[str, object] | None,
    ) -> dict[str, object]:
        changed_roles = ChangeImpactMixin._changed_path_evidence(state)
        result: dict[str, object] = {
            "schema": operation_schema("change_impact"),
            "generation": generation,
            "changed": changed_roles,
            "changed_evidence": {
                "reported": len(state.changed),
                "accounted_for": len(changed_roles),
                "complete": len(changed_roles) == len(state.changed),
                "states": {
                    state_name: sum(
                        1 for row in changed_roles if row["state"] == state_name
                    )
                    for state_name in ("indexed", "excluded", "missing")
                },
            },
            "surfaces": {key: rows for key, rows in state.surfaces.items() if rows},
            "bounds": {
                "depth": options.max_depth,
                "per_surface": options.impact_limit_per_surface,
                "project_impact": options.effective_project_impact_limit,
            },
            "authority": "advisory",
            "owner": "external",
            "completeness": "not-claimed",
        }
        if state.impacted_projects:
            result["projects"] = sorted(state.impacted_projects)
        project_impact = state.project_impact(options.project_impact_encoding)
        if project_impact is not None:
            result["project_impact"] = project_impact
        if declared_refresh is not None:
            if not declared_refresh.get("warnings"):
                declared_refresh.pop("warnings", None)
            result["project_refresh"] = declared_refresh
        return result

    @diagnostic_producer
    def task_impact(
        self,
        task: str,
        changed_paths: Sequence[str | Path],
        *,
        limit: int = CHANGE_IMPACT_DEFAULT_REQUEST.limit,
        per_role: int = CHANGE_IMPACT_DEFAULT_REQUEST.per_role,
        options: ChangeImpactOptions = CHANGE_IMPACT_DEFAULT_REQUEST.options,
    ) -> dict[str, object]:
        """Expose bounded changed-code impact and verification relevance.

        This is repository evidence only.  The external consumer reports paths it
        changed; Hashmarks incrementally reconciles those paths, composes the
        existing reverse-impact surface with the already-proven task ownership
        path and verification authority, and returns only affected path facts.
        It does not choose a repair, execute tests, judge the patch, or schedule
        follow-up work.
        """
        if TYPE_CHECKING:
            self = cast("RepositoryChanges", self)
        options.validate()
        normalized = _reported_change_paths(changed_paths)
        spans = normalize_changed_line_spans(options.changed_line_spans, normalized)

        # A standalone CLI/service call may arrive before a warm map exists.
        # Establish the repository map once, then keep the post-change refresh
        # bounded to the caller-reported paths.
        self.reads.ready()
        if not self.reads.depth:
            self.index.reconcile_partial_discovery()
        sync_result = self.index.sync(normalized)

        # Declared project links are topology owned by the repository.  A
        # caller-reported edit to one of that provider's freshness-bound shared
        # inputs invalidates the old snapshot by design.  Recollect only this
        # cheap declarative provider so post-change impact can bind the same
        # declared topology to the current input bytes.  Other native/project
        # providers remain untouched.
        declared_refresh, refresh_generation = self._refresh_declared_project_impact(
            normalized,
            expected_generation=sync_result.generation,
        )
        decision_generation = (
            sync_result.generation if refresh_generation is None else refresh_generation
        )

        def observe(scope: ReadScope) -> dict[str, object]:
            action = self.tasks.action_map(task, limit=limit, per_role=per_role)
            line_evidence = (
                observe_changed_line_spans(self.source, spans) if spans else None
            )
            verification_references = _changed_symbol_verifier_references(
                self.source, action, line_evidence, normalized
            )
            state = self._change_impact_surface_state(
                normalized,
                max_depth=options.max_depth,
                impact_limit_per_surface=options.impact_limit_per_surface,
                effective_project_impact_limit=options.effective_project_impact_limit,
                verification_references=verification_references,
            )
            edit_path, verify, verify_path, chain, edge_relations = (
                self._change_impact_owner_chain(task, action, state.visible)
            )
            self._apply_owner_path_impact(state, chain, edge_relations)
            self._apply_selected_verification_impact(
                state, edit_path, verify, verify_path, chain
            )
            state.fill_from_adjacency()
            result = self._project_change_impact(
                state, scope.generation, options, declared_refresh
            )
            if line_evidence is not None:
                result["changed_line_evidence"] = line_evidence
            return validate_operation_response("change_impact", result)

        return self.reads.observe(observe, expected_generation=decision_generation)
