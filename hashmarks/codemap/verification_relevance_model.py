"""Owner-independent verification observation values, without task services."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Literal

from hashmarks.operation_contract import operation_schema

from .repository_domains import RepositoryDomain, classify_repository_path

if TYPE_CHECKING:
    from .decision_session import ReadScope
    from .query_router import NormalizedTaskQuery
    from .task_evidence_types import TaskCandidate, VerificationRelevance
    from .verification_reference_syntax import VerificationReferenceIndex


def verification_without_edit_owner(current_path: str) -> VerificationRelevance:
    selected: TaskCandidate | None = None
    if current_path:
        selected = {
            "path": current_path,
            "selection_reason": "canonical-verification-without-edit-owner",
            "reference_symbols": [],
            "namespace_overlap": 0,
            "task_anchor_terms": [],
            "test_symbol": None,
        }
    return {
        "schema": operation_schema("verification_relevance"),
        "selected": selected,
        "candidates": [selected] if selected else [],
        "selection_reason": "no-edit-owner",
        "selection_changed": False,
        "authority": "bounded-index-evidence-not-verification-execution",
        "secret_knowledge_used": False,
    }


@dataclass(frozen=True)
class _VerificationSelectionState:
    generation: int
    identity_generation: int | None
    stale: bool
    verify: Mapping[str, object] | None
    action: Mapping[str, object]
    verification_digest: str


@dataclass(frozen=True)
class VerificationRequest:
    scope: ReadScope
    query: NormalizedTaskQuery
    owner_state: Literal["nominated", "admitted", "unresolved"]
    edit: Mapping[str, object] | None
    current_verify: Mapping[str, object] | None
    rows: tuple[Mapping[str, object], ...]
    observe_fixture_inputs: bool = False


@dataclass
class _VerificationRelevanceState:
    current_path: str
    edit_path: str
    generic_parts: set[str]
    edit_parts: set[str]
    task_terms: set[str]
    canonical_rank: dict[str, int]
    candidate_paths: set[str]
    refs_by_path: dict[str, set[str]]
    indirect_refs_by_path: dict[str, set[str]]
    indirect_via_paths: dict[str, set[str]]
    source_ref_paths: set[str]
    unresolved_import_identity_paths: set[str]
    file_read_references: dict[str, list[dict[str, object]]] = field(
        default_factory=dict
    )
    search_bound_reasons: set[str] = field(default_factory=set)
    reference_indexes: dict[str, VerificationReferenceIndex | None] = field(
        default_factory=dict
    )
    # One observation only; copied endpoints replay the cached uncertainty too.
    import_owner_evidence: dict[tuple[str, str], tuple[frozenset[str], bool]] = field(
        default_factory=dict
    )
    import_owner_contributors: dict[str, set[str]] = field(default_factory=dict)
    unresolved_reference_identity_paths: set[str] = field(default_factory=set)
    # Direct and indirect endpoint copies share the observed causes, never
    # their qualified reference links. Collect before any path disclosure.
    indirect: bool = False
    unresolved_verifier_references: set[str] = field(default_factory=set)
    python_guards: dict[str, set[str | None]] = field(default_factory=dict)
    direct_uses: dict[str, set[str | None]] = field(default_factory=dict)
    indirect_tests: dict[str, set[str | None]] = field(default_factory=dict)
    reference_path_roles: dict[str, str] = field(default_factory=dict)
    lexical_test_paths: tuple[str, ...] | None = None
    module_test_paths: tuple[str, ...] | None = None
    ecmascript_reference_evidence: dict[str, dict[str, object]] = field(
        default_factory=dict
    )
    pythonpath_contexts: dict[str, tuple[str, ...]] = field(default_factory=dict)
    import_context_evidence: dict[str, dict[str, object]] = field(default_factory=dict)

    def record_unresolved_reference(self, path: str) -> None:
        """Keep caller uncertainty separate from uncertainty in verifier identity."""
        self.unresolved_reference_identity_paths.add(path)
        if RepositoryDomain.TEST in classify_repository_path(path):
            self.unresolved_verifier_references.add(
                "indirect-reference" if self.indirect else "direct-reference"
            )

    def record_import_uses(
        self, path: str, target: str, index: VerificationReferenceIndex | None
    ) -> None:
        if index is None:
            return
        self.python_guards.setdefault(path, set()).update(index.guards.get(target, ()))
        self.direct_uses.setdefault(path, set()).update(index.name_uses.get(target, ()))
        if target in index.uncertain_imports:
            self.record_unresolved_reference(path)

    @property
    def identity_ambiguous(self) -> bool:
        return bool(
            self.unresolved_import_identity_paths
            or self.unresolved_reference_identity_paths
        )

    def verifier_identity_sources(self) -> list[str]:
        sources = set(self.unresolved_verifier_references)
        if self.unresolved_import_identity_paths:
            sources.add("import")
        return sorted(sources)
