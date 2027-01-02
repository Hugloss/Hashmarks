"""Bounded, one-hop measurements over one synchronized CodeMap generation."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from contextlib import nullcontext
from copy import deepcopy
from dataclasses import dataclass
from heapq import nsmallest
from itertools import chain
from time import perf_counter
from typing import TYPE_CHECKING, cast

from hashmarks._version import __version__
from hashmarks.operation_contract import operation_schema, require_operation_mode
from hashmarks.paths import normalize_relative_path
from hashmarks.producer_identity import native_producer_implementation_identity
from hashmarks.python_ast_cache import observe_parse_phase, python_syntax_key
from hashmarks.records import EvidenceVisibility

from .navigation_coverage import navigation_coverage, target_capability
from .navigation_overlap_projection import OverlapCursor, parse_overlap_cursor
from .python_interpreter_ceiling import python_interpreter_ceiling
from .source_member_reuse import source_member_once
from .structural_caller_preview import caller_preview
from .structural_locality_measurement import LocalityReadReuse
from .structural_locality_model import (
    DEFAULT_CALL_LIMIT,
    DEFAULT_REF_LIMIT,
    VERIFICATION_MAX_DEPTH,
    LocalityNode,
    locality_dimensions,
    locality_freshness,
    locality_identity,
    locality_measurement_identity,
    locality_parser_provenance,
    locality_target_parts,
    union_line_count,
)

if TYPE_CHECKING:
    from .decision_session import ReadScope
    from .import_resolution import _PythonCallInputs
    from .model import SyncResult
    from .structural_locality import RepositoryStructure

MAX_NAVIGATION_TARGETS = 16
_DEFAULT_LIMIT = 5
_VERIFIER_PREVIEW = 3
_UNRESOLVED_CANDIDATE_PREVIEW = 8
_EXACT_CALLER_PREVIEW = 8
_MAX_CACHED_TARGET_FILES = 64


@dataclass(frozen=True)
class _NavigationTargetSnapshot:
    """One bounded, source-revalidated target projection; no bytes or ASTs."""

    key: tuple[object, ...]
    rows: tuple[dict[str, object], ...]
    summary: dict[str, object]
    source_sizes: dict[str, int]
    line_bounds: dict[str, int]
    call_inputs: dict[str, tuple[str, bytes]]


@dataclass(frozen=True)
class _Selection:
    targets: tuple[str, ...]
    prefix: str
    limit: int
    callers: bool

    def record(self, eligible: int, selected: int) -> dict[str, object]:
        return {
            "basis": "explicit" if self.targets else "longest-indexed-callables",
            "path": None if self.targets else self.prefix or ".",
            "limit": self.limit,
            "eligible_count": eligible,
            "selected_count": selected,
            "omitted_count": eligible - selected,
        }

    def overlap_paths(
        self, structure: RepositoryStructure, file_limit: int
    ) -> list[str]:
        """Select the sample and lookahead once in this read-only SQLite view."""
        with structure.reads.diagnostic_phase("navigation.overlap_selection"):
            if self.targets:
                return sorted({target.split("::", 1)[0] for target in self.targets})
            return structure.store.navigation_files(self.prefix, limit=file_limit + 1)

    def choose(self, structure: RepositoryStructure) -> tuple[int, tuple[str, ...]]:
        if self.targets:
            return len(self.targets), self.targets
        eligible, rows = structure.store.navigation_targets(
            self.prefix, limit=self.limit
        )
        return eligible, tuple(f"{path}::{name}" for path, name in rows)


def navigation_selection(
    targets: Sequence[str] | None,
    path: str | None,
    limit: int | None,
    *,
    callers: bool = False,
) -> _Selection:
    if targets is None:
        count = _DEFAULT_LIMIT if limit is None else limit
        if type(count) is not int or not 1 <= count <= MAX_NAVIGATION_TARGETS:
            raise ValueError(f"limit must be between 1 and {MAX_NAVIGATION_TARGETS}")
        if path is not None and (not isinstance(path, str) or not path.strip()):
            raise ValueError("path must be a non-empty repository-relative path")
        return _Selection((), normalize_relative_path(path or "."), count, callers)
    if path is not None or limit is not None:
        raise ValueError("explicit targets cannot be combined with path or limit")
    if (
        isinstance(targets, (str, bytes))
        or not isinstance(targets, Sequence)
        or not 1 <= len(targets) <= MAX_NAVIGATION_TARGETS
    ):
        raise ValueError(f"provide 1 to {MAX_NAVIGATION_TARGETS} exact targets")
    if not all(isinstance(item, str) for item in targets):
        raise ValueError("targets must be path::qualname strings")
    canonical = tuple("::".join(locality_target_parts(item)) for item in targets)
    if len(set(canonical)) != len(canonical):
        raise ValueError("duplicate navigation target")
    return _Selection(canonical, "", len(canonical), callers)


def _qualified_graph(
    structure: RepositoryStructure, target: str, reuse: LocalityReadReuse
) -> tuple[
    list[LocalityNode],
    list[dict[str, object]],
    list[dict[str, object]],
    list[dict[str, object]],
]:
    row = structure._exact_locality_target(target)
    if row["evidence_visibility"] != EvidenceVisibility.SOURCE.value:
        raise PermissionError(f"navigation requires source visibility: {target}")
    reuse.declaration_span(structure, row)
    return structure._locality_graph(
        row,
        max_depth=1,
        call_limit_per_symbol=DEFAULT_CALL_LIMIT,
        ref_limit_per_symbol=DEFAULT_REF_LIMIT,
        reuse=reuse,
    )


def _unresolved_call_preview(
    unresolved: Sequence[dict[str, object]],
) -> dict[str, object]:
    sites = [row for row in unresolved if "reason" not in row]
    return {
        "unresolved_call_sites": sites[:_UNRESOLVED_CANDIDATE_PREVIEW],
        "unresolved_call_sites_omitted": max(
            0, len(sites) - _UNRESOLVED_CANDIDATE_PREVIEW
        ),
    }


def _measure(
    structure: RepositoryStructure, target: str, reuse: LocalityReadReuse
) -> tuple[dict[str, object], list[LocalityNode], frozenset[str]]:
    with structure.reads.diagnostic_phase("target.graph"):
        nodes, edges, unresolved, external = _qualified_graph(structure, target, reuse)
    root = nodes[0]  # Structural locality orders nodes by depth, starting at zero.
    with structure.reads.diagnostic_phase("target.verification"):
        verification = structure._locality_verification(root, reuse)
    verifiers = verification.impact | verification.callers
    preview = nsmallest(
        _VERIFIER_PREVIEW, verifiers, key=lambda p: (p not in verification.callers, p)
    )
    dimensions = locality_dimensions(
        nodes,
        root,
        unresolved_calls=unresolved,
        external_count=len(external),
        verifier_count=len(verifiers),
    )
    language, call_analysis = target_capability(structure, root["path"])
    start, end = root["lines"]
    candidates = root["unresolved_caller_candidates"]
    truncated_rows = sum(
        cast("int", item["truncated"])
        for item in unresolved
        if item.get("reason") == "call-limit-reached"
    )
    return (
        {
            "target": root["symbol_id"],
            "language": language,
            "source_identity": root["symbol_source_identity"],
            "lines": [start, end],
            "span_lines": end - start + 1,
            "dimensions": dimensions,
            "coverage": {
                "call_analysis": call_analysis,
                "call_limit_reached": truncated_rows > 0,
                "call_limit_truncated_rows": truncated_rows,
                "candidate_search_bounded": any(
                    cast("dict[str, object]", site["candidate_search"])["truncation"]
                    == "truncated"
                    for site in chain(edges, root["unresolved_caller_candidates"])
                ),
                "caller_reference_bound_complete": root[
                    "caller_reference_bound_complete"
                ],
                **(
                    {"caller_reference_incomplete_reasons": reasons}
                    if (reasons := root.get("caller_reference_incomplete_reasons"))
                    else {}
                ),
                **_unresolved_call_preview(unresolved),
                "unresolved_caller_candidates": len(candidates),
                "unresolved_caller_candidate_sites": candidates[
                    :_UNRESOLVED_CANDIDATE_PREVIEW
                ],
                "unresolved_caller_candidates_omitted": max(
                    0, len(candidates) - _UNRESOLVED_CANDIDATE_PREVIEW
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


def _target_cache_key(
    structure: RepositoryStructure,
    selection: _Selection,
    targets: tuple[str, ...],
    eligible: int,
    fingerprint: str,
    parser_provenance: Mapping[str, str],
) -> tuple[object, ...]:
    return (
        structure.reads.generation,
        fingerprint,
        structure.files.policy_fingerprint(),
        native_producer_implementation_identity(),
        tuple(sorted(parser_provenance.items())),
        selection.prefix,
        selection.targets,
        selection.limit,
        selection.callers,
        eligible,
        targets,
    )


def _validated_target_snapshot(
    structure: RepositoryStructure, key: tuple[object, ...]
) -> tuple[list[dict[str, object]], dict[str, object], dict[str, int]] | None:
    """Reread every contributing byte member; a generation alone is insufficient."""
    cached = structure._navigation_target_snapshot
    if not isinstance(cached, _NavigationTargetSnapshot) or cached.key != key:
        return None
    with structure.reads.diagnostic_phase("navigation.target_validation"):
        paths = sorted(cached.source_sizes.keys() | cached.call_inputs.keys())
        # Share indexed rows with Source in this generation. Each contributing
        # member still needs its live admission, revision and byte checks below.
        indexed = structure.reads.file_rows(paths)
        for path in paths:
            if path in cached.source_sizes:
                structure.source.ensure_current(path)
            member, raw = source_member_once(
                structure.source, path, max_bytes=structure.index.max_index_bytes
            )
            row = indexed.get(path)
            if raw is None or member.get("index_state") != "indexed" or row is None:
                return None
            if (
                row.get("parse_error") is not None
                or row.get("evidence_visibility") != EvidenceVisibility.SOURCE.value
                or (
                    path in cached.source_sizes
                    and len(raw) != cached.source_sizes[path]
                )
            ):
                return None
            if (
                path in cached.call_inputs
                and python_syntax_key(raw) != cached.call_inputs[path]
            ):
                return None
        return (
            deepcopy(list(cached.rows)),
            deepcopy(cached.summary),
            dict(cached.line_bounds),
        )


def _target_measurements(
    structure: RepositoryStructure,
    targets: tuple[str, ...],
    key: tuple[object, ...],
    inputs: _PythonCallInputs,
    digest_hints: dict[str, str] | None,
    *,
    callers: bool,
) -> tuple[list[dict[str, object]], dict[str, object], dict[str, int]]:
    """Reuse only derived rows, never evidence authority or a final packet."""
    cached = _validated_target_snapshot(structure, key)
    if cached is not None:
        return cached
    structure._navigation_target_snapshot = None

    rows: list[dict[str, object]] = []
    symbols: dict[str, LocalityNode] = {}
    paths: set[str] = set()
    with (
        structure.reads.diagnostic_phase("navigation.target_measurement"),
        structure.store.reconciliation_snapshot(track_python=True),
        observe_parse_phase("target_measurement"),
    ):
        reuse = LocalityReadReuse(
            require_parsed_source=True,
            root_callers_only=True,
            caller_sources=inputs.snapshots,
        )
        target_paths = [locality_target_parts(target)[0] for target in targets]
        structure.store.preload_reconciliation_rows(target_paths)
        structure.reads.file_rows(target_paths)
        for target in targets:
            row, nodes, verifiers = _measure(structure, target, reuse)
            path = nodes[0]["path"]
            if callers:
                row["exact_callers"] = caller_preview(
                    nodes[0]["exact_callers"], path, limit=_EXACT_CALLER_PREVIEW
                )
                row["negative_evidence_admissible"] = False
            row["file"] = {
                name: value
                for name, value in reuse.files[path].items()
                if name != "_line_bound"
            }
            rows.append(row)
            symbols.update((node["symbol_id"], node) for node in nodes)
            paths.update(verifiers)
        if digest_hints is not None and inputs.snapshots:
            digest_hints.update(structure.store.retained_reconciliation_digests())
    summary: dict[str, object] = {
        "symbol_count": len(symbols),
        "file_count": len({node["path"] for node in symbols.values()}),
        "context_lines": union_line_count(list(symbols.values())),
        "verifier_file_count": len(paths),
    }
    source_sizes: dict[str, int] = {}
    line_bounds: dict[str, int] = {}
    for path, facts in reuse.files.items():
        size, lines = facts.get("bytes"), facts.get("_line_bound")
        if type(size) is int and type(lines) is int:
            source_sizes[path] = size
            line_bounds[path] = lines
    if (
        targets
        and inputs.reusable
        and len(reuse.files) <= _MAX_CACHED_TARGET_FILES
        and len(source_sizes) == len(reuse.files)
    ):
        structure._navigation_target_snapshot = _NavigationTargetSnapshot(
            key,
            tuple(deepcopy(rows)),
            deepcopy(summary),
            source_sizes,
            line_bounds,
            inputs.keys,
        )
    return rows, summary, line_bounds


def _profile_coverage(
    structure: RepositoryStructure,
    selection: _Selection,
    discovery: dict[str, object],
    selected_count: int,
) -> dict[str, object]:
    with structure.reads.diagnostic_phase("navigation.coverage"):
        coverage = navigation_coverage(
            structure,
            selection.prefix,
            selection.targets,
            selected_count=selected_count,
            discovery=discovery,
        )
        ceiling = python_interpreter_ceiling(structure, selection.prefix, coverage)
        if ceiling is not None:
            coverage["python_interpreter_ceiling"] = ceiling
        return coverage


def _profile(
    structure: RepositoryStructure,
    selection: _Selection,
    publication: SyncResult,
    cursor: OverlapCursor | None,
    file_limit: int | None,
    overlap_preview: str | None,
) -> dict[str, object]:
    scope = structure.reads.scope
    assert scope is not None
    scope._source_member_reads.discard_members()
    with structure.reads.diagnostic_phase("navigation.target_selection"):
        eligible, targets = selection.choose(structure)
    fingerprint = structure.index.publication_binding()[1]
    if not fingerprint:
        raise RuntimeError(
            "navigation profile requires a published repository fingerprint"
        )
    parser_provenance = locality_parser_provenance(structure.index.range_provider)
    digest_hints: dict[str, str] | None = {} if file_limit is not None else None
    paths: list[str] = []
    with structure.imports._observe_call_inputs() as inputs:
        if file_limit is not None:
            paths = selection.overlap_paths(structure, file_limit)
            inputs.overlap_paths = frozenset(paths[:file_limit])
        rows, summary, line_bounds = _target_measurements(
            structure,
            targets,
            _target_cache_key(
                structure, selection, targets, eligible, fingerprint, parser_provenance
            ),
            inputs,
            digest_hints,
            callers=selection.callers,
        )
        caller_sources = inputs.take_snapshots() if file_limit is not None else {}
    bounds: dict[str, object] = {
        "max_depth": 1,
        "call_limit_per_symbol": DEFAULT_CALL_LIMIT,
        "ref_limit_per_symbol": DEFAULT_REF_LIMIT,
        "verification_max_depth": VERIFICATION_MAX_DEPTH,
        "verification_preview_per_target": _VERIFIER_PREVIEW,
        "overlap": file_limit is not None,
    }
    if selection.callers:
        bounds["exact_caller_preview_per_target"] = _EXACT_CALLER_PREVIEW
        bounds["possible_references"] = "not-observed-use-dependents"
    if file_limit is not None:
        bounds["overlap_file_limit"] = file_limit
        if overlap_preview is not None:
            bounds["overlap_preview"] = overlap_preview
    if cursor is not None:
        bounds["overlap_continuation"] = cursor.offsets()
    coverage = _profile_coverage(
        structure, selection, publication.preflight["observation_coverage"], len(rows)
    )
    packet = {
        "schema": operation_schema("navigation_profile"),
        "provider": "hashmarks",
        "provider_version": __version__,
        "provider_implementation_identity": native_producer_implementation_identity(),
        "parser_provenance": parser_provenance,
        "repository_identity": "sha256:" + fingerprint,
        "measurement_configuration_identity": locality_measurement_identity(
            bounds, parser_provenance
        ),
        "bounds": bounds,
        "freshness": locality_freshness(
            structure.reads.generation_status_detail(), publication
        ),
        "coverage": coverage,
        "selection": selection.record(eligible, len(rows)),
        "summary": summary,
        "targets": rows,
        "negative_evidence_admissible": False,
        "execution_effect": "none",
    }
    if file_limit is not None:
        from .navigation_overlap import navigation_overlap

        try:
            packet["overlap"] = navigation_overlap(
                structure,
                selection.prefix,
                selection.targets,
                paths=paths,
                selection_limit=selection.limit,
                admitted_files=cast("int", coverage["admitted_files"]),
                repository_identity="sha256:" + fingerprint,
                cursor=cursor,
                file_limit=file_limit,
                preview=overlap_preview,
                indexed_line_bounds=line_bounds,
                caller_sources=caller_sources,
                digest_hints=digest_hints,
            )
        finally:
            caller_sources.clear()
    with structure.reads.diagnostic_phase("navigation.evidence_identity"):
        return {**packet, "evidence_identity": locality_identity(packet)}


def _brief_target(row: dict[str, object]) -> dict[str, object]:
    coverage = cast("dict[str, object]", row["coverage"])
    return {
        **{
            key: row[key]
            for key in (
                "target",
                "language",
                "lines",
                "source_identity",
                "exact_callers",
                "negative_evidence_admissible",
            )
        },
        "coverage": {
            key: value
            for key, value in coverage.items()
            if key
            in {
                "call_analysis",
                "candidate_search_bounded",
                "caller_reference_bound_complete",
                "caller_reference_incomplete_reasons",
                "unresolved_caller_candidates",
                "unresolved_caller_candidate_sites",
                "unresolved_caller_candidates_omitted",
            }
        },
    }


def _caller_brief(profile: dict[str, object]) -> dict[str, object]:
    """Project the observed profile without modifying cached rows or rereading source."""
    coverage = cast("dict[str, object]", profile["coverage"])
    rows = cast("list[dict[str, object]]", profile["targets"])
    packet = {
        **{
            key: value
            for key, value in profile.items()
            if key not in {"summary", "evidence_identity"}
        },
        "schema": operation_schema("navigation_profile", "caller-brief"),
        "profile_evidence_identity": profile["evidence_identity"],
        "coverage": {
            **{
                key: value
                for key, value in coverage.items()
                if key not in {"languages", "native_syntax_provider"}
            },
            "relationship_completeness": "not-established",
        },
        "targets": [_brief_target(row) for row in rows],
    }
    return {**packet, "evidence_identity": locality_identity(packet)}


def _profile_modes(
    structure: RepositoryStructure,
    result_mode: str,
    targets: Sequence[str] | None,
    *,
    overlap: bool,
) -> tuple[bool, bool]:
    if not isinstance(result_mode, str):
        raise ValueError("result_mode must be a string")
    diagnostics = (
        require_operation_mode("navigation_profile", result_mode) == "diagnostics"
    )
    if diagnostics and structure.reads.depth:
        raise ValueError("navigation diagnostics require an outermost read")
    brief = result_mode == "caller-brief"
    if brief and (targets is None or overlap):
        raise ValueError("caller-brief requires explicit targets without overlap")
    return diagnostics, brief


def navigation_profile(  # noqa: PLR0913 - explicit independent target, scan and projection bounds
    structure: RepositoryStructure,
    targets: Sequence[str] | None,
    *,
    path: str | None,
    limit: int | None,
    overlap: bool,
    callers: bool = False,
    overlap_cursor: str | None = None,
    overlap_file_limit: int | None = None,
    overlap_preview: str | None = None,
    result_mode: str = "default",
) -> dict[str, object]:
    from .navigation_overlap import (
        validate_overlap_file_limit,
        validate_overlap_preview,
    )

    if type(callers) is not bool:
        raise ValueError("callers must be a boolean")
    if not isinstance(overlap, bool):
        raise ValueError("overlap must be a boolean")
    if overlap_file_limit is not None and not overlap:
        raise ValueError("overlap_file_limit requires overlap=True")
    file_limit = validate_overlap_file_limit(overlap_file_limit)
    if overlap_preview is not None and not overlap:
        raise ValueError("overlap_preview requires overlap=True")
    preview = validate_overlap_preview(overlap_preview)
    diagnostics, brief = _profile_modes(
        structure, result_mode, targets, overlap=overlap
    )
    selection = navigation_selection(targets, path, limit, callers=callers or brief)
    cursor = parse_overlap_cursor(overlap_cursor)
    if cursor is not None and not overlap:
        raise ValueError("overlap_cursor requires overlap=True")

    def measure(_scope: ReadScope) -> dict[str, object]:
        packet = _profile(
            structure,
            selection,
            publication,
            cursor,
            file_limit if overlap else None,
            preview,
        )
        return _caller_brief(packet) if brief else packet

    # Every page has the same publication fence, including diagnostic requests.
    started = perf_counter() if diagnostics else 0.0
    with (
        structure.index.artifacts.observe_reads()
        if diagnostics
        else nullcontext() as sync_reads
    ):
        publication = structure.index.sync(include_base_snapshot=False)
    if sync_reads is not None:
        synced = perf_counter()
        from .navigation_diagnostics import diagnosed_profile

        return diagnosed_profile(
            structure, measure, publication, synced - started, sync_reads
        )
    return structure.reads.observe(measure, expected_generation=publication.generation)
