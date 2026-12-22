from __future__ import annotations

import hashmarks

EXPECTED_PUBLIC = {
    "__version__",
    "CodeMap",
    "NavigationOverlapEvidencePage",
    "OVERLAP_EVIDENCE_FAMILIES",
    "overlap_evidence_page",
    "overlap_evidence_pages",
    "NavigationTargetEvidence",
    "navigation_target_evidence",
    "LocalityEvidence",
    "locality_evidence",
    "TreeIdentity",
    "tree_identity",
    "canonical_packet_json",
    "canonical_packet_bytes",
    "producer_identity_matches",
    "Digest",
    "RepositoryIdentity",
    "RepositoryIdentityMode",
    "RepositoryDeclarationProvider",
    "RepositoryDeclarationProviderContext",
    "RepositoryDeclarationProviderError",
    "RepositoryDeclarationProviderResult",
    "IdentityCycleError",
    "IdentityGraph",
    "InputManifest",
    "InputObservation",
    "DirectoryObservation",
    "InputMember",
    "InputCounts",
    "InputSpec",
    "InputValue",
    "File",
    "Directory",
    "Glob",
    "Snapshot",
    "SnapshotDiff",
    "ChangeSnapshot",
    "ChangeTracker",
    "ObservationState",
    "UnstableObservationError",
    "hash_bytes",
    "hash_file",
    "resolve_inputs",
    "patterns_from_inputs",
    "validate_input_values",
    "native_producer_implementation_identity",
    "validate_native_consumer_bundle",
    "NativeVerificationMember",
    "NativeVerificationSelectionProjection",
    "validate_repository_intelligence_evidence",
    "dependency_package_query_identity",
}

REMOVED_BOUNDARY_DEBT = {
    "ActionCache",
    "ActionResult",
    "AgentWorkSession",
    "ExecutionCache",
    "PassPromotion",
    "StepIdentity",
    "WorkUnit",
}


def test_top_level_public_api_is_explicit_and_small() -> None:
    assert set(hashmarks.__all__) == EXPECTED_PUBLIC
    for name in EXPECTED_PUBLIC:
        assert getattr(hashmarks, name) is not None


def test_unpublished_boundary_debt_is_not_exported() -> None:
    assert not (set(hashmarks.__all__) & REMOVED_BOUNDARY_DEBT)
    for name in REMOVED_BOUNDARY_DEBT:
        assert not hasattr(hashmarks, name)
