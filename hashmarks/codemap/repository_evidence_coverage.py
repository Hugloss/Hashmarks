from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, cast

from hashmarks.client import RepositoryObservation
from hashmarks.observation import ObservationState
from hashmarks.operation_contract import operation_schema
from hashmarks.paths import normalize_relative_path

from .repository_evidence_binding_validation import validate_bindings_packet
from .repository_observation import packet_digest

if TYPE_CHECKING:
    from .repository_evidence_bindings import RepositoryBindings


@dataclass(frozen=True)
class _CoverageBindingPaths:
    binding_id: str
    evidence_paths: set[str]
    dependency_paths: set[str]


@dataclass
class _CoverageBindingChanges:
    direct_changed: set[str] = field(default_factory=set)
    member_only: set[str] = field(default_factory=set)
    member_added: set[str] = field(default_factory=set)
    member_removed: set[str] = field(default_factory=set)
    member_state_changed: set[str] = field(default_factory=set)
    locator_changed: set[str] = field(default_factory=set)

    def bound_to(self, bound_members: set[str]) -> "_CoverageBindingChanges":
        direct_changed = self.direct_changed & bound_members
        return _CoverageBindingChanges(
            direct_changed=direct_changed,
            member_only=(self.member_only & bound_members) - direct_changed,
            member_added=self.member_added & bound_members,
            member_removed=self.member_removed & bound_members,
            member_state_changed=self.member_state_changed & bound_members,
            locator_changed=self.locator_changed & bound_members,
        )

    def classified_paths(self) -> set[str]:
        return (
            self.direct_changed
            | self.member_only
            | self.member_added
            | self.member_removed
            | self.member_state_changed
            | self.locator_changed
        )


