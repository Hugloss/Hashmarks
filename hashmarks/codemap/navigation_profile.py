"""Bounded, one-hop measurements over one synchronized CodeMap generation."""

from __future__ import annotations

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from heapq import nsmallest
from typing import TYPE_CHECKING, cast

from hashmarks._version import __version__
from hashmarks.operation_contract import operation_schema
from hashmarks.paths import normalize_relative_path
from hashmarks.producer_identity import native_producer_implementation_identity

from .model import EvidenceVisibility
from .providers import ECMASCRIPT_GRAMMARS
from .structural_locality_model import (
    DEFAULT_CALL_LIMIT,
    DEFAULT_REF_LIMIT,
    VERIFICATION_MAX_DEPTH,
    LocalityNode,
    LocalityReadReuse,
    locality_dimensions,
    locality_identity,
    locality_target_parts,
    union_line_count,
)

if TYPE_CHECKING:
    from .structural_locality import RepositoryStructure

MAX_NAVIGATION_TARGETS = 16
_DEFAULT_LIMIT = 5
_VERIFIER_PREVIEW = 3


@dataclass(frozen=True)
class _Selection:
    targets: tuple[str, ...]
    prefix: str
    limit: int

    def choose(self, structure: RepositoryStructure) -> tuple[int, tuple[str, ...]]:
        if self.targets:
            return len(self.targets), self.targets
        eligible, rows = structure.store.navigation_targets(
            self.prefix, limit=self.limit
        )
        return eligible, tuple(f"{path}::{name}" for path, name in rows)


def _selection(
    targets: Sequence[str] | None, path: str | None, limit: int | None
) -> _Selection:
    if targets is None:
        count = _DEFAULT_LIMIT if limit is None else limit
        if type(count) is not int or not 1 <= count <= MAX_NAVIGATION_TARGETS:
            raise ValueError(f"limit must be between 1 and {MAX_NAVIGATION_TARGETS}")
        if path is not None and (not isinstance(path, str) or not path.strip()):
            raise ValueError("path must be a non-empty repository-relative path")
        return _Selection((), normalize_relative_path(path or "."), count)
    if path is not None or limit is not None:
        raise ValueError("explicit targets cannot be combined with path or limit")
    if (
        isinstance(targets, (str, bytes))
        or not 1 <= len(targets) <= MAX_NAVIGATION_TARGETS
    ):
        raise ValueError(f"provide 1 to {MAX_NAVIGATION_TARGETS} exact targets")
    if not all(isinstance(item, str) for item in targets):
        raise ValueError("targets must be path::qualname strings")
    canonical = tuple(
        "::".join(locality_target_parts(item, strict=True)) for item in targets
    )
    if len(set(canonical)) != len(canonical):
        raise ValueError("duplicate navigation target")
    return _Selection(canonical, "", len(canonical))


def _capabilities(language: str, admitted: int) -> dict[str, str]:
    """Describe the indexed edge kinds, independent of observed hit counts."""
    if not admitted:
        return {
            "declarations": "unavailable",
            "calls": "unavailable",
            "references": "unknown",
            "verifiers": "unknown",
        }
    if language == "python":
        return {
            "declarations": "indexed",
            "calls": "bounded-static",
            "references": "bounded-static",
            "verifiers": "bounded-impact-and-callers",
        }
    return {
        "declarations": "indexed",
        "calls": "unavailable",
        "references": "module-imports"
        if language in ECMASCRIPT_GRAMMARS
        else "unknown",
        "verifiers": "bounded-file-impact",
    }


def _scope(structure: RepositoryStructure, selection: _Selection) -> dict[str, object]:
    paths = tuple(sorted({target.split("::", 1)[0] for target in selection.targets}))
    inventory = structure.store.navigation_inventory(selection.prefix, paths)
    admitted: Counter[str] = Counter()
    excluded: Counter[str] = Counter()
    skipped: Counter[str] = Counter()
    for language, state, count in inventory:
        if state == "indexed":
            admitted[language] = count
        else:
            excluded[state] += count
            if language and state != "no-indexed-declarations":
                skipped[language] += count
    status = "observed" if inventory else "no-indexed-files"
    if not inventory and selection.prefix:
        decision = structure.files.decide(selection.prefix)
        if decision.evidence_visibility is EvidenceVisibility.DENY:
            status = "policy-denied"
    return {
        "status": status,
        "indexed_files": admitted.total() + excluded.total(),
        "admitted_files": admitted.total(),
        "excluded_files": dict(excluded),
        "languages": {
            language: {
                "files": admitted[language],
                "syntax_excluded": skipped[language],
                **_capabilities(language, admitted[language]),
            }
            for language in sorted(admitted.keys() | skipped.keys())
        },
    }


