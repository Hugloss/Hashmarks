"""Hashmarks: freshness-bound repository intelligence.

The top-level API intentionally exposes only repository/content identity and
repository-intelligence primitives. Agent workflow, execution, result caching,
and certification belong to external consumers and execution systems.
"""

from typing import TYPE_CHECKING, Any

from ._version import __version__
from .digest import Digest, hash_bytes, hash_file
from .graph import IdentityCycleError, IdentityGraph
from .inputs import InputManifest, resolve_inputs
from .observation import (
    ChangeSnapshot,
    ChangeTracker,
    ObservationState,
    UnstableObservationError,
)
from .snapshot import (
    DirectoryObservation,
    InputCounts,
    InputMember,
    InputObservation,
    Snapshot,
    SnapshotDiff,
)
from .specs import (
    Directory,
    File,
    Glob,
    InputSpec,
    InputValue,
    patterns_from_inputs,
    validate_input_values,
)

if TYPE_CHECKING:
    from .canonical_json import (
        canonical_packet_bytes as canonical_packet_bytes,
    )
    from .canonical_json import (
        canonical_packet_json as canonical_packet_json,
    )
    from .client import RepositoryIdentityMode as RepositoryIdentityMode
    from .codemap import (
        CodeMap as CodeMap,
    )
    from .codemap import (
        RepositoryDeclarationProvider as RepositoryDeclarationProvider,
    )
    from .codemap import (
        RepositoryDeclarationProviderContext as RepositoryDeclarationProviderContext,
    )
    from .codemap import (
        RepositoryDeclarationProviderError as RepositoryDeclarationProviderError,
    )
    from .codemap import (
        RepositoryDeclarationProviderResult as RepositoryDeclarationProviderResult,
    )
    from .codemap.dependency_resolution_query import (
        dependency_package_query_identity as dependency_package_query_identity,
    )
    from .consumer_conformance import (
        NativeVerificationMember as NativeVerificationMember,
    )
    from .consumer_conformance import (
        NativeVerificationSelectionProjection as NativeVerificationSelectionProjection,
    )
    from .consumer_conformance import (
        validate_native_consumer_bundle as validate_native_consumer_bundle,
    )
    from .contents_identity import TreeIdentity as TreeIdentity
    from .contents_identity import tree_identity as tree_identity
    from .identity import RepositoryIdentity as RepositoryIdentity
    from .locality_projection import LocalityEvidence as LocalityEvidence
    from .locality_projection import locality_evidence as locality_evidence
    from .navigation_overlap_evidence import (
        OVERLAP_EVIDENCE_FAMILIES as OVERLAP_EVIDENCE_FAMILIES,
    )
    from .navigation_overlap_evidence import (
        NavigationOverlapEvidencePage as NavigationOverlapEvidencePage,
    )
    from .navigation_overlap_evidence import (
        overlap_evidence_page as overlap_evidence_page,
    )
    from .navigation_overlap_evidence import (
        overlap_evidence_pages as overlap_evidence_pages,
    )
    from .navigation_target_projection import (
        NavigationTargetEvidence as NavigationTargetEvidence,
    )
    from .navigation_target_projection import (
        navigation_target_evidence as navigation_target_evidence,
    )
    from .producer_identity import (
        native_producer_implementation_identity as native_producer_implementation_identity,
    )
    from .producer_identity import (
        producer_identity_matches as producer_identity_matches,
    )
    from .repository_intelligence_validation import (
        validate_repository_intelligence_evidence as validate_repository_intelligence_evidence,
    )

__all__ = [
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
]


def __getattr__(name: str) -> object:
    """Lazily expose component APIs without loading unrelated engines eagerly."""
    if name in {
        "CodeMap",
        "RepositoryIdentity",
        "RepositoryIdentityMode",
        "dependency_package_query_identity",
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
    }:
        from importlib import import_module

        owner = {
            "CodeMap": ".codemap",
            "RepositoryIdentity": ".identity",
            "RepositoryIdentityMode": ".client",
            "dependency_package_query_identity": ".codemap.dependency_resolution_query",
            "NavigationOverlapEvidencePage": ".navigation_overlap_evidence",
            "OVERLAP_EVIDENCE_FAMILIES": ".navigation_overlap_evidence",
            "overlap_evidence_page": ".navigation_overlap_evidence",
            "overlap_evidence_pages": ".navigation_overlap_evidence",
            "NavigationTargetEvidence": ".navigation_target_projection",
            "navigation_target_evidence": ".navigation_target_projection",
            "LocalityEvidence": ".locality_projection",
            "locality_evidence": ".locality_projection",
            "TreeIdentity": ".contents_identity",
            "tree_identity": ".contents_identity",
            "canonical_packet_json": ".canonical_json",
            "canonical_packet_bytes": ".canonical_json",
            "producer_identity_matches": ".producer_identity",
        }[name]
        return getattr(import_module(owner, __name__), name)
    if name == "native_producer_implementation_identity":
        from .producer_identity import native_producer_implementation_identity

        return native_producer_implementation_identity
    if name == "validate_native_consumer_bundle":
        from .consumer_conformance import validate_native_consumer_bundle

        return validate_native_consumer_bundle
    if name in {"NativeVerificationMember", "NativeVerificationSelectionProjection"}:
        from .consumer_conformance import (
            NativeVerificationMember,
            NativeVerificationSelectionProjection,
        )

        return {
            "NativeVerificationMember": NativeVerificationMember,
            "NativeVerificationSelectionProjection": NativeVerificationSelectionProjection,
        }[name]
    if name == "validate_repository_intelligence_evidence":
        from .repository_intelligence_validation import (
            validate_repository_intelligence_evidence,
        )

        return validate_repository_intelligence_evidence
    if name in {
        "RepositoryDeclarationProvider",
        "RepositoryDeclarationProviderContext",
        "RepositoryDeclarationProviderError",
        "RepositoryDeclarationProviderResult",
    }:
        from .codemap import (
            RepositoryDeclarationProvider,
            RepositoryDeclarationProviderContext,
            RepositoryDeclarationProviderError,
            RepositoryDeclarationProviderResult,
        )

        return {
            "RepositoryDeclarationProvider": RepositoryDeclarationProvider,
            "RepositoryDeclarationProviderContext": RepositoryDeclarationProviderContext,
            "RepositoryDeclarationProviderError": RepositoryDeclarationProviderError,
            "RepositoryDeclarationProviderResult": RepositoryDeclarationProviderResult,
        }[name]
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
