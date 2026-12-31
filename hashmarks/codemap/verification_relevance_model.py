"""Owner-independent verification observation values, without task services."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Literal, cast

from hashmarks.operation_contract import operation_schema

from .query_primitives import _query_terms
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


_MAX_REUSE_MEMBERS = 1024


@dataclass(slots=True)
class _VerificationInputs:
    """Keep distinct source claims before verification filters or clips candidates."""

    _members: dict[str, dict[str, object]] | None = field(
        default_factory=dict, init=False, repr=False
    )

    def discard(self) -> None:
        """A missing or inconsistent input prevents reuse of the whole result."""
        self._members = None

    def record(self, members: Iterable[object]) -> None:
        if self._members is None:
            return
        for value in members:
            if not isinstance(value, Mapping):
                self.discard()
                return
            member = cast("Mapping[str, object]", value)
            path = member.get("path")
            state = member.get("state")
            revision = member.get("member_revision")
            if not isinstance(path, str) or not path:
                self.discard()
                return
            claim: dict[str, object] = {"path": path, "state": state}
            if state == "known-present" and isinstance(revision, str) and revision:
                claim["member_revision"] = revision
            elif state != "known-absent" or "member_revision" in member:
                self.discard()
                return
            previous = self._members.setdefault(path, claim)
            if previous != claim or len(self._members) > _MAX_REUSE_MEMBERS:
                self.discard()
                return

    def record_support(self, observation: Mapping[str, object]) -> None:
        members = observation.get("supporting_source_members")
        if not isinstance(members, list) or not members:
            # Unavailable nominations can omit their source observations.
            self.discard()
            return
        self.record(members)

    def claims(self) -> tuple[dict[str, object], ...] | None:
        """None disables reuse of this result, never the underlying observation."""
        return tuple(self._members.values()) if self._members is not None else None


@dataclass(frozen=True)
class VerificationRequest:
    scope: ReadScope
    query: NormalizedTaskQuery
    owner_state: Literal["nominated", "admitted", "unresolved"]
    edit: Mapping[str, object] | None
    current_verify: Mapping[str, object] | None
    rows: tuple[Mapping[str, object], ...]
    observe_fixture_inputs: bool = False


@dataclass(frozen=True, kw_only=True)
class _TaskVerificationRequest(VerificationRequest):
    """Keep undisclosed contributors private to task composition."""

    inputs: _VerificationInputs | None = field(repr=False, compare=False)
    replacement_admissible: bool = True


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
    inputs: _VerificationInputs | None = None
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

    def import_matches(self, path: str, target: str, symbol: str) -> bool:
        """Qualify the current import target independently of neighbouring rows."""
        observed = self.import_owner_evidence.get((path, target))
        if observed is None or target.rsplit(".", 1)[-1] != symbol.rsplit(".", 1)[-1]:
            # A different endpoint may have observed another target of this
            # alias. Its file owner alone cannot qualify this declaration.
            self.record_unresolved_reference(path)
            return False
        if not observed[0]:
            if RepositoryDomain.TEST in classify_repository_path(path):
                self.unresolved_import_identity_paths.add(path)
            else:
                self.record_unresolved_reference(path)
            return False
        if self.edit_path not in observed[0]:
            return False
        if "." in symbol:
            # Importing a free name is not an attribute access on a class.
            self.record_unresolved_reference(path)
            return False
        return True

    def bare_call_matches(
        self,
        path: str,
        symbol: str,
        target: str,
        line: int,
        index: VerificationReferenceIndex | None,
    ) -> bool:
        """A different alias or lexical scope cannot supply this call's import."""
        if index is None:
            self.record_unresolved_reference(path)
            return False
        # The syntax owner excludes non-evaluated arms. Only an observed
        # unresolved call contributes uncertainty from an admitted index.
        imports = index.bare_calls.get((target, line), set())
        if None in imports:
            self.record_unresolved_reference(path)
        # An independently observed import edge retains its own use witness
        # even if another call on the same line cannot be attributed.
        matched = False
        for imported in imports:
            if imported is not None and self.import_matches(path, imported, symbol):
                matched = True
        return matched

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


def _replacement_admissible(request: VerificationRequest) -> bool:
    return not isinstance(request, _TaskVerificationRequest) or (
        request.replacement_admissible
    )


def qualify_verifier_selection(
    request: VerificationRequest,
    state: _VerificationRelevanceState,
    candidates: Sequence[dict[str, object]],
    select: Callable[..., tuple[dict[str, object] | None, str]],
) -> tuple[dict[str, object] | None, str]:
    """Qualify the existing selection against its nominated owner scope."""
    selected, reason = select(
        candidates,
        state.current_path,
        uniqueness_admissible=not state.search_bound_reasons
        and not state.identity_ambiguous,
    )
    if _replacement_admissible(request):
        return selected, reason
    # Retain candidate reference observations but do not replace the canonical
    # verifier on the authority of an unadmitted structural nomination.
    if selected is None or selected.get("path") != state.current_path:
        selected = next(
            (row for row in candidates if row.get("path") == state.current_path),
            None,
        )
        reason = "canonical-verification-without-edit-owner"
    if selected is not None:
        selected = {
            **selected,
            "verification_selection_authority": False,
            "edit_relationship": "unestablished",
            "negative_evidence_admissible": False,
        }
        symbols = (
            *cast("Sequence[str]", selected.get("reference_symbols") or ()),
            *cast("Sequence[str]", selected.get("indirect_reference_symbols") or ()),
        )
        # A reference to an unrelated member cannot narrow its test node.
        # Matching names preserve an existing canonical node, not proof.
        if not symbols or not all(
            bool(terms := set(_query_terms(symbol))) and terms <= state.task_terms
            for symbol in symbols
        ):
            selected["test_symbol"] = None
    return selected, reason


def qualify_verifier_relevance(
    request: VerificationRequest, result: VerificationRelevance
) -> VerificationRelevance:
    if not _replacement_admissible(request):
        result["negative_evidence_admissible"] = False
    return result