def _measure(
    structure: RepositoryStructure, target: str, reuse: LocalityReadReuse
) -> tuple[dict[str, object], list[LocalityNode], frozenset[str]]:
    row = structure._exact_locality_target(target)
    if row["evidence_visibility"] != EvidenceVisibility.SOURCE.value:
        raise PermissionError(f"navigation requires source visibility: {target}")
    nodes, edges, unresolved, external = structure._locality_graph(
        row,
        max_depth=1,
        call_limit_per_symbol=DEFAULT_CALL_LIMIT,
        ref_limit_per_symbol=DEFAULT_REF_LIMIT,
        reuse=reuse,
    )
    root = nodes[0]  # Structural locality orders nodes by depth, starting at zero.
    verification = structure._locality_verification(root, reuse)
    verifiers = verification.impact | verification.callers
    preview = nsmallest(
        _VERIFIER_PREVIEW, verifiers, key=lambda p: (p not in verification.callers, p)
    )
    # A traversal cutoff is a marker in locality detail, never a call site.
    cutoffs = sum(item.get("reason") == "call-limit-reached" for item in unresolved)
    dimensions = locality_dimensions(
        nodes,
        root,
        unresolved_count=len(unresolved) - cutoffs,
        external_count=len(external),
        verifier_count=len(verifiers),
    )
    start, end = root["lines"]
    return (
        {
            "target": root["symbol_id"],
            "source_identity": root["symbol_source_identity"],
            "lines": [start, end],
            "span_lines": end - start + 1,
            "dimensions": dimensions,
            "coverage": {
                "call_limit_reached": bool(cutoffs),
                "candidate_search_bounded": any(
                    cast("dict[str, object]", edge["candidate_search"])["completeness"]
                    != "complete"
                    for edge in edges
                ),
                "caller_reference_bound_complete": root[
                    "caller_reference_bound_complete"
                ],
                "unresolved_caller_candidates": len(
                    root["unresolved_caller_candidates"]
                ),
            },
            "verification_paths": preview,
            "verification_path_reasons": verification.reasons(preview),
            "exact_test_caller_files": len(verification.callers),
            "verification_paths_omitted": max(0, len(verifiers) - _VERIFIER_PREVIEW),
        },
        nodes,
        verifiers,
    )


def _physical_line_count(raw: bytes) -> int:
    """Universal newlines, without splitting or decoding the source."""
    breaks = raw.count(b"\n")
    if b"\r" in raw:
        breaks += raw.count(b"\r") - raw.count(b"\r\n")
    return breaks + int(bool(raw) and not raw.endswith((b"\n", b"\r")))


def _file_metrics(structure: RepositoryStructure, path: str) -> dict[str, object]:
    meta, raw = structure.source.member(
        path, include_bytes=True, max_bytes=structure.index.max_index_bytes
    )
    if raw is None or meta.get("index_state") != "indexed":
        return {"lines": None, "bytes": None, "reason": meta.get("reason", "unindexed")}
    return {
        "lines": _physical_line_count(raw),
        "bytes": len(raw),
    }


def _profile(
    structure: RepositoryStructure, selection: _Selection, overlap: bool
) -> dict[str, object]:
    eligible, targets = selection.choose(structure)
    rows = []
    symbols: dict[str, LocalityNode] = {}
    paths: set[str] = set()
    reuse = LocalityReadReuse()
    for target in targets:
        row, nodes, verifiers = _measure(structure, target, reuse)
        path = nodes[0]["path"]
        if path not in reuse.files:
            reuse.files[path] = _file_metrics(structure, path)
        row["file"] = reuse.files[path]
        rows.append(row)
        symbols.update((node["symbol_id"], node) for node in nodes)
        paths.update(verifiers)

    _, fingerprint = structure.index.publication_binding()
    if not fingerprint:
        raise RuntimeError(
            "navigation profile requires a published repository fingerprint"
        )
    bounds = {
        "max_depth": 1,
        "call_limit_per_symbol": DEFAULT_CALL_LIMIT,
        "ref_limit_per_symbol": DEFAULT_REF_LIMIT,
        "verification_max_depth": VERIFICATION_MAX_DEPTH,
        "verification_preview_per_target": _VERIFIER_PREVIEW,
        "overlap": overlap,
    }
    freshness = structure.reads.freshness_fields()
    packet = {
        "schema": operation_schema("navigation_profile"),
        "provider": "hashmarks",
        "provider_version": __version__,
        "provider_implementation_identity": native_producer_implementation_identity(),
        "repository_identity": "sha256:" + fingerprint,
        "measurement_configuration_identity": locality_identity(bounds),
        "bounds": bounds,
        "freshness": {
            **freshness,
            "state": "stale" if freshness["stale"] else "current",
            "basis": "explicit-sync",
        },
        "scope": _scope(structure, selection),
        "selection": {
            "basis": "explicit" if selection.targets else "longest-indexed-callables",
            "path": None if selection.targets else selection.prefix or ".",
            "limit": selection.limit,
            "eligible_count": eligible,
            "selected_count": len(rows),
            "omitted_count": eligible - len(rows),
        },
        "summary": {
            "symbol_count": len(symbols),
            "file_count": len({node["path"] for node in symbols.values()}),
            "context_lines": union_line_count(list(symbols.values())),
            "verifier_file_count": len(paths),
        },
        "targets": rows,
        "negative_evidence_admissible": False,
        "execution_effect": "none",
    }
    if overlap:
        from .navigation_overlap import navigation_overlap

        packet["overlap"] = navigation_overlap(
            structure, selection.prefix, selection.targets
        )
    return {**packet, "evidence_identity": locality_identity(packet)}


def navigation_profile(
    structure: RepositoryStructure,
    targets: Sequence[str] | None,
    *,
    path: str | None,
    limit: int | None,
    overlap: bool,
) -> dict[str, object]:
    if not isinstance(overlap, bool):
        raise ValueError("overlap must be a boolean")
    selection = _selection(targets, path, limit)
    publication = structure.index.sync()
    return structure.reads.observe(
        lambda _scope: _profile(structure, selection, overlap),
        expected_generation=publication.generation,
    )