class RepositoryEvidenceCoverageMixin:
    """Classify repository change evidence against opaque evidence bindings."""

    @staticmethod
    def _binding_rows(packet: Mapping[str, object]) -> list[Mapping[str, object]]:
        rows = packet.get("bindings")
        return (
            [row for row in rows if isinstance(row, Mapping)]
            if isinstance(rows, list)
            else []
        )

    @classmethod
    def _coverage_bindings(
        cls, packet: Mapping[str, object]
    ) -> list[_CoverageBindingPaths]:
        return [
            _CoverageBindingPaths(
                str(binding.get("binding_id") or ""), *cls._binding_paths(binding)
            )
            for binding in cls._binding_rows(packet)
        ]

    @staticmethod
    def _coverage_binding_paths(
        bindings: Sequence[_CoverageBindingPaths],
    ) -> tuple[set[str], set[str]]:
        evidence_paths: set[str] = set()
        dependency_paths: set[str] = set()
        for binding in bindings:
            evidence_paths.update(binding.evidence_paths)
            dependency_paths.update(binding.dependency_paths)
        return evidence_paths, dependency_paths

    @staticmethod
    def _changed_binding_index(
        binding_delta: Mapping[str, object] | None,
    ) -> dict[str, Mapping[str, object]]:
        if not isinstance(binding_delta, Mapping):
            return {}
        bindings = binding_delta.get("bindings")
        changed = bindings.get("changed") if isinstance(bindings, Mapping) else None
        if not isinstance(changed, list):
            return {}
        return {
            str(row.get("binding_id")): row
            for row in changed
            if isinstance(row, Mapping) and row.get("binding_id")
        }

    @staticmethod
    def _binding_paths(
        binding: Mapping[str, object],
    ) -> tuple[set[str], set[str]]:
        evidence = binding.get("evidence")
        dependencies = binding.get("dependencies")
        evidence_paths = (
            {
                str(row.get("path") or "")
                for row in evidence
                if isinstance(row, Mapping) and row.get("path")
            }
            if isinstance(evidence, list)
            else set()
        )
        dependency_paths = (
            {
                str(row.get("path") or "")
                for row in dependencies
                if isinstance(row, Mapping) and row.get("path")
            }
            if isinstance(dependencies, list)
            else set()
        )
        return evidence_paths, dependency_paths

    @staticmethod
    def _member_binding_impact_reasons(
        detail: Mapping[str, object],
    ) -> set[str]:
        member = detail.get("member_evidence")
        member_changes = member.get("changes") if isinstance(member, Mapping) else None
        if not isinstance(member_changes, list):
            return set()
        reasons: set[str] = set()
        for change in member_changes:
            if not isinstance(change, Mapping):
                continue
            transition = str(change.get("state") or "changed")
            reasons.add(
                {
                    "removed": "bound-member-removed",
                    "added": "bound-member-added",
                    "state-changed": "bound-member-observation-state-changed",
                }.get(transition, "bound-member-changed")
            )
        return reasons

    @classmethod
    def _direct_binding_impact_reasons(
        cls,
        detail: Mapping[str, object],
    ) -> set[str]:
        reasons = cls._member_binding_impact_reasons(detail)
        direct = detail.get("direct_evidence")
        if isinstance(direct, Mapping) and direct.get("state") == "changed":
            direct_changes = direct.get("changes")
            scopes = (
                {
                    str(change.get("scope") or "lines")
                    for change in direct_changes
                    if isinstance(change, Mapping)
                }
                if isinstance(direct_changes, list)
                else {"lines"}
            )
            if "member" in scopes:
                reasons.add("bound-member-content-changed")
            if scopes & {"lines", "python-symbol-lines"}:
                reasons.add("bound-range-content-changed")

        locator = detail.get("locator_evidence")
        if isinstance(locator, Mapping) and locator.get("state") == "changed":
            reasons.add("bound-locator-changed")

        declared = detail.get("declared_dependencies")
        if isinstance(declared, Mapping) and declared.get("state") == "affected":
            reasons.add("declared-dependency-changed")

        definition = detail.get("definition")
        if isinstance(definition, Mapping) and definition.get("state") == "changed":
            reasons.add("binding-definition-changed")
        return reasons

    @staticmethod
    def _relationship_binding_impact_reasons(
        detail: Mapping[str, object],
    ) -> set[str]:
        relationships = detail.get("relationship_evidence")
        if not isinstance(relationships, Mapping):
            return set()

        reasons: set[str] = set()
        facts = relationships.get("facts")
        if isinstance(facts, Mapping) and facts.get("state") == "changed":
            reasons.add("relationship-evidence-changed")

        locators = relationships.get("locators")
        if isinstance(locators, Mapping) and locators.get("state") == "changed":
            reasons.add("relationship-locator-changed")

        observation = relationships.get("observation")
        if (
            isinstance(observation, Mapping)
            and observation.get("changed") is True
            and relationships.get("comparability")
            == "observation-configuration-changed"
        ):
            reasons.add("relationship-observation-config-changed")
        return reasons

    @classmethod
    def _binding_impact_reasons(
        cls,
        detail: Mapping[str, object],
    ) -> set[str]:
        return cls._direct_binding_impact_reasons(
            detail
        ) | cls._relationship_binding_impact_reasons(detail)

    @classmethod
    def _binding_impacts(
        cls,
        changed_paths: set[str],
        binding_delta: Mapping[str, object] | None,
        bindings: Sequence[_CoverageBindingPaths],
    ) -> list[dict[str, object]]:
        changed_bindings = cls._changed_binding_index(binding_delta)
        result: list[dict[str, object]] = []
        for binding in bindings:
            detail = changed_bindings.get(binding.binding_id)
            reasons = (
                cls._binding_impact_reasons(detail) if detail is not None else set()
            )
            if detail is None and changed_paths & binding.evidence_paths:
                reasons.add("bound-member-precision-unknown")
            if (
                changed_paths & binding.dependency_paths
                and "declared-dependency-changed" not in reasons
            ):
                reasons.add("declared-dependency-path-changed")
            if reasons:
                result.append(
                    {
                        "binding_id": binding.binding_id,
                        "reasons": sorted(reasons),
                    }
                )
        return sorted(result, key=lambda row: str(row["binding_id"]))

    @staticmethod
    def _change_set(
        changed_paths: Sequence[str] | None,
        change_set_complete: bool | None,
        repository_observation: RepositoryObservation | None,
    ) -> tuple[list[str], bool, dict[str, object]]:
        if repository_observation is not None:
            observed = sorted(
                {
                    normalize_relative_path(path, allow_root=False)
                    for path in repository_observation.dirty_paths
                }
            )
            supplied = (
                sorted(
                    {
                        normalize_relative_path(path, allow_root=False)
                        for path in changed_paths
                    }
                )
                if changed_paths is not None
                else observed
            )
            if supplied != observed:
                raise ValueError(
                    "changed_paths must match repository_observation.dirty_paths"
                )
            complete = bool(
                repository_observation.paths_complete
                and repository_observation.dirty_path_count == len(observed)
                and repository_observation.state is not ObservationState.UNKNOWN
            )
            if (
                change_set_complete is not None
                and bool(change_set_complete) != complete
            ):
                raise ValueError(
                    "change_set_complete conflicts with repository_observation"
                )
            return (
                observed,
                complete,
                {
                    "source": "repository-observer",
                    "state": repository_observation.state.value,
                    "generation": repository_observation.generation,
                    "paths_complete": repository_observation.paths_complete,
                    "dirty_path_count": repository_observation.dirty_path_count,
                    **(
                        {"reason": repository_observation.reason}
                        if repository_observation.reason
                        else {}
                    ),
                },
            )

        if changed_paths is None:
            raise ValueError(
                "changed_paths is required when repository_observation is not supplied"
            )
        changed = sorted(
            {normalize_relative_path(path, allow_root=False) for path in changed_paths}
        )
        complete = bool(change_set_complete)
        return (
            changed,
            complete,
            {
                "source": "caller-asserted",
                "paths_complete": complete,
            },
        )

    @staticmethod
    def _validated_binding_delta_ids(
        bindings: Mapping[str, object],
        field: str,
    ) -> set[str]:
        values = bindings.get(field)
        if not isinstance(values, list) or any(
            not isinstance(value, str) for value in values
        ):
            raise ValueError(f"binding_delta {field} must be a list of binding ids")
        if len(set(values)) != len(values):
            raise ValueError(f"binding_delta {field} contains duplicate binding id")
        return set(values)

    @staticmethod
    def _validated_changed_binding_ids(
        bindings: Mapping[str, object],
    ) -> set[str]:
        changed = bindings.get("changed")
        if not isinstance(changed, list) or any(
            not isinstance(row, Mapping) for row in changed
        ):
            raise ValueError("binding_delta changed must be a list of objects")
        changed_ids = [str(row.get("binding_id") or "") for row in changed]
        if any(not binding_id for binding_id in changed_ids) or len(
            set(changed_ids)
        ) != len(changed_ids):
            raise ValueError(
                "binding_delta changed contains duplicate or empty binding id"
            )
        return set(changed_ids)

    @classmethod
    def _validate_binding_delta_classifications(
        cls,
        binding_delta: Mapping[str, object],
    ) -> None:
        bindings = binding_delta.get("bindings")
        if not isinstance(bindings, Mapping):
            raise ValueError("binding_delta bindings must be an object")
        id_sets = {
            field: cls._validated_binding_delta_ids(bindings, field)
            for field in ("added", "removed", "preserved")
        }
        id_sets["changed"] = cls._validated_changed_binding_ids(bindings)
        classified_ids = [binding_id for ids in id_sets.values() for binding_id in ids]
        if len(classified_ids) != len(set(classified_ids)):
            raise ValueError("binding_delta binding classifications overlap")

    def _validate_coverage_binding_delta(
        self,
        binding_delta: Mapping[str, object],
        *,
        repository_identity: str,
        bindings_identity: object,
    ) -> None:
        if binding_delta.get("schema") != operation_schema(
            "evidence_comparison", "bindings"
        ):
            raise ValueError(
                "binding_delta must be a repository evidence binding delta"
            )
        delta_identity = binding_delta.get("delta_identity")
        expected_delta_identity = "sha256:" + packet_digest(
            operation_schema("evidence_comparison", "bindings"),
            {
                key: value
                for key, value in binding_delta.items()
                if key != "delta_identity"
            },
        )
        if delta_identity != expected_delta_identity:
            raise ValueError("binding_delta identity mismatch")
        delta_repository = binding_delta.get("repository")
        repository_rows = (
            (delta_repository.get("before"), delta_repository.get("after"))
            if isinstance(delta_repository, Mapping)
            else (None, None)
        )
        delta_repository_identities = tuple(
            str(row.get("repository_identity") or "")
            if isinstance(row, Mapping)
            else ""
            for row in repository_rows
        )
        if any(
            identity != repository_identity for identity in delta_repository_identities
        ):
            raise ValueError("binding_delta repository-mismatch")
        self._validate_binding_delta_classifications(binding_delta)
        identities = binding_delta.get("bindings_identity")
        after_identity = (
            identities.get("after") if isinstance(identities, Mapping) else None
        )
        if after_identity != bindings_identity:
            raise ValueError("binding_delta after identity must match bindings_packet")

    def _validate_coverage_packets(
        self,
        bindings_packet: Mapping[str, object],
        binding_delta: Mapping[str, object] | None,
        binding_delta_before: Mapping[str, object] | None,
    ) -> None:
        if TYPE_CHECKING:
            self = cast("RepositoryBindings", self)
        validate_bindings_packet(
            bindings_packet,
            name="bindings_packet",
        )
        identity = bindings_packet.get("bindings_identity")
        repository = bindings_packet.get("repository")
        repository_identity = (
            str(repository.get("repository_identity") or "")
            if isinstance(repository, Mapping)
            else ""
        )
        if repository_identity != self.reads.repository_identity():
            raise ValueError("bindings_packet repository-mismatch")
        if binding_delta is not None:
            self._validate_coverage_binding_delta(
                binding_delta,
                repository_identity=repository_identity,
                bindings_identity=identity,
            )
            if binding_delta_before is None:
                raise ValueError(
                    "binding_delta_before is required to authenticate binding_delta"
                )
            replayed_delta = self.delta(
                binding_delta_before,
                bindings_packet,
            )
            if replayed_delta["delta_identity"] != binding_delta.get("delta_identity"):
                raise ValueError("binding_delta semantic replay mismatch")

    @staticmethod
    def _delta_evidence_paths(
        binding: Mapping[str, object],
        field_name: str,
    ) -> set[str]:
        evidence = binding.get(field_name)
        changes = evidence.get("changes") if isinstance(evidence, Mapping) else None
        if not isinstance(changes, list):
            return set()
        result: set[str] = set()
        for change in changes:
            if not isinstance(change, Mapping):
                continue
            locator = change.get("evidence")
            if isinstance(locator, list) and locator:
                result.add(str(locator[0]))
        return result

    @classmethod
    def _coverage_binding_changes(
        cls,
        binding_delta: Mapping[str, object] | None,
    ) -> _CoverageBindingChanges:
        changes = _CoverageBindingChanges()
        for binding in cls._changed_binding_index(binding_delta).values():
            changes.direct_changed.update(
                cls._delta_evidence_paths(binding, "direct_evidence")
            )
            changes.locator_changed.update(
                cls._delta_evidence_paths(binding, "locator_evidence")
            )

            member = binding.get("member_evidence")
            member_changes = (
                member.get("changes") if isinstance(member, Mapping) else None
            )
            if not isinstance(member_changes, list):
                continue
            for change in member_changes:
                if not isinstance(change, Mapping):
                    continue
                locator = change.get("evidence")
                if not isinstance(locator, list) or not locator:
                    continue
                path = str(locator[0])
                target = {
                    "added": changes.member_added,
                    "removed": changes.member_removed,
                    "state-changed": changes.member_state_changed,
                }.get(str(change.get("state") or "changed"), changes.member_only)
                target.add(path)
        return changes

    @classmethod
    def _coverage_classification(
        cls,
        changed_set: set[str],
        *,
        complete: bool,
        binding_delta: Mapping[str, object] | None,
        evidence_paths: set[str],
        dependency_paths: set[str],
    ) -> dict[str, object]:
        bound_members = changed_set & evidence_paths
        declared_dependencies_changed = (changed_set & dependency_paths) - bound_members
        outside = changed_set - evidence_paths - dependency_paths
        changes = cls._coverage_binding_changes(binding_delta).bound_to(bound_members)
        precision_unknown = bound_members - changes.classified_paths()
        return {
            "changed_inside_bound_evidence": sorted(changes.direct_changed),
            "changed_elsewhere_in_bound_member": sorted(changes.member_only),
            "bound_members_added": sorted(changes.member_added),
            "bound_members_removed": sorted(changes.member_removed),
            "bound_member_observation_state_changed": sorted(
                changes.member_state_changed
            ),
            "bound_locator_changed": sorted(changes.locator_changed),
            "bound_member_precision_unknown": sorted(precision_unknown),
            "declared_dependencies_changed": sorted(declared_dependencies_changed),
            "outside_declared_bindings": sorted(outside) if complete else [],
            "outside_declared_bindings_candidates": (
                sorted(outside) if not complete else []
            ),
        }

    def coverage(
        self,
        bindings_packet: Mapping[str, object],
        *,
        changed_paths: Sequence[str] | None = None,
        change_set_complete: bool | None = None,
        repository_observation: RepositoryObservation | None = None,
        binding_delta: Mapping[str, object] | None = None,
        binding_delta_before: Mapping[str, object] | None = None,
    ) -> dict[str, object]:
        """Classify changes while preserving change-set authority and precision."""
        if TYPE_CHECKING:
            self = cast("RepositoryBindings", self)
        self._validate_coverage_packets(
            bindings_packet,
            binding_delta,
            binding_delta_before,
        )
        changed, complete, change_set = self._change_set(
            changed_paths, change_set_complete, repository_observation
        )
        changed_set = set(changed)
        bindings = self._coverage_bindings(bindings_packet)
        evidence_paths, dependency_paths = self._coverage_binding_paths(bindings)
        classification = self._coverage_classification(
            changed_set,
            complete=complete,
            binding_delta=binding_delta,
            evidence_paths=evidence_paths,
            dependency_paths=dependency_paths,
        )
        payload: dict[str, object] = {
            "schema": operation_schema("repository_evidence", "coverage"),
            "changed_paths": changed,
            "change_set": change_set,
            "classification": classification,
            "binding_impacts": self._binding_impacts(
                changed_set, binding_delta, bindings
            ),
            "precision": {
                "bound_range": "known" if binding_delta is not None else "unknown",
                "reason": (
                    "binding-delta-supplied"
                    if binding_delta is not None
                    else "path-change-set-cannot-prove-range-impact"
                ),
            },
            "coverage": {
                "state": "complete" if complete else "incomplete",
                "outside_classification": "known" if complete else "unknown",
                "source": str(change_set["source"]),
                "reason": (
                    "complete-change-set"
                    if complete
                    else "change-set-completeness-not-proven"
                ),
            },
            "authority": "repository-intelligence-only",
            "execution_effect": "none",
        }
        payload["coverage_identity"] = "sha256:" + packet_digest(
            operation_schema("repository_evidence", "coverage"), payload
        )
        return payload
