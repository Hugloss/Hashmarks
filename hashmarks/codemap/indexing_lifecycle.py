from __future__ import annotations

import contextlib
import hashlib
import json
import os
import sqlite3
import time
from bisect import bisect_left
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, cast

from hashmarks.digest import Digest
from hashmarks.file_store import FileDigestStore, UnstableFileError
from hashmarks.paths import is_canonical_member_path, normalize_relative_path
from hashmarks.records import DERIVED_GRAPH_SCHEMA, EvidenceVisibility, ParsedArtifact
from hashmarks.store import ArtifactStore, WorkspaceMapStore

from . import repository_file_discovery
from .cache_locations import default_base_snapshot
from .derived import derive_file_nodes
from .git_observation import git_base_identity, git_overlay_paths
from .index_surfaces import index_surface_for_path
from .index_watch import IndexWatchMixin
from .model import SyncResult
from .parsers import (
    artifact_key_for,
    matches_artifact_key,
    parse_source,
    parser_configuration_identity,
)
from .python_import_roots import PythonImportRoots, observe_python_import_roots
from .reconciliation_costs import current_reconciliation_costs
from .repository_file_discovery import (
    DirectoryStamps,
    DiscoveryCounts,
    _AdmittedRepositoryFile,
)
from .source_languages import SOURCE_LANGUAGES
from .watch_continuity import (
    WATCH_CONTINUITY_META,
    WatchContinuityRecord,
)

if TYPE_CHECKING:
    from collections.abc import Iterable, Sequence

    from hashmarks.observation import RepositoryObservation
    from hashmarks.store import FileReuseRow

    from .providers import SourceRangeProvider
    from .repository_file_discovery import RepositoryFiles
    from .repository_observation import RepositoryObservationSource

_SOURCE_EXTENSIONS = SOURCE_LANGUAGES

_TEXT_EXTENSIONS = {
    ".toml",
    ".yaml",
    ".yml",
    ".json",
    ".ini",
    ".cfg",
    ".conf",
    ".properties",
    ".md",
    ".rst",
    ".txt",
    ".sh",
    ".bash",
    ".zsh",
    ".fish",
    ".ps1",
    ".cmd",
    ".bat",
}
_TEXT_NAMES = {
    "Makefile",
    "Dockerfile",
    "Justfile",
    "go.mod",
    "go.sum",
    "gradlew",
    "mvnw",
    "README.md",
    "AGENTS.md",
    "AGENTS.override.md",
}
_NOISY_TEXT_NAMES = {
    "package-lock.json",
    "pnpm-lock.yaml",
    "yarn.lock",
    "uv.lock",
    "Cargo.lock",
    "poetry.lock",
    ".hashmarks-context.toml",
    ".hashmarks-project-links.toml",
}
_ANALYSIS_SCOPE_CONFORMANCE_SCHEMA = "hashmarks.analysis-scope-conformance.v1"
_DISCOVERY_SCOPE = "sync.discovery_scope"
_DIRECTORY_STAMPS = "sync.discovery_directories.v1"
_MAX_INDEX_BYTES = 2 * 1024 * 1024


def _language_for_path(path: Path) -> str | None:
    if path.name in _NOISY_TEXT_NAMES:
        return None
    language = _SOURCE_EXTENSIONS.get(path.suffix.lower())
    if language is not None:
        return language
    if path.name in _TEXT_NAMES or path.suffix.lower() in _TEXT_EXTENSIONS:
        return "text"
    return None


def _module_name(relpath: str, source_roots: Sequence[str] = ()) -> str | None:
    if not relpath.endswith((".py", ".pyi")):
        return None
    module_path = relpath.rsplit(".", 1)[0]
    for root in sorted(source_roots, key=len, reverse=True):
        prefix = root.rstrip("/") + "/"
        if module_path.startswith(prefix):
            module_path = module_path[len(prefix) :]
            break
    parts = module_path.split("/")
    if parts and parts[-1] == "__init__":
        parts = parts[:-1]
    return ".".join(parts) or None


@dataclass(frozen=True)
class _DiscoveredFile:
    rel: str
    path: Path
    language: str
    visibility: EvidenceVisibility
    size: int


def classify_parse_error(error: str) -> str:
    """Classify one parse-error string by cause; never implies coverage."""
    if error == "native-syntax-provider-changed":
        return "provider-changed"
    if error.startswith("native-syntax-"):
        return "provider-unavailable"
    if error.startswith(("SyntaxError:", "ValueError:")):
        return "syntax"
    if error.startswith(("UnicodeDecodeError", "UnicodeError")) or (
        error == "python-source-encoding-unqualified"
    ):
        return "encoding"
    return "other"


@dataclass
class _SyncIndexState:
    indexed: int = 0
    reused: int = 0
    parsed: int = 0
    skipped: int = 0
    parse_errors: int = 0
    parse_error_causes: dict[str, int] = field(default_factory=dict)
    persisted_file_writes: int = 0
    digest_batches: int = 0
    failed_digest_batches: int = 0
    digest_fallback_files: int = 0
    digest_seconds: float = 0.0
    reuse_row_seconds: float = 0.0
    reconciliation_seconds: float = 0.0
    derived_changed: int = 0
    derived_preserved: int = 0
    semantic_shields: int = 0
    base_snapshot_reused: int = 0
    changed: bool = False
    present: set[str] = field(default_factory=set)


@dataclass(frozen=True)
class _SyncDiscovery:
    files: list[_DiscoveredFile]
    full: bool
    requested_paths: tuple[str, ...]
    seconds: float
    counts: DiscoveryCounts | None = None


@dataclass(frozen=True)
class _PythonRootRefresh:
    previous_roots: tuple[str, ...]
    observation: PythonImportRoots | None
    removed: int = 0


@dataclass(frozen=True)
class _SyncBaseSnapshot:
    identity: str | None
    overlay_paths: set[str] | None
    payload: dict[str, object] | None
    # "observed" (overlay_paths proven), "unknown" (Git failed to prove it),
    # or "skipped" (no base observation was attempted for this sync).
    overlay_observation: str = "skipped"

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


@dataclass(frozen=True)
class _SyncIdentity:
    generation: int
    fingerprint: str
    identity_generation: int | None


@dataclass(frozen=True)
class _AnalysisScopeConformance:
    """One scope observation and its canonical encoding and identity."""

    payload: dict[str, object]
    encoded: str
    identity: str


def _minimal_path_prefixes(paths: Sequence[str]) -> tuple[str, ...]:
    """Return the smallest segment-aware prefix cover for normalized paths."""
    selected: list[str] = []
    for rel in sorted(set(paths)):
        if selected:
            parent = selected[-1]
            if rel == parent or rel.startswith(parent.rstrip("/") + "/"):
                continue
        selected.append(rel)
    return tuple(selected)


