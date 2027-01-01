from __future__ import annotations

import time
from collections.abc import Mapping, Sequence
from copy import deepcopy
from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal, cast

from hashmarks.evidence_context import validate_evidence_context
from hashmarks.operation_contract import (
    operation_response,
    operation_schema,
    validate_operation_response,
)
from hashmarks.paths import normalize_relative_path

from .change_impact import ChangeImpactMixin, _reported_change_paths
from .decision_session import ReadScope
from .evidence_packet import TASK_EVIDENCE_DEFAULT_OPTIONS
from .repository_observation import packet_digest
from .task_receipts import task_role_anchor
from .verification_ownership import (
    CANDIDATE_REFERENCE_DISPLAY_ROWS,
    candidate_reference_locators,
    verification_qualification,
)

if TYPE_CHECKING:
    from pathlib import Path

    from .repository_changes import RepositoryChanges
    from .task_evidence_types import (
        PreviousTaskEvidence,
        TaskEvidencePacket,
        TaskEvidenceProvenance,
        TaskPathChange,
        TaskPostChangeDelta,
        TaskPostChangeReplacement,
    )


@dataclass(frozen=True, slots=True)
class PostChangeOptions:
    """Previous anchors and bounds for one post-change projection."""

    previous_edit_path: str | None = None
    previous_verify_path: str | None = None
    limit: int = 20
    per_role: int = 3
    token_budget: int = 512


POST_CHANGE_DEFAULT_OPTIONS = PostChangeOptions()


def _ambiguous_ownership(packet: Mapping[str, object]) -> tuple[object, ...] | None:
    """Keep observed competing paths and occurrences separate from the first candidate."""
    ownership = packet.get("ownership")
    if not isinstance(ownership, Mapping) or ownership.get("status") != "ambiguous":
        return None
    ambiguity = ownership.get("ambiguity")
    if not isinstance(ambiguity, Mapping):
        return None
    candidates = ambiguity.get("candidates")
    return (
        ambiguity.get("reason"),
        ambiguity.get("task_local_structural_owners"),
        [task_role_anchor(row) for row in candidates]
        if isinstance(candidates, list)
        else None,
    )


def _field_declaration_digests(packet: Mapping[str, object]) -> list[str]:
    """Compare only field-bearing rows, independent of global generation and rank."""
    retrieval = packet.get("retrieval")
    rows = retrieval.get("results") if isinstance(retrieval, Mapping) else None
    if not isinstance(rows, list):
        return []
    digests = []
    for row in rows:
        context = row.get("field_declarations") if isinstance(row, Mapping) else None
        if not isinstance(context, Mapping):
            continue
        # Discovery identity includes the repository-wide fingerprint. Keep
        # declaration and supporting member revisions and their qualifications.
        fields = {
            key: value
            for key, value in context.items()
            if key not in {"repository", "discovery_identity"}
        }
        repository = context.get("repository")
        if isinstance(repository, Mapping):
            fields["repository"] = {
                key: value
                for key, value in repository.items()
                if key
                not in {"source_identity", "codemap_generation", "identity_generation"}
            }
        digests.append(
            packet_digest(
                operation_schema("task_evidence"),
                {"path": row.get("path"), "field_declarations": fields},
            )
        )
    return sorted(digests)


def _verification_qualification_digest(
    verification: Mapping[str, object],
) -> str | None:
    """Compare the bounded selection proof separately from node and source identity."""
    relevance = verification.get("relevance")
    if not isinstance(relevance, Mapping):
        return None
    qualification = verification_qualification(relevance)
    selected = relevance.get("selected")
    if isinstance(selected, Mapping):
        qualification["selected"] = {
            key: selected[key]
            for key in (
                "reference_strength",
                "direct_reference",
                "indirect_reference",
                "reference_symbols",
                "indirect_reference_symbols",
                "indirect_via_paths",
            )
            if key in selected
        }
    return packet_digest(operation_schema("verification_relevance"), qualification)


