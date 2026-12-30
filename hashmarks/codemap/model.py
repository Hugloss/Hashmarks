from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, Literal, NotRequired, TypedDict

from hashmarks.operation_contract import operation_response, operation_schema
from hashmarks.records import CODEMAP_SCHEMA, EvidenceVisibility

PYTHON_SIGNATURE_PREVIEW_BYTES = 512
PYTHON_PARSER = "hashmarks.python-ast.v29"
_OCCURRENCE_MARKER = "@L"


class SignatureDisclosure(TypedDict):
    signature: str | None
    signature_preview: NotRequired[str]
    signature_truncated: NotRequired[bool]


def symbol_occurrence_parts(key: str) -> tuple[str, str | None]:
    qualname, marker, location = key.partition(_OCCURRENCE_MARKER)
    return qualname, location if marker else None


def allocate_symbol_occurrence(used: set[str], qualname: str, start_line: int) -> str:
    """Allocate the persisted source occurrence key within one member."""
    candidate = qualname
    if candidate in used:
        base = f"{qualname}{_OCCURRENCE_MARKER}{start_line}"
        candidate = base
        ordinal = 2
        while candidate in used:
            candidate = f"{base}-{ordinal}"
            ordinal += 1
    used.add(candidate)
    return candidate


class ContextDisclosure(str, Enum):
    ORIENT = "orient"
    OUTLINE = "outline"
    EVIDENCE = "evidence"
    SOURCE = "source"

    @property
    def next(self) -> ContextDisclosure | None:
        order = (self.ORIENT, self.OUTLINE, self.EVIDENCE, self.SOURCE)
        index = order.index(self)
        return None if index + 1 == len(order) else order[index + 1]


@dataclass(frozen=True)
class SearchHit:
    path: str
    score: float
    kind: str
    name: str | None = None
    qualname: str | None = None
    signature: str | None = None
    start_line: int | None = None
    end_line: int | None = None
    evidence_visibility: EvidenceVisibility = EvidenceVisibility.SOURCE

    def as_dict(self) -> dict[str, Any]:
        return {
            "path": self.path,
            "score": round(self.score, 3),
            "kind": self.kind,
            "name": self.name,
            "qualname": self.qualname,
            "signature": self.signature,
            "lines": None
            if self.start_line is None
            else [self.start_line, self.end_line],
            "evidence_visibility": self.evidence_visibility.value,
        }


@dataclass(frozen=True)
class SyncResult:
    generation: int
    discovered: int
    indexed: int
    reused_artifacts: int
    parsed_artifacts: int
    removed: int
    skipped: int
    parse_errors: int
    seconds: float
    workspace_fingerprint: str
    identity_generation: int | None = None
    derived_surfaces_changed: int = 0
    derived_surfaces_preserved: int = 0
    semantic_invalidation_shields: int = 0
    base_snapshot_reused: int = 0
    base_identity: str | None = None
    # None means the overlay was not proven (failed observation or skipped);
    # only a proven observation reports a count, including a proven zero.
    overlay_paths: int | None = None
    warnings: tuple[str, ...] = ()
    preflight: dict[str, Any] = field(default_factory=dict)
    economics: dict[str, Any] = field(default_factory=dict)
    build_state: str = "COMPLETE"

    @property
    def overlay_observation(self) -> Literal["observed", "unknown", "skipped"]:
        """Status is attempted only when the sync obtained a Git base."""
        if self.overlay_paths is not None:
            return "observed"
        return "unknown" if self.base_identity is not None else "skipped"

    def as_dict(self) -> dict[str, Any]:
        return {
            "schema": CODEMAP_SCHEMA,
            "generation": self.generation,
            "discovered": self.discovered,
            "indexed": self.indexed,
            "reused_artifacts": self.reused_artifacts,
            "parsed_artifacts": self.parsed_artifacts,
            "removed": self.removed,
            "skipped": self.skipped,
            "parse_errors": self.parse_errors,
            "seconds": self.seconds,
            "workspace_fingerprint": self.workspace_fingerprint,
            "identity_generation": self.identity_generation,
            "derived_surfaces_changed": self.derived_surfaces_changed,
            "derived_surfaces_preserved": self.derived_surfaces_preserved,
            "semantic_invalidation_shields": self.semantic_invalidation_shields,
            "base_snapshot_reused": self.base_snapshot_reused,
            "base_identity": self.base_identity,
            "overlay_paths": self.overlay_paths,
            "overlay_observation": self.overlay_observation,
            "warnings": list(self.warnings),
            "preflight": dict(self.preflight),
            "economics": dict(self.economics),
            "build_state": self.build_state,
        }