def _sorted_paths_under(sorted_paths: Sequence[str], rel: str) -> set[str]:
    """Return exact/descendant members without rescanning unrelated paths."""
    exact = bisect_left(sorted_paths, rel)
    prefix = rel.rstrip("/") + "/"
    # A sibling such as tools-copy.py sorts after tools but before tools/.
    start = bisect_left(sorted_paths, prefix, lo=exact)
    end = bisect_left(sorted_paths, rel.rstrip("/") + "0", lo=start)
    current = set(sorted_paths[start:end])
    if exact < len(sorted_paths) and sorted_paths[exact] == rel:
        current.add(rel)
    return current


class RepositoryIndex(IndexWatchMixin):
    """Own stable ingestion, reconciliation and atomic derived-index publication.

    Storage and producers are borrowed narrow dependencies. No read scope,
    source observer, relationship cache or CodeMap is required to construct it.
    """

    def __init__(  # noqa: PLR0913 - explicit ingestion capabilities replace a facade dependency
        self,
        files: RepositoryFiles,
        store: WorkspaceMapStore,
        file_store: FileDigestStore,
        artifacts: ArtifactStore,
        *,
        range_provider: SourceRangeProvider,
        observation_source: RepositoryObservationSource,
        max_index_bytes: int = _MAX_INDEX_BYTES,
    ) -> None:
        store.bind_workspace(files.workspace)
        self.files = files
        self.workspace = files.workspace
        self.state_dir = store.db_path.parent
        self.store = store
        self.file_store = file_store
        self.artifacts = artifacts
        self.range_provider = range_provider
        self._observation_source = observation_source
        self._max_index_bytes = int(max_index_bytes)
        # The durable file inventory supplies candidates, never admission. Reuse
        # its nested manifests on reopen, then apply the current canonical file
        # policy; cold/full sync remains the owner of repository discovery.
        manifests = sorted({"pyproject.toml", *store.paths_named("pyproject.toml")})
        roots = observe_python_import_roots(
            self.workspace,
            tuple(
                item.path
                for rel in manifests
                if (item := files.visible_file(rel)) is not None
            ),
            self.file_store,
        )
        roots.recheck(self.files, self.file_store)
        self._python_import_roots = roots.roots

    @property
    def observation_source(self) -> RepositoryObservationSource:
        return self._observation_source

    @property
    def max_index_bytes(self) -> int:
        return self._max_index_bytes

    @property
    def python_import_roots(self) -> tuple[str, ...]:
        return self._python_import_roots

    def _reconcile_context_policy_for_query(self) -> None:
        """Converge a semantic live-policy change before query evidence returns."""
        if self.files.refresh_policy():
            self.sync()

    def _analysis_scope_conformance_payload(self) -> dict[str, object]:
        return {
            "schema": _ANALYSIS_SCOPE_CONFORMANCE_SCHEMA,
            "member_symlinks": "exclude-all-components",
            "pruned_segments": sorted(repository_file_discovery._PRUNE_DIRS),
            "python_environment": {
                "config": repository_file_discovery._VENV_CONFIG,
                "script_directories": list(repository_file_discovery._VENV_SCRIPT_DIRS),
            },
            "source_languages": dict(sorted(SOURCE_LANGUAGES.items())),
            "parser_configuration_identity": parser_configuration_identity(
                self.range_provider
            ),
            "policy_fingerprint": self.files.policy_fingerprint(),
            "internal_state_path": self.files.internal_state_path or "",
        }

    def _analysis_scope_conformance(self) -> _AnalysisScopeConformance:
        """Bind the inputs that decide whether persisted repository rows are admissible."""
        payload = self._analysis_scope_conformance_payload()
        encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"))
        return _AnalysisScopeConformance(
            payload=payload,
            encoded=encoded,
            identity="sha256:" + hashlib.sha256(encoded.encode("utf-8")).hexdigest(),
        )

    def _persisted_analysis_scope_requires_full_discovery(
        self,
        conformance: _AnalysisScopeConformance,
    ) -> bool:
        persisted = self.store.meta("analysis_scope_conformance_identity", "")
        if not persisted:
            return self.store.has_files()
        if persisted == conformance.identity:
            return False
        try:
            previous = json.loads(
                self.store.meta("analysis_scope_conformance_payload", "") or ""
            )
        except (TypeError, ValueError):
            return True
        current = dict(conformance.payload)
        if not isinstance(previous, dict):
            return True
        previous_encoded = json.dumps(
            previous, sort_keys=True, separators=(",", ":")
        ).encode("utf-8")
        if persisted != "sha256:" + hashlib.sha256(previous_encoded).hexdigest():
            return True
        previous_pruned = previous.pop("pruned_segments", None)
        current_pruned = cast("list[str]", current.pop("pruned_segments"))
        return not (
            previous == current
            and isinstance(previous_pruned, list)
            and all(isinstance(part, str) for part in previous_pruned)
            and set(previous_pruned).issubset(set(current_pruned))
        )

    def _workspace_fingerprint_from_store(self) -> str:
        fingerprint_blob = json.dumps(
            self.store.file_digests(), separators=(",", ":")
        ).encode("utf-8")
        return hashlib.sha256(
            b"hashmarks.codemap-workspace.v1\0" + fingerprint_blob
        ).hexdigest()

    def _reconcile_persisted_analysis_scope(
        self,
        conformance: _AnalysisScopeConformance,
    ) -> int:
        """Retire persisted rows admitted under an older analysis-scope contract.

        Reconciliation is paid only when the scope contract or repository context
        policy changes.  Stable queries reuse the persisted conformance identity
        and do not rescan the repository map.
        """
        if (
            self.store.meta("analysis_scope_conformance_identity", "")
            == conformance.identity
        ):
            return 0
        rejected = tuple(
            sorted(rel for rel in self.store.paths() if not self.files.is_admitted(rel))
        )
        rejected_rows = self.store.file_rows(rejected)
        for row in rejected_rows.values():
            self.artifacts.delete(str(row["artifact_key"]))
        removed = self.store.delete_paths(rejected) if rejected else 0
        if removed:
            self.store.bump_generation()
            self.store.set_meta(
                "workspace_fingerprint", self._workspace_fingerprint_from_store()
            )
        self.store.set_meta("analysis_scope_conformance_identity", conformance.identity)
        self.store.set_meta(
            "analysis_scope_conformance_payload",
            conformance.encoded,
        )
        return removed

    def _indexable_discovered_file(
        self,
        admitted: _AdmittedRepositoryFile,
        *,
        warnings: list[str] | None = None,
    ) -> _DiscoveredFile | None:
        language = _language_for_path(admitted.path)
        if language is None:
            return None
        size = admitted.size
        if size > self.max_index_bytes:
            if warnings is not None:
                warnings.append(
                    f"skipped oversized source {admitted.rel} ({size} bytes)"
                )
            return None
        return _DiscoveredFile(
            admitted.rel,
            admitted.path,
            language,
            admitted.visibility,
            size,
        )

    def _discover(
        self,
        *,
        directories: DirectoryStamps | None = None,
        counts: DiscoveryCounts | None = None,
    ) -> tuple[list[_DiscoveredFile], list[str]]:
        result: list[_DiscoveredFile] = []
        warnings: list[str] = []
        for admitted in self.files.iter_files(directories=directories, counts=counts):
            item = self._indexable_discovered_file(admitted, warnings=warnings)
            if item is not None:
                result.append(item)
        return result, warnings

    def _parse_or_reuse(
        self, rel: str, path: Path, language: str, digest_hash: str
    ) -> tuple[ParsedArtifact, bool]:
        key = artifact_key_for(
            digest_hash, language, range_provider=self.range_provider, path=rel
        )
        cached = self.artifacts.get(key)
        if cached is not None and matches_artifact_key(cached.binding(), key, path=rel):
            return cached, True
        raw, observed = self.file_store.read_bytes_stable(path)
        if observed.hash != digest_hash:
            key = artifact_key_for(
                observed.hash, language, range_provider=self.range_provider, path=rel
            )
            cached = self.artifacts.get(key)
            if cached is not None and matches_artifact_key(
                cached.binding(), key, path=rel
            ):
                return cached, True
        artifact = parse_source(
            raw,
            file_digest=observed.hash,
            language=language,
            path=rel,
            range_provider=self.range_provider,
        )
        self.artifacts.put(artifact)
        return artifact, False

    def _discover_subtree(self, rel: str) -> list[_DiscoveredFile]:
        result: list[_DiscoveredFile] = []
        for admitted in self.files.iter_files(rel):
            item = self._indexable_discovered_file(admitted)
            if item is not None:
                result.append(item)
        return result

    @staticmethod
    def _index_surface_for_path(path: str) -> str:
        return index_surface_for_path(path)

    def _preflight_from_discovered(
        self,
        discovered: Sequence[_DiscoveredFile],
        counts: DiscoveryCounts | None = None,
    ) -> dict[str, object]:
        language_files: dict[str, int] = {}
        language_bytes: dict[str, int] = {}
        surface_files: dict[str, int] = {}
        surface_bytes: dict[str, int] = {}
        source_bytes = 0
        measurable_files = 0
        for item in discovered:
            _rel, language, size = item.rel, item.language, item.size
            measurable_files += 1
            source_bytes += size
            language_files[language] = language_files.get(language, 0) + 1
            language_bytes[language] = language_bytes.get(language, 0) + size
            surface = self._index_surface_for_path(_rel)
            surface_files[surface] = surface_files.get(surface, 0) + 1
            surface_bytes[surface] = surface_bytes.get(surface, 0) + size
        count = len(discovered)
        if count <= 250 and source_bytes <= 8 * 1024 * 1024:
            work_class = "small"
        elif count <= 1000 and source_bytes <= 32 * 1024 * 1024:
            work_class = "medium"
        elif count <= 2500 and source_bytes <= 128 * 1024 * 1024:
            work_class = "large"
        else:
            work_class = "very-large"
        return {
            "schema": "hashmarks.codemap-index-preflight.v1",
            "indexable_files": count,
            "measured_files": measurable_files,
            "source_bytes": source_bytes,
            "languages": {
                language: {
                    "files": language_files[language],
                    "bytes": language_bytes.get(language, 0),
                }
                for language in sorted(language_files)
            },
            "surfaces": {
                surface: {
                    "files": surface_files[surface],
                    "bytes": surface_bytes.get(surface, 0),
                }
                for surface in sorted(surface_files)
            },
            "work_class": work_class,
            "work_class_basis": {
                "small": "<=250 files and <=8 MiB",
                "medium": "<=1000 files and <=32 MiB",
                "large": "<=2500 files and <=128 MiB",
                "very-large": "above the large threshold",
            },
            "estimated_lexical_rows": None,
            "estimated_lexical_rows_reason": "not guessed before parsing",
            "observation_coverage": self.files.discovery_coverage(count, counts),
        }

    def preflight(self) -> dict[str, object]:
        """Cheap, read-only repository indexing cost evidence.

        This reports directly measurable repository shape.  It does not choose a
        deadline, retry, worker count, or execution policy.
        """
        counts = DiscoveryCounts()
        discovered, warnings = self._discover(counts=counts)
        result = self._preflight_from_discovered(discovered, counts)
        result["warnings"] = list(warnings)
        return result

    def _codemap_build_state(self) -> dict[str, object]:
        state = self.store.meta("sync.build_state") or "NEVER_SYNCED"
        return {
            "state": state,
            "complete": state == "COMPLETE",
            "build_id": self.store.meta("sync.build_id"),
            "started_unix": None
            if not self.store.meta("sync.started_unix")
            else float(self.store.meta("sync.started_unix") or 0),
            "completed_unix": None
            if not self.store.meta("sync.completed_unix")
            else float(self.store.meta("sync.completed_unix") or 0),
            "discovered": int(self.store.meta("sync.discovered", "0") or 0),
            "persisted_file_writes": int(
                self.store.meta("sync.persisted_file_writes", "0") or 0
            ),
        }

    def _workspace_map_bytes(self) -> int:
        total = 0
        for suffix in ("", "-wal"):
            path = Path(str(self.store.db_path) + suffix)
            with contextlib.suppress(OSError):
                total += int(path.stat().st_size)
        return total

    def _sync_remove_stale_paths(
        self,
        *,
        full: bool,
        present: set[str],
        discovered: Sequence[_DiscoveredFile],
        requested_paths: Sequence[str],
    ) -> int:
        """Remove rows no longer admitted by the current repository discovery."""
        if full:
            to_remove = self.store.paths() - present
            for rel in to_remove:
                if (self.workspace / rel).exists() and not self.files.decide(rel).index:
                    row = self.store.file_row(rel)
                    if row is not None:
                        self.artifacts.delete(str(row["artifact_key"]))
            return self.store.delete_paths(to_remove)
        discovered_paths = tuple(sorted({item.rel for item in discovered}))
        stale_rows: set[str] = set()
        for rel in _minimal_path_prefixes(requested_paths):
            current_under = _sorted_paths_under(discovered_paths, rel)
            stale_rows.update(self.store.paths_under(rel) - current_under)
        return self.store.delete_paths(stale_rows)

    def _sync_write_base_snapshot(
        self,
        *,
        full: bool,
        base_identity: str | None,
        overlay_paths: set[str] | None,
        skipped: int,
    ) -> None:
        """Persist reusable base evidence only for a complete clean-base sync."""
        if not (
            full
            and base_identity is not None
            and overlay_paths == set()
            and skipped == 0
        ):
            return
        snapshot_path = default_base_snapshot(self.workspace, base_identity)
        snapshot_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "schema": "hashmarks.codemap-base-snapshot.v1",
            "base_identity": base_identity,
            "files": self.store.base_snapshot_files(),
        }
        temp = snapshot_path.with_suffix(snapshot_path.suffix + ".tmp")
        temp.write_text(
            json.dumps(payload, sort_keys=True, separators=(",", ":")) + "\n",
            encoding="utf-8",
        )
        os.replace(temp, snapshot_path)

    def _sync_economics(
        self,
        *,
        cache_state: str,
        elapsed: float,
        discovery: _SyncDiscovery,
        source_bytes: int,
        state: _SyncIndexState,
    ) -> dict[str, object]:
        """Describe measured indexing economics without choosing execution policy."""
        store_stats = self.store.economics_counts_by_surface()
        workspace_map_bytes = self._workspace_map_bytes()
        surface_economics = store_stats["surfaces"]
        return {
            "schema": "hashmarks.codemap-index-economics.v1",
            "cache_state": cache_state,
            "seconds": elapsed,
            "phase_seconds": {
                "discovery": discovery.seconds,
                "digest_batches": state.digest_seconds,
                "reuse_rows": state.reuse_row_seconds,
                "file_reconciliation": state.reconciliation_seconds,
            },
            "digest_batches": {
                "attempted": state.digest_batches,
                "failed": state.failed_digest_batches,
                "fallback_files": state.digest_fallback_files,
            },
            "files_per_second": (len(discovery.files) / elapsed)
            if elapsed > 0
            else None,
            "source_bytes_per_second": (source_bytes / elapsed)
            if elapsed > 0
            else None,
            "source_bytes": source_bytes,
            "workspace_map_bytes": workspace_map_bytes,
            "workspace_map_to_source_ratio": (workspace_map_bytes / source_bytes)
            if source_bytes
            else None,
            "lexical_occurrences": store_stats["lexical_occurrences"],
            "files": store_stats["files"],
            "parse_errors": store_stats["parse_errors"],
            "parse_error_causes": dict(sorted(state.parse_error_causes.items())),
            "persistence_batch_files": 32,
            "persisted_file_writes": state.persisted_file_writes,
            "surfaces": {
                key: surface_economics[key] for key in sorted(surface_economics)
            },
            "deadline_policy": None,
            "retry_policy": None,
        }

    def _sync_discovery(
        self,
        paths: Iterable[str | Path] | None,
        warnings: list[str],
    ) -> _SyncDiscovery:
        """Resolve the exact repository surface admitted to this indexing pass."""
        started = time.perf_counter()
        if paths is None:
            directories: DirectoryStamps = {}
            counts = DiscoveryCounts()
            discovered, discovered_warnings = self._discover(
                directories=directories, counts=counts
            )
            self.store.set_meta(
                _DIRECTORY_STAMPS, json.dumps(directories, sort_keys=True)
            )
            warnings.extend(discovered_warnings)
            return _SyncDiscovery(
                discovered, True, (), time.perf_counter() - started, counts
            )
        requested_paths = tuple(self.files.discovery_prefix(raw) for raw in paths)
        discovered: list[_DiscoveredFile] = []
        seen: set[str] = set()
        for rel in requested_paths:
            for item in self._discover_subtree(rel):
                if item.rel in seen:
                    continue
                discovered.append(item)
                seen.add(item.rel)
        return _SyncDiscovery(
            discovered, False, requested_paths, time.perf_counter() - started
        )

    def _sync_begin_build(
        self,
        *,
        discovered: Sequence[_DiscoveredFile],
        full: bool,
        requested_paths: Sequence[str],
        preflight: dict[str, object],
    ) -> str:
        """Publish build-in-progress evidence before repository rows can change."""
        has_existing_files = self.store.has_files()
        cache_state = (
            "incremental" if not full else ("warm" if has_existing_files else "cold")
        )
        build_started_unix = time.time()
        build_id = hashlib.sha256(
            f"{build_started_unix:.9f}:{self.store.generation()}:{len(discovered)}".encode()
        ).hexdigest()[:24]
        self.store.set_meta_many(
            {
                "sync.build_state": "BUILDING",
                "sync.build_id": build_id,
                "sync.started_unix": str(build_started_unix),
                "sync.completed_unix": "",
                "sync.discovered": str(len(discovered)),
                "sync.persisted_file_writes": "0",
                "sync.preflight": json.dumps(
                    preflight, sort_keys=True, separators=(",", ":")
                ),
                "sync.cache_state": cache_state,
            }
        )
        recent = [] if full else list(requested_paths)[:1000]
        self.store.set_meta(
            "recent_changed_paths", json.dumps(recent, separators=(",", ":"))
        )
        return cache_state

    def _sync_base_snapshot(self, *, full: bool) -> _SyncBaseSnapshot:
        """Load reusable clean-base evidence without changing repository state."""
        base_identity = git_base_identity(self.workspace) if full else None
        overlay_paths = (
            git_overlay_paths(self.workspace, state_rel=self.files.internal_state_path)
            if full and base_identity is not None
            else None
        )
        if not (full and base_identity is not None and overlay_paths is not None):
            observation = "unknown" if full and base_identity is not None else "skipped"
            return _SyncBaseSnapshot(base_identity, overlay_paths, None, observation)
        snapshot_path = default_base_snapshot(self.workspace, base_identity)
        try:
            candidate = json.loads(snapshot_path.read_text(encoding="utf-8"))
        except (OSError, ValueError, json.JSONDecodeError):
            return _SyncBaseSnapshot(base_identity, overlay_paths, None, "observed")
        if not isinstance(candidate, dict):
            return _SyncBaseSnapshot(base_identity, overlay_paths, None, "observed")
        if candidate.get("schema") != "hashmarks.codemap-base-snapshot.v1":
            return _SyncBaseSnapshot(base_identity, overlay_paths, None, "observed")
        if candidate.get("base_identity") != base_identity:
            return _SyncBaseSnapshot(base_identity, overlay_paths, None, "observed")
        return _SyncBaseSnapshot(base_identity, overlay_paths, candidate, "observed")

    def _sync_file_digest(
        self,
        *,
        item: _DiscoveredFile,
        warnings: list[str],
        state: _SyncIndexState,
    ) -> Digest | None:
        try:
            return self.file_store.digest(
                item.path,
                workspace=self.workspace,
                relative_path=item.rel,
            )
        except (OSError, UnstableFileError) as exc:
            warnings.append(f"cannot index {item.rel}: {exc}")
            state.skipped += 1
            return None

    def _sync_file_reusable(
        self,
        rel: str,
        row: sqlite3.Row | FileReuseRow,
        *,
        digest_hash: str,
        expected_artifact: str,
        visibility: EvidenceVisibility,
        module_name: str,
    ) -> bool:
        # The batch query already normalized these fields. Only a single-row
        # lookup needs a separate probe for derived evidence.
        if isinstance(row, tuple):
            digest, artifact, stored_visibility, module, has_derived = row
        else:
            digest = str(row["file_digest"])
            artifact = str(row["artifact_key"])
            stored_visibility = str(row["evidence_visibility"])
            module = str(row["module_name"] or "")
            has_derived = self.store.has_derived_nodes(rel)
        return (
            digest == digest_hash
            and artifact == expected_artifact
            and stored_visibility == visibility.value
            and module == module_name
            and has_derived
        )

    @staticmethod
    def _record_persisted_artifact(
        state: _SyncIndexState,
        derived_update: dict[str, tuple[str, ...]],
        *,
        was_reused: bool,
        parse_error: str | None,
    ) -> None:
        state.persisted_file_writes += 1
        state.derived_changed += len(derived_update["changed_kinds"])
        state.derived_preserved += len(derived_update["preserved_kinds"])
        state.semantic_shields += len(derived_update["shielded_kinds"])
        state.indexed += 1
        state.reused += int(was_reused)
        state.parsed += int(not was_reused)
        if parse_error is not None:
            state.parse_errors += 1
            cause = classify_parse_error(parse_error)
            state.parse_error_causes[cause] = state.parse_error_causes.get(cause, 0) + 1
        state.changed = True

    def _sync_index_file(
        self,
        *,
        item: _DiscoveredFile,
        base: _SyncBaseSnapshot,
        warnings: list[str],
        state: _SyncIndexState,
        digest: Digest | None = None,
        row: FileReuseRow | None = None,
    ) -> None:
        """Reuse or parse one already-discovered repository file and persist its evidence."""
        if digest is None:
            state.digest_fallback_files += 1
            digest = self._sync_file_digest(item=item, warnings=warnings, state=state)
            if digest is None:
                return
        existing = self.store.file_row(item.rel) if row is None else row
        expected_artifact = artifact_key_for(
            digest.hash,
            item.language,
            range_provider=self.range_provider,
            path=item.rel,
        )
        module_name = _module_name(item.rel, self._python_import_roots) or ""
        nominated = base.matches(item, digest.hash, expected_artifact)
        if existing is not None and self._sync_file_reusable(
            item.rel,
            existing,
            digest_hash=digest.hash,
            expected_artifact=expected_artifact,
            visibility=item.visibility,
            module_name=module_name,
        ):
            # The map already contains the full projection. Only attribute a
            # base hit if the shared artifact still confirms its own binding.
            if nominated:
                binding = self.artifacts.binding(expected_artifact)
                if binding is not None and matches_artifact_key(
                    binding, expected_artifact, path=item.rel
                ):
                    state.base_snapshot_reused += 1
            state.indexed += 1
            state.reused += 1
            return
        try:
            artifact, was_reused = self._parse_or_reuse(
                item.rel,
                item.path,
                item.language,
                digest.hash,
            )
        except (OSError, UnstableFileError) as exc:
            warnings.append(f"cannot read {item.rel}: {exc}")
            state.skipped += 1
            return
        derived_update = self.store.set_file(
            item.rel,
            artifact,
            nodes=derive_file_nodes(item.rel, artifact),
            module_name=module_name,
            visibility=item.visibility,
            index_surface=self._index_surface_for_path(item.rel),
        )
        # Publication always requires a full artifact, including sibling maps.
        # As before, a parse error carried by a base hit is not a new error.
        from_base = (
            nominated and was_reused and artifact.artifact_key == expected_artifact
        )
        state.base_snapshot_reused += int(from_base)
        self._record_persisted_artifact(
            state,
            derived_update,
            was_reused=was_reused,
            parse_error=None if from_base else artifact.parse_error,
        )

    def _sync_index_discovered(
        self,
        *,
        discovered: Sequence[_DiscoveredFile],
        base: _SyncBaseSnapshot,
        warnings: list[str],
    ) -> _SyncIndexState:
        """Persist repository evidence for the discovered surface in bounded batches."""
        state = _SyncIndexState()

        def publish_persisted(committed: int) -> None:
            self.store.set_meta_many(
                {
                    "sync.persisted_file_writes": str(committed),
                    "sync.progress_unix": str(time.time()),
                }
            )

        state.present.update(item.rel for item in discovered)
        # Persistent digest metadata is itself a repository-wide cache.  Load it in
        # bounded SQLite batches rather than issuing one lookup per file on warm
        # reconciliation.  A problematic batch falls back to the established
        # per-file path so one unstable/unreadable file cannot poison its peers.
        digests: dict[str, Digest] = {}
        digest_batch_size = 500
        started = time.perf_counter()
        for start in range(0, len(discovered), digest_batch_size):
            batch = discovered[start : start + digest_batch_size]
            state.digest_batches += 1
            try:
                info = self.file_store.digest_many_info(
                    ((item.path, item.rel) for item in batch),
                    workspace=self.workspace,
                )
            except (OSError, UnstableFileError):
                state.failed_digest_batches += 1
                continue
            for rel, (digest, _executable) in info.items():
                digests[rel] = digest

        digested = time.perf_counter()
        reuse_rows = self.store.file_reuse_rows(state.present)
        loaded = time.perf_counter()
        with self.store.bulk_file_writes(batch_size=32, on_commit=publish_persisted):
            for item in discovered:
                self._sync_index_file(
                    item=item,
                    base=base,
                    warnings=warnings,
                    state=state,
                    digest=digests.get(item.rel),
                    row=reuse_rows.get(item.rel),
                )
        state.digest_seconds = digested - started
        state.reuse_row_seconds = loaded - digested
        state.reconciliation_seconds = time.perf_counter() - loaded
        return state

    def _sync_finalize_identity(
        self,
        *,
        changed: bool,
        identity_generation_before: int | None,
        warnings: list[str],
    ) -> _SyncIdentity:
        """Seal workspace and observation identities after repository rows are stable."""
        fingerprint = self._workspace_fingerprint_from_store()
        if self.store.meta("workspace_fingerprint") != fingerprint:
            changed = True
        generation = (
            self.store.bump_generation() if changed else self.store.generation()
        )
        observation_after = self._observation_source.observe()
        identity_generation_after = (
            None if observation_after is None else observation_after.generation
        )
        identity_generation = (
            identity_generation_before
            if identity_generation_before is not None
            and identity_generation_before == identity_generation_after
            else None
        )
        if (
            identity_generation_before is not None
            and identity_generation_after is not None
            and identity_generation_before != identity_generation_after
        ):
            warnings.append(
                "identity observation generation changed during CodeMap sync; freshness remains unproven"
            )
        self.store.set_meta("workspace_fingerprint", fingerprint)
        self.store.set_meta(
            "identity_generation",
            "" if identity_generation is None else str(identity_generation),
        )
        self.store.set_meta("last_sync_unix", str(time.time()))
        self.store.set_meta("artifact_db", str(self.artifacts.db_path))
        return _SyncIdentity(generation, fingerprint, identity_generation)

    def _sync_refresh_python_import_roots(
        self,
        discovered: Sequence[_DiscoveredFile],
        *,
        full: bool,
        requested_paths: Sequence[str],
    ) -> PythonImportRoots | None:
        """Refresh packaging-derived import roots from admitted visible manifests."""
        if full:
            pyprojects = tuple(
                item.path
                for item in discovered
                if item.rel.endswith("pyproject.toml")
                and item.visibility is not EvidenceVisibility.DENY
            )
        # A subtree change can expose a manifest or retire an existing root
        # without an explicit edit to pyproject.toml.
        elif any(item.rel.endswith("pyproject.toml") for item in discovered) or any(
            rel.endswith("pyproject.toml")
            or (
                self._python_import_roots
                and _sorted_paths_under(self._python_import_roots, rel)
            )
            for rel in requested_paths
        ):
            pyprojects = self.files.visible_manifests("pyproject.toml")
        else:
            return None
        observed = observe_python_import_roots(
            self.workspace, pyprojects, self.file_store
        )
        self._python_import_roots = observed.roots
        return observed

    def _extend_discovered_from_roots(
        self,
        discovered: list[_DiscoveredFile],
        *,
        roots: Sequence[str],
        seen: set[str],
    ) -> None:
        for root in sorted(roots):
            for item in self._discover_subtree(root):
                if item.rel in seen:
                    continue
                discovered.append(item)
                seen.add(item.rel)

    def _python_reprojection_paths(
        self,
        previous_roots: set[str],
        current_roots: set[str],
    ) -> set[str]:
        affected: set[str] = set()
        for root in sorted(previous_roots ^ current_roots):
            affected.update(self.store.paths_under(root))
        return affected

    def _sync_refresh_python_projection(
        self,
        discovered: list[_DiscoveredFile],
        *,
        full: bool,
        requested_paths: Sequence[str],
    ) -> _PythonRootRefresh:
        """Re-index persisted Python files whose import identity changed with packaging authority."""
        previous_roots = self._python_import_roots
        observed = self._sync_refresh_python_import_roots(
            discovered, full=full, requested_paths=requested_paths
        )
        if full or tuple(previous_roots) == tuple(self._python_import_roots):
            return _PythonRootRefresh(previous_roots, observed)
        seen = {item.rel for item in discovered}
        previous = set(previous_roots)
        current = set(self._python_import_roots)

        self._extend_discovered_from_roots(
            discovered,
            roots=tuple(current - previous),
            seen=seen,
        )
        affected_rows = self.store.file_rows(
            self._python_reprojection_paths(previous, current)
        )
        stale_missing: set[str] = set()
        for rel, row in affected_rows.items():
            if not rel.endswith((".py", ".pyi")):
                continue
            if row.get("module_name") == _module_name(rel, self._python_import_roots):
                continue
            if not (self.workspace / rel).exists():
                stale_missing.add(rel)
                continue
            self._extend_discovered_from_roots(
                discovered,
                roots=(rel,),
                seen=seen,
            )
        return _PythonRootRefresh(
            previous_roots,
            observed,
            self.store.delete_paths(stale_missing) if stale_missing else 0,
        )

    def _recheck_python_projection(self, projection: _PythonRootRefresh) -> None:
        if projection.observation is None:
            return
        try:
            projection.observation.recheck(self.files, self.file_store)
        except UnstableFileError:
            # The publication transaction rolls back persisted rows. Restore the
            # matching in-memory roots so a failed read cannot leak new authority.
            self._python_import_roots = projection.previous_roots
            raise

    def _require_expected_generation(self, expected: int | None) -> int:
        """Check caller authority while the publication transaction owns the writer."""
        generation = self.store.generation()
        if expected is not None and generation != expected:
            raise RuntimeError(
                "CodeMap generation changed before expected decision session "
                f"({expected} -> {generation})"
            )
        return generation

    def sync(
        self,
        paths: Iterable[str | Path] | None = None,
        *,
        expected_generation: int | None = None,
        include_base_snapshot: bool = True,
    ) -> SyncResult:
        """Publish the current index, optionally accounting for Git base reuse.

        Git only nominates reuse for reporting and clean snapshot publication.
        Discovery, digest checks and artifact admission run in either mode.
        """
        # A semantic policy change changes both negative and positive admission.
        # Discover without a path bound so newly denied rows retire and
        # newly admitted paths are discovered from the same authority cut.
        if self.files.refresh_policy():
            paths = None
        conformance = self._analysis_scope_conformance()
        started = time.perf_counter()
        warnings: list[str] = []
        # One BEGIN IMMEDIATE owns both cross-process writer admission and the
        # publication boundary. WAL readers continue to see the previously
        # complete generation until rows + generation + COMPLETE commit together.
        with self.store.publication_transaction():
            self._require_expected_generation(expected_generation)
            # Compare with the scope held by this writer. A different parser
            # can invalidate reverse evidence outside the requested paths.
            if (
                paths is not None
                and self._persisted_analysis_scope_requires_full_discovery(conformance)
            ):
                paths = None
            removed = self._reconcile_persisted_analysis_scope(conformance)
            identity_generation_before = getattr(
                self._observation_source.observe(), "generation", None
            )
            discovery = self._sync_discovery(paths, warnings)
            python = self._sync_refresh_python_projection(
                discovery.files,
                full=discovery.full,
                requested_paths=discovery.requested_paths,
            )
            removed += python.removed
            preflight = self._preflight_from_discovered(
                discovery.files, discovery.counts
            )
            cache_state = self._sync_begin_build(
                discovered=discovery.files,
                full=discovery.full,
                requested_paths=discovery.requested_paths,
                preflight=preflight,
            )
            base = self._sync_base_snapshot(
                full=discovery.full and include_base_snapshot
            )
            state = self._sync_index_discovered(
                discovered=discovery.files,
                base=base,
                warnings=warnings,
            )
            removed += self._sync_remove_stale_paths(
                full=discovery.full,
                present=state.present,
                discovered=discovery.files,
                requested_paths=discovery.requested_paths,
            )
            self._recheck_python_projection(python)
            if self._publish_discovery_scope(discovery.full, conformance.identity):
                state.changed = True
            identity = self._sync_finalize_identity(
                changed=state.changed or bool(removed),
                identity_generation_before=identity_generation_before,
                warnings=warnings,
            )
            self._sync_write_base_snapshot(
                full=discovery.full,
                base_identity=base.identity,
                overlay_paths=base.overlay_paths,
                skipped=state.skipped,
            )
            elapsed = time.perf_counter() - started
            economics = self._sync_economics(
                cache_state=cache_state,
                elapsed=elapsed,
                discovery=discovery,
                source_bytes=int(cast("int", preflight.get("source_bytes") or 0)),
                state=state,
            )
            self.store.set_meta_many(
                {
                    "sync.build_state": "COMPLETE",
                    "sync.completed_unix": str(time.time()),
                    "sync.persisted_file_writes": str(state.persisted_file_writes),
                    "sync.economics": json.dumps(
                        economics, sort_keys=True, separators=(",", ":")
                    ),
                }
            )
            return SyncResult(
                generation=identity.generation,
                discovered=len(discovery.files),
                indexed=state.indexed,
                reused_artifacts=state.reused,
                parsed_artifacts=state.parsed,
                removed=removed,
                skipped=state.skipped,
                parse_errors=state.parse_errors,
                seconds=elapsed,
                workspace_fingerprint=identity.fingerprint,
                identity_generation=identity.identity_generation,
                derived_surfaces_changed=state.derived_changed,
                derived_surfaces_preserved=state.derived_preserved,
                semantic_invalidation_shields=state.semantic_shields,
                base_snapshot_reused=state.base_snapshot_reused,
                base_identity=base.identity,
                overlay_paths=(
                    None if base.overlay_paths is None else len(base.overlay_paths)
                ),
                overlay_observation=base.overlay_observation,
                warnings=tuple(warnings),
                preflight=preflight,
                economics=economics,
                build_state="COMPLETE",
            )

    def clean(self, *, shared_artifacts: bool = False) -> dict[str, object]:
        workspace_before = self.store.clear()
        artifacts_removed = self.artifacts.clear() if shared_artifacts else 0
        return {
            "schema": "hashmarks.codemap-clean.v1",
            "workspace": str(self.workspace),
            "workspace_rows": workspace_before,
            "shared_artifacts_removed": artifacts_removed,
            "shared_artifact_db": str(self.artifacts.db_path),
        }

    @property
    def artifact_db_path(self) -> Path:
        return self.artifacts.db_path

    def publication_binding(self) -> tuple[int, str | None]:
        generation = self.store.generation()
        fingerprint = self.store.meta("workspace_fingerprint")
        if generation != self.store.generation():
            raise RuntimeError(
                "CodeMap generation changed during publication observation"
            )
        return generation, fingerprint

    def status(self) -> dict[str, object]:
        """Report index-owned publication/build facts without native qualification."""
        with self.store.read_snapshot():
            return self._status_snapshot()

    def _status_snapshot(self) -> dict[str, object]:
        generation = self.store.generation()
        last_sync = self.store.meta("last_sync_unix")
        economics = self.store.meta("sync.economics")
        facts: dict[str, object] = {
            "schema": "hashmarks.codemap-index-status.v1",
            "workspace": str(self.workspace),
            "state_dir": str(self.store.db_path.parent),
            "generation": generation,
            "workspace_fingerprint": self.store.meta("workspace_fingerprint"),
            "last_sync_unix": None if last_sync is None else float(last_sync or 0),
            "artifact_db": str(self.artifact_db_path),
            "artifact_count": self.artifacts.count(),
            "build": self._codemap_build_state(),
            "last_index_economics": json.loads(economics) if economics else None,
            **self.store.stats(),
        }
        if generation != self.store.generation():
            raise RuntimeError(
                "CodeMap generation changed during index status observation"
            )
        return facts

    def derived_graph(self, path: str | None = None) -> dict[str, object]:
        """Observe derived index nodes under one published generation."""
        self.ensure_ready()
        normalized = (
            None if path is None else normalize_relative_path(path, allow_root=False)
        )
        if normalized is not None:
            self.reconcile_path(normalized)
        generation = self.store.generation()
        nodes = self.store.derived_nodes(normalized)
        if generation != self.store.generation():
            raise RuntimeError(
                "CodeMap generation changed during derived graph observation"
            )
        return {
            "schema": DERIVED_GRAPH_SCHEMA,
            "generation": generation,
            "path": normalized,
            "nodes": nodes,
        }

    def watch_continuity(self) -> WatchContinuityRecord | None:
        return WatchContinuityRecord.from_json(
            self.store.meta(WATCH_CONTINUITY_META, "") or ""
        )

    def is_current(self, relpath: str) -> bool:
        """Return whether durable file evidence still matches current workspace bytes."""
        rel = normalize_relative_path(relpath, allow_root=False)
        row = self.store.file_row(rel)
        try:
            if row is None:
                return False
            member = self.files._regular_member(rel, max_bytes=self.max_index_bytes)
            if member is None or member.visibility.value != row["evidence_visibility"]:
                return False
            actual = self.file_store.digest(
                member.path, workspace=self.workspace, relative_path=rel, force=True
            ).hash
        except OSError:
            return False
        return not self.files._policy_changed(member) and actual == row["file_digest"]

    def needs_reconcile(self, relpath: str) -> bool:
        rel = normalize_relative_path(relpath, allow_root=False)
        row = self.store.reconciliation_row(rel)
        costs = current_reconciliation_costs.get()
        start = time.perf_counter_ns() if costs is not None else 0
        member = self.files._regular_member(rel, max_bytes=self.max_index_bytes)
        if costs is not None:
            costs.checks += 1
            costs.admission_ns += time.perf_counter_ns() - start
        if member is None:
            return row is not None
        language = _language_for_path(member.path)
        if self.files._policy_changed(member):
            return True
        if language is None:
            return False
        start = time.perf_counter_ns() if costs is not None else 0
        digest = self.file_store.digest(
            member.path, workspace=self.workspace, relative_path=rel
        )
        if costs is not None:
            costs.digests += 1
            now = time.perf_counter_ns()
            costs.digest_ns += now - start
            start = now
        expected_artifact = artifact_key_for(
            digest.hash,
            language,
            range_provider=self.range_provider,
            path=rel,
        )
        module_name = _module_name(rel, self._python_import_roots) or ""
        if costs is not None:
            costs.artifact_ns += time.perf_counter_ns() - start
        return not (
            row is not None
            and self._sync_file_reusable(
                rel,
                row,
                digest_hash=digest.hash,
                expected_artifact=expected_artifact,
                visibility=member.visibility,
                module_name=module_name,
            )
            and not self.files._policy_changed(member)
        )

    def reconcile_path(
        self, relpath: str, *related: str, expected_generation: int | None = None
    ) -> int:
        """Reconcile selected members unless the discovery scope itself changed."""
        members = tuple(
            dict.fromkeys(
                normalize_relative_path(path, allow_root=False)
                for path in (relpath, *related)
            )
        )
        if any(
            Path(rel).name == "pyproject.toml"
            or self.files.discovery_prefix(rel) != rel
            for rel in members
        ) or self._persisted_analysis_scope_requires_full_discovery(
            self._analysis_scope_conformance()
        ):
            # Scope changes must publish the generation the next read will use.
            return self.sync(
                members, expected_generation=expected_generation
            ).generation
        with self.store.publication_transaction():
            generation = self._require_expected_generation(expected_generation)
            changed = False
            for rel in members:
                if self._reconcile_member(rel):
                    changed = True
            if not changed:
                return generation
            # A bounded member write cannot certify the other rows. If its
            # scope differs, neither the old nor the new scope covers the map.
            previous = self.store.meta("analysis_scope_conformance_identity", "")
            if previous and previous != self._analysis_scope_conformance().identity:
                self.store.set_meta_many(
                    {
                        "analysis_scope_conformance_identity": "",
                        "analysis_scope_conformance_payload": "",
                    }
                )
            self.store.bump_generation()
            self.store.set_meta(
                "workspace_fingerprint", self._workspace_fingerprint_from_store()
            )
            return self.store.generation()

    def _reconcile_member(self, rel: str) -> bool:
        if not self.needs_reconcile(rel):
            return False
        member = self.files._regular_member(rel, max_bytes=self.max_index_bytes)
        if member is None:
            return bool(self.store.delete_paths((rel,)))
        language = _language_for_path(member.path)
        if language is None:
            return False
        self.files._require_current_policy(member)
        digest = self.file_store.digest(
            member.path, workspace=self.workspace, relative_path=rel
        )
        self.files._require_current_policy(member)
        artifact, _ = self._parse_or_reuse(rel, member.path, language, digest.hash)
        self.files._require_current_policy(member)
        self.store.set_file(
            rel,
            artifact,
            nodes=derive_file_nodes(rel, artifact),
            module_name=_module_name(rel, self._python_import_roots),
            visibility=member.visibility,
            index_surface=self._index_surface_for_path(rel),
        )
        return True

    def _publish_discovery_scope(self, full: bool, identity: str) -> bool:
        """Publish coverage in the same transaction and generation as the rows."""
        previous = self.store.meta(_DISCOVERY_SCOPE, "") or ""
        if previous == identity or (not full and not previous):
            return False
        # A partial sync can retain the same baseline but cannot qualify a
        # different scope. A first full walk may change coverage alone.
        self.store.set_meta(_DISCOVERY_SCOPE, identity if full else "")
        return True

    def has_discovery_baseline(self) -> bool:
        """A prior full walk under this scope, independent of byte freshness."""
        baseline = self.store.meta(_DISCOVERY_SCOPE)
        return bool(baseline) and baseline == self.store.meta(
            "analysis_scope_conformance_identity"
        )

    def reconcile_new_files(self) -> None:
        """Check new files and previously observed directories that left scope."""
        if (
            not self.has_discovery_baseline()
            or self.store.meta("sync.build_state") != "COMPLETE"
        ):
            return
        raw = self.store.meta(_DIRECTORY_STAMPS)
        previous = self.files.directory_stamps(raw)
        if previous is None:
            self.sync()
            return
        current, candidates = self.files.changed_directory_members(previous)
        if current == previous:
            return
        missing = self.store.unindexed_paths(candidates)
        if any(not is_canonical_member_path(path) for path in missing):
            # Literal host names cannot safely round-trip through a scoped sync.
            self.sync()
            return
        additions = [
            rel
            for rel in missing
            if _language_for_path(self.workspace / rel) is not None
            and self.files.is_admitted(rel)
        ]
        # A directory replaced by a link can leave previously indexed children.
        # Missing hints only nominate prefixes. Scoped sync rechecks admission
        # before retiring any rows, without walking unrelated directories.
        lost = previous.keys() - current.keys() - {""}
        changed = _minimal_path_prefixes([*additions, *lost])
        if changed:
            # Never advance the daemon binding past unrelated dirty members.
            observation = self._observation_source.observe()
            if observation is not None and str(
                observation.generation
            ) != self.store.meta("identity_generation"):
                return
            if self.sync(changed).skipped:
                return
        # A failed publication must leave the previous stamps available. A
        # concurrent full discovery can supersede them while we inspect files.
        self.store.compare_and_set_meta(
            _DIRECTORY_STAMPS, expected=raw, value=json.dumps(current, sort_keys=True)
        )

    def reconcile_partial_discovery(self) -> None:
        """Complete a member-only map before a repository-wide task read."""
        if not self.has_discovery_baseline() and self.store.has_files():
            self.sync()

    def ensure_ready(
        self, *, _allow_incomplete: bool = False
    ) -> RepositoryObservation | None:
        # A durable BUILDING marker means a prior sync did not finish. Query
        # paths must not silently turn that incomplete generation into fresh
        # authority by auto-rebuilding it; the caller/execution layer decides
        # when another sync attempt is appropriate.
        if self.store.meta("sync.build_state") == "BUILDING":
            if _allow_incomplete:
                return None
            raise RuntimeError(
                "CodeMap generation is incomplete (BUILDING); run sync() before querying repository intelligence"
            )
        # Context policy is live repository admission authority, not a
        # construction-time snapshot. Stable policy checks are one exact-file
        # read; semantic changes reconcile once before persisted evidence returns.
        self._reconcile_context_policy_for_query()
        conformance = self._analysis_scope_conformance()
        if (
            self.store.meta("analysis_scope_conformance_identity", "")
            != conformance.identity
        ):
            self.sync()
            return self._observation_source.observe()
        if not self.store.has_files():
            self.sync()
            return self._observation_source.observe()
        synced_raw = self.store.meta("identity_generation", "") or ""
        observation = self._observation_source.observe()
        self._reconcile_daemon_generation(observation, synced_raw)
        return observation

    def _reconcile_daemon_generation(
        self, observation: RepositoryObservation | None, synced_raw: str
    ) -> None:
        if observation is not None and not synced_raw:
            # A daemon/barrier is now available but this map was built without
            # generation-bound freshness evidence. Reconcile in the evidence lane.
            self.sync()
            return
        if observation is None or not synced_raw:
            return
        synced = int(synced_raw)
        if observation.generation == synced:
            return
        if observation.can_incrementally_reconcile:
            self.sync(observation.dirty_paths)
            return
        self.sync()
