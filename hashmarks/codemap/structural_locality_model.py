"""Structural-locality packet values and their existing serialization identity."""

from __future__ import annotations

import ast
import hashlib
import json
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, NotRequired

from hashmarks import python_ast_cache
from hashmarks.freshness import CONTINUITY_EVIDENCE_NEEDED, freshness_state
from hashmarks.operation_contract import operation_schema
from hashmarks.paths import is_canonical_member_path, normalize_relative_path
from hashmarks.records import qualified_symbol_span

from .model import SignatureDisclosure
from .parsers import parser_configuration_identity

if TYPE_CHECKING:
    from .model import SyncResult
    from .providers import SourceRangeProvider

LOCALITY_SCHEMA = operation_schema("structural_locality")
LOCALITY_DELTA_SCHEMA = operation_schema("structural_locality_delta")
UNAVAILABLE_LOCALITY_TARGET = (
    "Target symbol not found or access denied. "
    "Check the workspace and visible path::qualname with find."
)
DEFAULT_CALL_LIMIT = 64
DEFAULT_REF_LIMIT = 256
VERIFICATION_MAX_DEPTH = 3
EXPLICIT_SYNC_REASON = "generation-bound-full-sync"


def locality_freshness(
    status: tuple[int, int | None, bool | None, str | None],
    sync: SyncResult | None,
) -> dict[str, object]:
    """Qualify the synchronization cut without certifying later live continuity."""
    generation, identity_generation, stale, gap = status
    payload: dict[str, object] = {
        "generation": generation,
        "identity_generation": identity_generation,
        "stale": stale,
        "basis": "explicit-sync" if sync is not None else "observer-status",
        "state": freshness_state(stale),
    }
    if stale is True:
        payload["reason"] = "continuity-reported-change"
    elif sync is not None:
        if sync.skipped:
            payload.update(
                state="unknown",
                reason="explicit-sync-skipped-inputs",
                evidence_needed="full CodeMap sync with no skipped inputs",
            )
        elif sync.generation != generation:
            payload.update(
                state="unknown",
                reason="explicit-sync-generation-changed",
                evidence_needed="full CodeMap sync bound to the measured generation",
            )
        else:
            payload.update(state="current", reason=EXPLICIT_SYNC_REASON)
    elif stale is None:
        payload.update(
            reason=gap or "filesystem-continuity-unproven",
            evidence_needed=CONTINUITY_EVIDENCE_NEEDED,
        )
    return payload


@dataclass(frozen=True)
class NamedSymbolCandidateEvidence:
    rows: list[dict[str, object]]
    complete: bool


class LocalityNodeFacts(SignatureDisclosure):
    path: str
    qualname: str
    name: str
    kind: str
    lines: list[int]
    navigation_depth: int
    file_digest: str
    forwarding_only: bool | None
    forwarding_provider: str
    exact_callers: list[dict[str, object]]
    exact_caller_count: int
    caller_reference_bound_complete: bool
    caller_reference_incomplete_reasons: NotRequired[list[str]]
    unresolved_caller_candidates: list[dict[str, object]]


class LocalityNode(LocalityNodeFacts):
    symbol_id: str
    symbol_source_identity: str
    symbol_evidence_identity: str


@dataclass(frozen=True)
class LocalityVerification:
    impact: frozenset[str]
    callers: frozenset[str]

    @staticmethod
    def members(paths: Iterable[str]) -> frozenset[str]:
        """Only issue verifier paths that address the indexed member unchanged."""
        return frozenset(path for path in paths if is_canonical_member_path(path))

    def paths(self) -> list[str]:
        return sorted(self.impact | self.callers)

    def reasons(self, paths: Sequence[str]) -> list[list[str]]:
        """One reason list per returned path, retaining both independent witnesses."""
        return [
            (["file-impact"] if path in self.impact else [])
            + (["exact-caller"] if path in self.callers else [])
            for path in paths
        ]


def locality_symbol_id(row: Mapping[str, object]) -> str:
    return f"{row['path']}::{row['qualname']}"


def body_without_docstring(
    node: ast.FunctionDef | ast.AsyncFunctionDef,
) -> list[ast.stmt]:
    start = 1 if ast.get_docstring(node, clean=False) is not None else 0
    return node.body[start:]


def locality_coordinate(value: object) -> int:
    """Coerce an indexed coordinate without supplying a missing position."""
    if not isinstance(value, (int, str, float, bytes, bytearray)):
        raise TypeError("structural source coordinates must be numeric")
    return int(value)