@dataclass(frozen=True)
class ContextItem:
    path: str
    representation: str
    content: str
    estimated_tokens: int
    symbol: str | None = None
    reason: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "path": self.path,
            "representation": self.representation,
            "content": self.content,
            "estimated_tokens": self.estimated_tokens,
            "symbol": self.symbol,
            "reason": self.reason,
        }


@dataclass(frozen=True)
class ContextPack:
    query: str
    budget: int
    estimated_tokens: int
    confidence: str
    abstained: bool
    generation: int
    identity_generation: int | None
    stale: bool | None
    disclosure: ContextDisclosure = ContextDisclosure.SOURCE
    cache_hit: bool = False
    shared_flight: bool = False
    context_action_hash: str | None = None
    context_result_digest: str | None = None
    items: tuple[ContextItem, ...] = field(default_factory=tuple)
    warnings: tuple[str, ...] = field(default_factory=tuple)

    @operation_response("context")
    def as_dict(self) -> dict[str, Any]:
        return {
            "schema": operation_schema("context"),
            "query": self.query,
            "budget": self.budget,
            "disclosure": self.disclosure.value,
            "next_disclosure": None
            if self.disclosure.next is None
            else self.disclosure.next.value,
            "cache": {
                "hit": self.cache_hit,
                "shared_flight": self.shared_flight,
                "action_hash": self.context_action_hash,
                "result_digest": self.context_result_digest,
            },
            "estimated_tokens": self.estimated_tokens,
            "confidence": self.confidence,
            "abstained": self.abstained,
            "generation": self.generation,
            "identity_generation": self.identity_generation,
            "stale": self.stale,
            "items": [item.as_dict() for item in self.items],
            "warnings": list(self.warnings),
        }


@dataclass(frozen=True)
class _DiscoveredFile:
    rel: str
    path: Path
    language: str
    visibility: EvidenceVisibility
    size: int


@dataclass
class _SyncIndexState:
    indexed: int = 0
    reused: int = 0
    parsed: int = 0
    skipped: int = 0
    parse_errors: int = 0
    persisted_file_writes: int = 0
    digest_batches: int = 0
    failed_digest_batches: int = 0
    digest_fallback_files: int = 0
    digest_seconds: float = 0.0
    reuse_row_seconds: float = 0.0
    reconciliation_seconds: float = 0.0
    reconciliation_work_seconds: dict[str, float] = field(default_factory=dict)
    derived_changed: int = 0
    derived_preserved: int = 0
    semantic_shields: int = 0
    base_snapshot_reused: int = 0
    changed: bool = False
    present: set[str] = field(default_factory=set)


@dataclass(frozen=True)
class _SyncBaseSnapshot:
    identity: str | None
    overlay_paths: set[str] | None
    payload: dict[str, object] | None

    def matches(self, item: _DiscoveredFile, digest: str, artifact_key: str) -> bool:
        """Git may nominate a path, but current bytes and parser identity qualify it."""
        if (
            self.payload is None
            or self.overlay_paths is None
            or item.rel in self.overlay_paths
        ):
            return False
        entries = self.payload.get("files")
        entry = entries.get(item.rel) if isinstance(entries, dict) else None
        return (
            isinstance(entry, dict)
            and entry.get("file_digest") == digest
            and entry.get("artifact_key") == artifact_key
            and entry.get("language") == item.language
            and entry.get("evidence_visibility") == item.visibility.value
        )