@dataclass(frozen=True, slots=True)
class _CandidateReferences:
    qualifier: dict[str, object]
    locators: list[dict[str, object]]
    basis_count: int

    def comparison_identity(self) -> tuple[dict[str, object], list[str]]:
        # Do not mistake reordered observations or unrelated source body
        # revisions for changed reference locators.
        return self.qualifier, sorted(
            packet_digest("hashmarks.verification-reference-locator.v1", item)
            for item in self.locators
        )

    def display(self) -> dict[str, object]:
        shown = self.locators[:CANDIDATE_REFERENCE_DISPLAY_ROWS]
        return {
            **self.qualifier,
            "source_candidate_basis": {
                "shown": shown,
                "omitted": self.basis_count - len(shown),
            },
        }


def _candidate_reference_rows(
    packet: Mapping[str, object],
) -> dict[str, _CandidateReferences]:
    verification = packet.get("verification")
    relevance = (
        verification.get("relevance") if isinstance(verification, Mapping) else None
    )
    rows = relevance.get("candidates") if isinstance(relevance, Mapping) else None
    observed: dict[str, _CandidateReferences] = {}
    if not isinstance(rows, list):
        return observed
    for row in rows:
        if not isinstance(row, Mapping) or not isinstance(row.get("path"), str):
            continue
        locators, basis_count = candidate_reference_locators(row)
        if not locators:
            continue
        observed[row["path"]] = _CandidateReferences(
            {
                key: row[key]
                for key in (
                    "test_symbol",
                    "reference_strength",
                    "edit_relationship",
                    "verification_selection_authority",
                    "negative_evidence_admissible",
                )
                if key in row
            },
            locators,
            basis_count,
        )
    return observed


def _candidate_reference_comparison(
    previous: Mapping[str, object], current: Mapping[str, object]
) -> dict[str, object] | None:
    """Compare returned positive candidate witnesses, never their absent universe."""
    before = _candidate_reference_rows(previous)
    after = _candidate_reference_rows(current)
    changes: list[dict[str, object]] = []
    for path in dict.fromkeys((*after, *before)):
        old, new = before.get(path), after.get(path)
        if (
            old is not None
            and new is not None
            and old.comparison_identity() == new.comparison_identity()
        ):
            continue
        changes.append(
            {
                "path": path,
                "before": old.display() if old is not None else None,
                "after": new.display() if new is not None else None,
            }
        )
    if not changes:
        return None
    return {
        "scope": "bounded-positive-candidate-reference-locators",
        "source_revisions_compared": False,
        "negative_evidence_admissible": False,
        "changes": changes[:CANDIDATE_REFERENCE_DISPLAY_ROWS],
        "changed_rows_omitted": max(0, len(changes) - CANDIDATE_REFERENCE_DISPLAY_ROWS),
    }