def locality_identity(payload: Mapping[str, object]) -> str:
    encoded = json.dumps(
        payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")
    return "sha256:" + hashlib.sha256(encoded).hexdigest()


def locality_parser_provenance(provider: SourceRangeProvider) -> dict[str, str]:
    """Report the same parser configuration that qualifies durable index rows."""
    return {
        "python_grammar": python_ast_cache.python_ast_signature(),
        "parser_configuration_identity": parser_configuration_identity(provider),
    }


def locality_measurement_identity(
    bounds: Mapping[str, object], parser_provenance: Mapping[str, str]
) -> str:
    """Qualify existing measurement bounds with their canonical parser owners."""
    return locality_identity({"bounds": bounds, "parser_provenance": parser_provenance})


@dataclass(frozen=True, slots=True)
class LocalityCandidateSearch:
    """Name-search bounds and an optional independent binding limitation."""

    truncated: bool = False
    receiver_unresolved: bool = False
    binding_limitation: str | None = None

    @property
    def complete(self) -> bool:
        return not (self.truncated or self.receiver_unresolved)

    def contract(self) -> dict[str, object]:
        return {
            "completeness": "complete" if self.complete else "incomplete",
            "truncation": "truncated" if self.truncated else "complete",
            "negative_evidence_admissible": self.complete,
            "uniqueness_admissible": self.complete,
        }


LocalityCallTarget = tuple[
    dict[str, object] | None, list[str], bool, LocalityCandidateSearch
]
CallTargetResolver = Callable[[Mapping[str, object]], LocalityCallTarget]


def plain_call_target(
    binding: tuple[dict[str, object] | None, list[str], bool, str | None],
    *,
    complete: bool,
) -> LocalityCallTarget:
    resolved, ids, unresolved, limitation = binding
    if resolved is not None:
        return resolved, ids, False, LocalityCandidateSearch()
    search = LocalityCandidateSearch(
        truncated=not complete, binding_limitation=limitation
    )
    return None, ids, unresolved or search.truncated, search


def locality_edge_record(
    source_symbol_id: str,
    edge: Mapping[str, object],
    resolved: Mapping[str, object] | None,
    candidates: list[str],
    *,
    search: LocalityCandidateSearch,
) -> dict[str, object]:
    return {
        "source_symbol_id": source_symbol_id,
        "path": str(edge.get("path") or ""),
        "line": edge.get("line"),
        "target_text": str(edge.get("target") or ""),
        "confidence": str(edge.get("confidence") or ""),
        "resolved_symbol_id": None
        if resolved is None
        else locality_symbol_id(resolved),
        "candidate_symbol_ids": candidates,
        "candidate_search": search.contract(),
        **(
            {"binding_limitation": search.binding_limitation}
            if search.binding_limitation
            else {}
        ),
    }


def locality_node_span(row: Mapping[str, object]) -> tuple[int, int] | None:
    lines = row.get("lines")
    if not isinstance(lines, (list, tuple)) or len(lines) != 2:
        return None
    return qualified_symbol_span(lines[0], lines[1])


def union_line_count(rows: Sequence[Mapping[str, object]]) -> int:
    by_path: dict[str, list[tuple[int, int]]] = {}
    for row in rows:
        span = locality_node_span(row)
        if span is None:
            raise ValueError("invalid locality declaration span")
        by_path.setdefault(str(row["path"]), []).append(span)
    total = 0
    for spans in by_path.values():
        current_start: int | None = None
        current_end: int | None = None
        for start, end in sorted(spans):
            if current_start is None:
                current_start, current_end = start, end
                continue
            assert current_end is not None
            if start <= current_end + 1:
                current_end = max(current_end, end)
                continue
            total += current_end - current_start + 1
            current_start, current_end = start, end
        if current_start is not None and current_end is not None:
            total += current_end - current_start + 1
    return total


def locality_dimensions(
    ordered_nodes: Sequence[LocalityNode],
    target_node: LocalityNode,
    *,
    unresolved_calls: Sequence[Mapping[str, object]],
    external_count: int,
    verifier_count: int,
) -> dict[str, int]:
    """Project the same per-target measurements for detail and profile views."""
    return {
        "symbol_count": len(ordered_nodes),
        "file_count": len({str(row["path"]) for row in ordered_nodes}),
        "max_navigation_depth": max(
            (row["navigation_depth"] for row in ordered_nodes), default=0
        ),
        "forwarding_only_symbol_count": sum(
            1 for row in ordered_nodes if row["forwarding_only"] is True
        ),
        "forwarding_unknown_symbol_count": sum(
            1 for row in ordered_nodes if row["forwarding_only"] is None
        ),
        "context_lines": union_line_count(ordered_nodes),
        "verifier_file_count": verifier_count,
        "cross_file_symbol_count": sum(
            1 for row in ordered_nodes if str(row["path"]) != str(target_node["path"])
        ),
        # Locality retains traversal limits alongside unresolved call sites.
        "unresolved_call_count": sum("reason" not in row for row in unresolved_calls),
        "external_or_unindexed_call_count": external_count,
        "target_exact_caller_count": target_node["exact_caller_count"],
    }


def locality_target_parts(target: str) -> tuple[str, str]:
    """Require an exact selector before and after path normalization."""
    if "::" not in target:
        raise ValueError("structural locality requires an exact path::qualname target")
    raw_path, qualname = target.split("::", 1)
    path = normalize_relative_path(raw_path, allow_root=False)
    if (
        raw_path != raw_path.strip()
        or path != path.strip()
        or qualname != qualname.strip()
    ):
        raise ValueError(
            "navigation target components cannot have surrounding whitespace"
        )
    if not qualname:
        raise ValueError("target path and qualname must be non-empty")
    return path, qualname