class PostChangeMixin(ChangeImpactMixin):
    @staticmethod
    def _post_change_relationship_evidence(
        previous: Mapping[str, object], current: Mapping[str, object]
    ) -> dict[str, object] | None:
        """Compare bounded task projections without deriving claim-set removals."""
        endpoints: list[dict[str, object] | None] = []
        for packet in (previous, current):
            observation = packet.get("semantic_relationships")
            if not isinstance(observation, Mapping):
                endpoints.append(None)
                continue
            # A compact relationship observation can also supply the outer
            # endpoint when direct discovery is unavailable. Its claims then
            # appear at both levels, but belong to just one observation.
            summary = {
                key: deepcopy(value)
                for key, value in observation.items()
                if key not in {"claims", "evidence", "evidence_refs"}
            }
            evidence = observation.get("evidence")
            if isinstance(evidence, Mapping):
                summary["evidence"] = {
                    key: deepcopy(value)
                    for key, value in evidence.items()
                    if key != "claims"
                }
                summary["claims_omitted_from_summary"] = len(evidence.get("claims", []))
            endpoints.append(summary)
        before, after = endpoints
        if before is None and after is None:
            return None
        return {
            "authority": "task-semantic-evidence-comparison-only",
            "scope": "bounded-task-evidence-projection",
            "claim_set_comparison": "not-performed",
            "negative_evidence_admissible": False,
            "before": before,
            "after": after,
            "changed": before != after,
        }

    def _post_change_attach_relationship_evidence(
        self,
        result: TaskPostChangeDelta,
        previous: Mapping[str, object],
        current: Mapping[str, object],
    ) -> None:
        relationships = self._post_change_relationship_evidence(previous, current)
        if relationships is None:
            return
        result["semantic_relationships"] = relationships
        key: Literal["invalidated", "reused"] = (
            "invalidated" if relationships["changed"] else "reused"
        )
        result[key].append("semantic-relationship-evidence")
        if relationships["changed"]:
            result["change"] = "changed"

    @staticmethod
    def _post_change_attach_candidate_references(
        result: TaskPostChangeDelta,
        previous: Mapping[str, object],
        current: Mapping[str, object],
    ) -> None:
        candidate_references = _candidate_reference_comparison(previous, current)
        if candidate_references is not None:
            result["verification_candidate_references"] = candidate_references
            result["invalidated"].append("verification-candidate-reference-locators")
            result["change"] = "changed"

    @staticmethod
    def _post_change_previous_value(packet: Mapping[str, object], key: str) -> object:
        ownership = packet.get("ownership")
        ownership = ownership if isinstance(ownership, Mapping) else {}
        verification = packet.get("verification")
        verification = verification if isinstance(verification, Mapping) else {}
        value = packet.get(key)
        if key in {"candidate", "owner"}:
            value = task_role_anchor(ownership.get(key))
        elif key == "candidate_path":
            candidate = ownership.get("candidate")
            candidate = candidate if isinstance(candidate, Mapping) else {}
            value = str(candidate.get("path") or "") or None
        elif key == "candidate_basis":
            value = str(ownership.get("candidate_basis") or "") or None
        elif key == "owner_basis":
            value = str(ownership.get("basis") or "") or None
        elif key == "verification_surface":
            value = task_role_anchor(verification.get("selected"))
        elif key == "verification_plan":
            # Use the same complete advisory plan identity as the decision receipt.
            value = packet_digest(
                "hashmarks.verification-plan.v1", verification.get("plan")
            )
        elif key == "verification_qualification":
            value = _verification_qualification_digest(verification)
        return value

    def _post_change_authority_diff(
        self,
        previous_evidence: Mapping[str, object],
        current: TaskEvidencePacket,
        *,
        generation_changed: bool,
    ) -> tuple[list[str], list[str], bool, bool]:
        invalidated = ["previous-evidence-generation"] if generation_changed else []
        reused: list[str] = []
        ownership_changed = _ambiguous_ownership(
            previous_evidence
        ) != _ambiguous_ownership(current)
        if ownership_changed:
            invalidated.append("ownership-ambiguity")
        if _field_declaration_digests(previous_evidence) != _field_declaration_digests(
            current
        ):
            invalidated.append("field-declarations")
        verification_changed = False
        for key, label, domain, reusable in (
            ("candidate", "task-candidate", "ownership", True),
            ("candidate_basis", "candidate-basis", "ownership", True),
            ("owner", "owner", "ownership", True),
            ("owner_basis", "owner-basis", "ownership", True),
            ("verification_surface", "verification-surface", "verification", True),
            (
                "verification_plan",
                "verification-plan",
                "verification",
                current["verification"]["plan"]["available"],
            ),
            # The compact comparison cannot certify reuse of omitted evidence.
            (
                "verification_qualification",
                "verification-qualification",
                "verification",
                False,
            ),
        ):
            previous_value = self._post_change_previous_value(previous_evidence, key)
            current_value = self._post_change_previous_value(current, key)
            if previous_value == current_value:
                if reusable and current_value not in (None, "", (), []):
                    reused.append(label)
                continue
            invalidated.append(label)
            if domain == "ownership":
                ownership_changed = True
            else:
                verification_changed = True
        return invalidated, reused, ownership_changed, verification_changed

    def _post_change_revision_snapshot(
        self, paths: Sequence[str]
    ) -> dict[str, str | None]:
        if TYPE_CHECKING:
            self = cast("RepositoryChanges", self)
        revisions: dict[str, str | None] = {}
        for path in paths:
            row = self.reads.file_row(path)
            revisions[path] = (
                None
                if row is None or not row["file_digest"]
                else str(row["file_digest"])
            )
        return revisions

    def _post_change_path_changes(
        self,
        paths: Sequence[str],
        before_revisions: Mapping[str, str | None],
    ) -> list[TaskPathChange]:
        if TYPE_CHECKING:
            self = cast("RepositoryChanges", self)
        changes: list[TaskPathChange] = []
        for path in paths:
            row = self.reads.file_row(path)
            after_revision = (
                None
                if row is None or not row["file_digest"]
                else str(row["file_digest"])
            )
            before_revision = before_revisions[path]
            if before_revision is None and after_revision is None:
                state = "unindexed"
            elif before_revision is None:
                state = "added"
            elif after_revision is None:
                state = "removed"
            elif before_revision == after_revision:
                state = "unchanged"
            else:
                state = "changed"
            item: TaskPathChange = {"path": path, "state": state}
            if state in {"added", "changed"} and after_revision is not None:
                item["revision"] = after_revision
            changes.append(item)
        return changes

    def _post_change_previous_evidence_reasons(
        self,
        task: str,
        previous_evidence: Mapping[str, object],
        receipt: Mapping[str, object],
        provenance: Mapping[str, object],
        *,
        generation_before: int,
    ) -> list[str]:
        if TYPE_CHECKING:
            self = cast("RepositoryChanges", self)
        reasons: list[str] = []
        if (
            str(receipt.get("repository_identity") or "")
            != self.reads.repository_identity()
        ):
            reasons.append("repository-mismatch")
        expected_task = packet_digest("hashmarks.task.v1", {"task": task})
        if str(receipt.get("task_identity") or "") != expected_task:
            reasons.append("task-mismatch")
        if receipt.get("codemap_generation") != generation_before:
            reasons.append("codemap-generation-mismatch")
        context = validate_evidence_context(receipt, provenance)
        if not context["valid"]:
            reasons.extend(
                str(reason) for reason in cast("Sequence[str]", context["reasons"])
            )
        packet_identity = previous_evidence.get("evidence_packet_identity")
        packet_schema = str(previous_evidence.get("schema") or "")
        expected_packet_identity = "sha256:" + packet_digest(
            packet_schema,
            {
                key: value
                for key, value in previous_evidence.items()
                if key != "evidence_packet_identity"
            },
        )
        if packet_identity != expected_packet_identity:
            reasons.append("evidence-packet-identity-mismatch")
        return reasons

    def _validate_post_change_previous_evidence(
        self,
        task: str,
        previous_evidence: Mapping[str, object],
        *,
        generation_before: int,
    ) -> None:
        """Fail closed unless previous evidence belongs to this exact continuity cut."""
        receipt = previous_evidence.get("evidence_receipt")
        provenance = previous_evidence.get("provenance")
        if not isinstance(receipt, Mapping) or not isinstance(provenance, Mapping):
            raise ValueError(
                "previous_evidence must contain bound authority receipt and provenance"
            )
        reasons = self._post_change_previous_evidence_reasons(
            task,
            previous_evidence,
            receipt,
            provenance,
            generation_before=generation_before,
        )
        if reasons:
            raise ValueError(
                "previous_evidence continuity mismatch: "
                + ", ".join(dict.fromkeys(reasons))
            )

    def _post_change_previous_index_binding(
        self,
        previous_evidence: Mapping[str, object],
        previous_provenance: Mapping[str, object],
    ) -> tuple[str, str | None]:
        if TYPE_CHECKING:
            self = cast("RepositoryChanges", self)
        previous_candidate = self._post_change_previous_value(
            previous_evidence, "candidate_path"
        )
        previous_revision = (
            str(previous_provenance.get("revision"))
            if previous_provenance.get("revision")
            else None
        )
        if not isinstance(previous_candidate, str) or not previous_revision:
            return "unbound", previous_revision
        row = self.reads.file_row(previous_candidate)
        indexed_before = (
            None if row is None or not row["file_digest"] else str(row["file_digest"])
        )
        return (
            "current" if indexed_before == previous_revision else "mismatch"
        ), previous_revision

    def _post_change_current_evidence(
        self,
        task: str,
        *,
        limit: int,
        per_role: int,
        token_budget: int,
    ) -> tuple[TaskEvidencePacket, TaskEvidenceProvenance, str]:
        if TYPE_CHECKING:
            self = cast("RepositoryChanges", self)
        current = self.tasks.evidence(
            task,
            limit=limit,
            per_role=per_role,
            token_budget=token_budget,
        )
        provenance = current["provenance"]
        ownership = current.get("ownership")
        ownership = ownership if isinstance(ownership, Mapping) else {}
        return current, provenance, str(ownership.get("status") or "unresolved")

    def _post_change_evidence_diff(
        self,
        previous_evidence: Mapping[str, object],
        current: TaskEvidencePacket,
        previous_provenance: Mapping[str, object],
        provenance: TaskEvidenceProvenance,
        *,
        generation_changed: bool,
        previous_revision: str | None,
    ) -> tuple[list[str], list[str], TaskPostChangeReplacement]:
        invalidated, reused, ownership_changed, verification_changed = (
            self._post_change_authority_diff(
                previous_evidence,
                current,
                generation_changed=generation_changed,
            )
        )
        replacement: TaskPostChangeReplacement = {}

        if ownership_changed:
            replacement["ownership"] = deepcopy(current["ownership"])
        if verification_changed:
            replacement["verification"] = deepcopy(current["verification"])

        previous_why = (
            str(previous_provenance.get("why"))
            if previous_provenance.get("why")
            else None
        )
        current_why = str(provenance.get("why")) if provenance.get("why") else None
        if previous_why == current_why and current_why is not None:
            reused.append("selection-provenance")
        elif previous_why != current_why:
            invalidated.append("selection-provenance")

        current_revision = (
            str(provenance.get("revision")) if provenance.get("revision") else None
        )
        if previous_revision == current_revision and current_revision not in (None, ""):
            reused.append("candidate-source-revision")
        elif previous_revision != current_revision:
            invalidated.append("candidate-source-revision")

        if previous_why != current_why or self._post_change_previous_value(
            previous_evidence, "candidate_path"
        ) != self._post_change_previous_value(current, "candidate_path"):
            replacement["provenance"] = (
                {"why": provenance["why"], "revision": provenance["revision"]}
                if "revision" in provenance
                else {"why": provenance["why"]}
            )
        return invalidated, reused, replacement

    @operation_response("post_change")
    def task_delta(
        self,
        task: str,
        changed_paths: Sequence[str | Path],
        *,
        previous_evidence: PreviousTaskEvidence,
        limit: int = TASK_EVIDENCE_DEFAULT_OPTIONS.limit,
        per_role: int = TASK_EVIDENCE_DEFAULT_OPTIONS.per_role,
        token_budget: int = TASK_EVIDENCE_DEFAULT_OPTIONS.token_budget,
    ) -> TaskPostChangeDelta:
        """Refresh changed paths and report role-separated evidence invalidation."""
        delta, _ = self.task_delta_observation(
            task,
            changed_paths,
            previous_evidence=previous_evidence,
            limit=limit,
            per_role=per_role,
            token_budget=token_budget,
        )
        return delta

    def task_delta_observation(
        self,
        task: str,
        changed_paths: Sequence[str | Path],
        *,
        previous_evidence: PreviousTaskEvidence,
        limit: int = TASK_EVIDENCE_DEFAULT_OPTIONS.limit,
        per_role: int = TASK_EVIDENCE_DEFAULT_OPTIONS.per_role,
        token_budget: int = TASK_EVIDENCE_DEFAULT_OPTIONS.token_budget,
    ) -> tuple[TaskPostChangeDelta, TaskEvidencePacket]:
        """Return the delta and the exact packet observed in its after-generation."""
        if TYPE_CHECKING:
            self = cast("RepositoryChanges", self)
        if token_budget < 1:
            raise ValueError("token_budget must be >= 1")
        if not isinstance(previous_evidence, dict) or previous_evidence.get(
            "schema"
        ) != operation_schema("task_evidence"):
            raise ValueError(
                f"previous_evidence must be a {operation_schema('task_evidence')} packet"
            )
        normalized = _reported_change_paths(changed_paths)

        generation_before = self.store.generation()
        with self.reads.session(expected_generation=generation_before):
            self._validate_post_change_previous_evidence(
                task,
                previous_evidence,
                generation_before=generation_before,
            )
            before_revisions = self._post_change_revision_snapshot(normalized)
            previous_provenance = previous_evidence.get("provenance")
            previous_provenance = (
                previous_provenance if isinstance(previous_provenance, Mapping) else {}
            )
            previous_index_binding, previous_revision = (
                self._post_change_previous_index_binding(
                    previous_evidence,
                    previous_provenance,
                )
            )
        sync_result = self.index.sync(normalized)

        def observe(scope: ReadScope) -> tuple[TaskPostChangeDelta, TaskEvidencePacket]:
            current, provenance, ownership_status = self._post_change_current_evidence(
                task,
                limit=limit,
                per_role=per_role,
                token_budget=token_budget,
            )
            invalidated, reused, replacement = self._post_change_evidence_diff(
                previous_evidence,
                current,
                previous_provenance,
                provenance,
                generation_changed=scope.generation != generation_before,
                previous_revision=previous_revision,
            )
            result: TaskPostChangeDelta = {
                "schema": operation_schema("post_change"),
                "change": "changed" if invalidated else "unchanged",
                "ownership_status": ownership_status,
                "path_changes": self._post_change_path_changes(
                    normalized, before_revisions
                ),
                "generation_before": generation_before,
                "generation_after": scope.generation,
                "invalidated": invalidated,
                "reused": reused,
                "freshness": str(current["freshness"].get("state") or "unknown"),
                "scope": "changed-paths-only",
                "consumer_owner": "external",
            }
            self._post_change_attach_relationship_evidence(
                result, previous_evidence, current
            )
            self._post_change_attach_candidate_references(
                result, previous_evidence, current
            )
            if previous_index_binding != "current":
                result["previous_index_binding"] = previous_index_binding
            if any(
                (
                    sync_result.derived_surfaces_changed,
                    sync_result.derived_surfaces_preserved,
                    sync_result.semantic_invalidation_shields,
                )
            ):
                result["semantic_invalidation"] = {
                    "changed": sync_result.derived_surfaces_changed,
                    "preserved": sync_result.derived_surfaces_preserved,
                    "shields": sync_result.semantic_invalidation_shields,
                }
            if replacement:
                result["replacement"] = replacement
            validate_operation_response("post_change", result)
            return result, current

        return self.reads.observe(observe, expected_generation=sync_result.generation)

    @operation_response("refresh_after_change_delta")
    def refresh_delta(
        self,
        task: str,
        changed_paths: Sequence[str | Path],
        *,
        options: PostChangeOptions = POST_CHANGE_DEFAULT_OPTIONS,
    ) -> dict[str, object]:
        """Refresh changed paths and expose only changed action anchors."""
        self = cast("RepositoryChanges", self)
        normalized = _reported_change_paths(changed_paths)
        sync_result = self.index.sync(normalized)

        def observe(scope: ReadScope) -> dict[str, object]:
            brief = self.tasks.decision_brief(
                task,
                limit=options.limit,
                per_role=options.per_role,
                token_budget=options.token_budget,
            )
            edit = brief.get("edit")
            edit = edit if isinstance(edit, dict) else None
            verify = brief.get("verify")
            verify = verify if isinstance(verify, dict) else None
            current_edit = str(edit.get("path")) if edit and edit.get("path") else None
            current_verify = (
                str(verify.get("path")) if verify and verify.get("path") else None
            )
            prior_edit = (
                normalize_relative_path(options.previous_edit_path, allow_root=False)
                if options.previous_edit_path
                else None
            )
            prior_verify = (
                normalize_relative_path(options.previous_verify_path, allow_root=False)
                if options.previous_verify_path
                else None
            )
            result: dict[str, object] = {
                "schema": operation_schema("refresh_after_change_delta"),
                "changed_paths": list(normalized),
                "generation": scope.generation,
            }
            if edit is not None and current_edit != prior_edit:
                result["edit"] = dict(edit)
                owner_path = brief.get("owner_path")
                if isinstance(owner_path, list) and owner_path:
                    result["owner_path"] = list(owner_path)
            if verify is not None and current_verify != prior_verify:
                result["verify"] = dict(verify)
                argv = brief.get("verification_argv")
                if isinstance(argv, list):
                    result["verification_argv"] = list(argv)
            if bool(brief.get("stale")):
                result["stale"] = True
            if not bool(brief.get("safe", True)):
                result["safe"] = False
            return result

        return self.reads.observe(observe, expected_generation=sync_result.generation)

    @operation_response("refresh_after_change_brief")
    def refresh_brief(
        self,
        task: str,
        changed_paths: Sequence[str | Path],
        *,
        limit: int = POST_CHANGE_DEFAULT_OPTIONS.limit,
        per_role: int = POST_CHANGE_DEFAULT_OPTIONS.per_role,
        token_budget: int = POST_CHANGE_DEFAULT_OPTIONS.token_budget,
    ) -> dict[str, object]:
        """Refresh changed paths and return a compact post-refresh decision."""
        if TYPE_CHECKING:
            self = cast("RepositoryChanges", self)
        normalized = _reported_change_paths(changed_paths)
        before = self.store.generation()
        started = time.perf_counter()
        sync_result = self.index.sync(normalized)
        refresh_ms = (time.perf_counter() - started) * 1000.0

        def observe(scope: ReadScope) -> dict[str, object]:
            brief = self.tasks.decision_brief(
                task,
                limit=limit,
                per_role=per_role,
                token_budget=token_budget,
            )
            return {
                "schema": operation_schema("refresh_after_change_brief"),
                "changed_paths": list(normalized),
                "generation_before": before,
                "generation_after": scope.generation,
                "refresh_ms": refresh_ms,
                "decision_brief": brief,
                "scope": "changed-paths-only",
                "consumer_owner": "external",
            }

        return self.reads.observe(observe, expected_generation=sync_result.generation)

    @operation_response("refresh_after_change")
    def refresh(
        self,
        task: str,
        changed_paths: Sequence[str | Path],
        *,
        limit: int = POST_CHANGE_DEFAULT_OPTIONS.limit,
        per_role: int = POST_CHANGE_DEFAULT_OPTIONS.per_role,
        token_budget: int = POST_CHANGE_DEFAULT_OPTIONS.token_budget,
    ) -> dict[str, object]:
        """Refresh only changed repository paths, then emit fresh repository task evidence.

        The external consumer owns the change and reports changed paths. Hashmarks
        owns only incremental repository evidence refresh and evidence regeneration.
        """
        if TYPE_CHECKING:
            self = cast("RepositoryChanges", self)
        normalized = _reported_change_paths(changed_paths)
        before = self.store.generation()
        started = time.perf_counter()
        sync_result = self.index.sync(normalized)
        refresh_ms = (time.perf_counter() - started) * 1000.0

        def observe(scope: ReadScope) -> dict[str, object]:
            packet = self.tasks.decision_packet(
                task,
                limit=limit,
                per_role=per_role,
                token_budget=token_budget,
            )
            return {
                "schema": operation_schema("refresh_after_change"),
                "changed_paths": list(normalized),
                "generation_before": before,
                "generation_after": scope.generation,
                "refresh_ms": refresh_ms,
                "sync": sync_result.as_dict(),
                "packet": packet,
                "scope": "changed-paths-only",
                "consumer_owner": "external",
            }

        return self.reads.observe(observe, expected_generation=sync_result.generation)
