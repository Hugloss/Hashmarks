from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import subprocess
import threading
import time
from contextlib import AbstractContextManager, contextmanager
from operator import itemgetter
from pathlib import Path
from typing import TYPE_CHECKING, Protocol, TypedDict, cast

from hashmarks.paths import canonical_host_path
from hashmarks.sqlite_boundary import configure_sqlite_connection, sqlite_transaction

from .artifact_decode_reuse import ArtifactReads, ParsedArtifactReadReuse
from .derived import derive_file_nodes
from .model import (
    ArtifactBinding,
    EdgeRecord,
    EvidenceVisibility,
    LexicalRecord,
    ParsedArtifact,
    SymbolRecord,
    qualified_symbol_span,
)
from .store_queries import (
    WorkspaceMapQueryMixin,
    _DecodedSymbols,
    configure_symbol_indexes,
)

if TYPE_CHECKING:
    from collections.abc import Callable, Generator, Iterable, Mapping, Sequence

    from .project_graph import ProjectEdge, ProjectNode
    from .typescript_resolver import NativeFileEdge


class _NativeFileEdge(Protocol):
    @property
    def source(self) -> str: ...

    @property
    def target(self) -> str: ...

    @property
    def kind(self) -> str: ...

    @property
    def confidence(self) -> str: ...

    @property
    def producer(self) -> str: ...

    @property
    def specifier(self) -> str | None: ...


class RepositoryIndexEconomics(TypedDict):
    """Counts and surface facts returned by the canonical repository store."""

    files: int
    lexical_occurrences: int
    parse_errors: int
    surfaces: dict[str, dict[str, int]]


class WorkspaceStateMismatchError(ValueError):
    """Raised when durable CodeMap state belongs to a different workspace."""


def _shared_root() -> Path:
    if os.name == "posix":
        base = os.environ.get("XDG_CACHE_HOME")
        if base:
            return canonical_host_path(base) / "hashmarks" / "codemap"
        return canonical_host_path(Path.home() / ".cache" / "hashmarks" / "codemap")
    local = os.environ.get("LOCALAPPDATA")
    if local:
        return canonical_host_path(local) / "Hashmarks" / "codemap"
    return canonical_host_path(Path.home() / ".cache" / "hashmarks" / "codemap")


def repository_cache_key(workspace: Path) -> str:
    anchor = workspace
    try:
        completed = subprocess.run(
            ["git", "-C", str(workspace), "rev-parse", "--git-common-dir"],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            check=False,
            timeout=2,
        )
    except (OSError, subprocess.TimeoutExpired):
        completed = None
    if completed is not None and completed.returncode == 0 and completed.stdout.strip():
        value = Path(completed.stdout.strip())
        if not value.is_absolute():
            value = workspace / value
        anchor = canonical_host_path(value)
    return hashlib.sha256(os.fsencode(str(anchor))).hexdigest()[:24]


def default_artifact_db(workspace: Path) -> Path:
    return _shared_root() / repository_cache_key(workspace) / "artifacts.sqlite3"


def git_base_identity(workspace: Path) -> str | None:
    try:
        completed = subprocess.run(
            ["git", "-C", str(workspace), "rev-parse", "HEAD^{tree}"],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            check=False,
            timeout=2,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    value = completed.stdout.strip() if completed.returncode == 0 else ""
    return value or None


def default_base_snapshot(workspace: Path, base_identity: str) -> Path:
    return (
        _shared_root()
        / repository_cache_key(workspace)
        / "bases"
        / f"{base_identity}.json"
    )


def _parse_git_overlay_paths(
    output: bytes, *, state_rel: str | None = None
) -> set[str] | None:
    if not output:
        return set()
    # Missing terminator means the final record is incomplete: unknown.
    if not output.endswith(b"\0"):
        return None
    out, records = set(), output[:-1].split(b"\0")
    i = 0
    while i < len(records):
        if (i := _add_git_overlay_record(records, i, out)) is None:
            return None
    excluded = tuple(value for value in (".hashmarks", state_rel) if value)
    return {
        path
        for path in out
        if not any(path == root or path.startswith(root + "/") for root in excluded)
    }


def _add_git_overlay_record(records: list[bytes], i: int, out: set[str]) -> int | None:
    record, i = records[i], i + 1
    if not record or len(record) < 4:
        return None
    if b"R" in record[:2] or b"C" in record[:2]:
        if i >= len(records) or not records[i]:
            return None
        out.add(os.fsdecode(records[i]).replace("\\", "/"))
        i += 1
    out.add(os.fsdecode(record[3:]).replace("\\", "/"))
    return i


def git_overlay_paths(
    workspace: Path, *, state_rel: str | None = None
) -> set[str] | None:
    """Return paths that differ from HEAD, including staged/untracked/deleted paths.

    None means Git could not prove the overlay, so callers must fall back to
    ordinary filesystem hashing rather than trust a base snapshot.
    """
    try:
        completed = subprocess.run(
            [
                "git",
                "-C",
                str(workspace),
                "status",
                "--porcelain=v1",
                "-z",
                "--untracked-files=all",
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            check=False,
            timeout=5,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if completed.returncode != 0:
        return None
    return _parse_git_overlay_paths(completed.stdout, state_rel=state_rel)


def _symbol_from(value: dict[str, object]) -> SymbolRecord:
    lines = value.get("lines")
    if not isinstance(lines, list) or len(lines) != 2:
        lines = [0, 0]
    # Cache transport preserves raw coordinates for their qualification owners.
    return SymbolRecord(
        name=str(value["name"]),
        qualname=str(value["qualname"]),
        kind=str(value["kind"]),
        signature=str(value["signature"]),
        start_line=cast("int", lines[0]),
        end_line=cast("int", lines[1]),
        signature_tokens=int(cast(int, value.get("signature_tokens", 0))),
        body_tokens=int(cast(int, value.get("body_tokens", 0))),
        parent=None if value.get("parent") is None else str(value["parent"]),
        start_byte_column=cast("int | None", value.get("start_byte_column")),
        end_byte_column=cast("int | None", value.get("end_byte_column")),
    )


def _decoded_edges(
    rows: Iterable[dict[str, object]], *, binding_only: bool
) -> Generator[EdgeRecord, None, None]:
    for row in rows:
        source = None if row.get("source") is None else str(row["source"])
        kind, target = str(row["kind"]), str(row["target"])
        line = None if row.get("line") is None else int(cast(int, row["line"]))
        confidence = str(row.get("confidence", "static"))
        if not binding_only:
            yield EdgeRecord(source, kind, target, line, confidence)


def _decode_artifact(
    payload: str, *, binding_only: bool
) -> ParsedArtifact | ArtifactBinding:
    """Run every conversion even when only retaining identity fields."""
    value = json.loads(payload)
    key, digest = str(value["artifact_key"]), str(value["file_digest"])
    language, parser = str(value["language"]), str(value["parser"])
    full_tokens = int(value["full_tokens"])
    outline = str(value.get("outline", ""))
    symbols = tuple(_symbol_from(item) for item in value.get("symbols", []))
    edges = tuple(_decoded_edges(value.get("edges", []), binding_only=binding_only))
    lexical: list[LexicalRecord] = []
    for item in value.get("lexical", []):
        token, line = str(item["token"]), int(item["line"])
        if not binding_only:
            lexical.append(LexicalRecord(token, line))
    parse_error = (
        None if value.get("parse_error") is None else str(value["parse_error"])
    )
    if binding_only:
        return ArtifactBinding(key, digest, language, parser)
    return ParsedArtifact(
        artifact_key=key,
        file_digest=digest,
        language=language,
        parser=parser,
        full_tokens=full_tokens,
        outline=outline,
        symbols=symbols,
        edges=edges,
        lexical=tuple(lexical),
        parse_error=parse_error,
    )


def _stored_span(start: object, end: object) -> tuple[int, int]:
    """Prevent SQLite affinity from turning invalid producer values into spans.

    The artifact retains the original coordinates. The workspace projection keeps
    the symbol with an invalid span for its qualification owner. Both endpoints
    use zero so range queries cannot treat a partially preserved span as a match.
    """
    span = qualified_symbol_span(start, end)
    # sqlite3 binds INTEGER values as signed 64-bit numbers.
    return span if span is not None and span[1] <= 2**63 - 1 else (0, 0)


def _stored_columns(start: object, end: object) -> tuple[int | None, int | None]:
    """Keep absent columns distinct from malformed producer byte coordinates."""
    if start is None and end is None:
        return None, None
    if (
        type(start) is int
        and type(end) is int
        and 0 <= start <= 2**63 - 1
        and 0 <= end <= 2**63 - 1
    ):
        return start, end
    # The artifact retains the original values; NULL would grant whole-line
    # source authority. Source qualifies the remaining geometry against bytes.
    return -1, -1


class ArtifactStore:
    """Content-addressed parsed artifacts shared by worktrees of one repository."""

    def __init__(self, db_path: Path) -> None:
        # Validate cache configuration before creating a persistent SQLite file.
        self._decoded_reuse = ParsedArtifactReadReuse()
        self.db_path = canonical_host_path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(self.db_path, check_same_thread=False)
        configure_sqlite_connection(self._db)
        self._db.execute(
            "CREATE TABLE IF NOT EXISTS artifact (artifact_key TEXT PRIMARY KEY, payload TEXT NOT NULL, created REAL NOT NULL)"
        )
        self._db.commit()
        self._lock = threading.RLock()

    def close(self) -> None:
        with self._lock:
            self._decoded_reuse.clear()
            self._db.close()

    def get(self, key: str) -> ParsedArtifact | None:
        artifact = self._lookup(key, binding_only=False)
        assert not isinstance(artifact, ArtifactBinding)
        return artifact

    def binding(self, key: str) -> ArtifactBinding | None:
        """Read identity fields without retaining a full decode for a map hit."""
        value = self._lookup(key, binding_only=True)
        return value.binding() if isinstance(value, ParsedArtifact) else value

    def _lookup(
        self, key: str, *, binding_only: bool
    ) -> ParsedArtifact | ArtifactBinding | None:
        with self._lock:
            cached, token, row = self._decoded_reuse.lookup(
                self._db, key, binding_only=binding_only
            )
        if row is None:
            return cached
        artifact = _decode_artifact(row[0], binding_only=binding_only)
        with self._lock:
            self._decoded_reuse.retain(self._db, token, key, artifact, len(row[0]))
        return artifact

    def put(self, artifact: ParsedArtifact) -> None:
        payload = json.dumps(artifact.as_dict(), separators=(",", ":"), sort_keys=True)
        with self._lock:
            self._db.execute(
                "INSERT OR IGNORE INTO artifact (artifact_key,payload,created) VALUES (?,?,?)",
                (artifact.artifact_key, payload, time.time()),
            )
            self._db.commit()
            self._decoded_reuse.clear()

    def delete(self, key: str) -> None:
        with self._lock:
            self._db.execute("DELETE FROM artifact WHERE artifact_key=?", (key,))
            self._db.commit()
            self._decoded_reuse.clear()

    def clear(self) -> int:
        with self._lock:
            count = int(self._db.execute("SELECT COUNT(*) FROM artifact").fetchone()[0])
            self._db.execute("DELETE FROM artifact")
            self._db.commit()
            self._decoded_reuse.clear()
        return count

    def count(self) -> int:
        with self._lock:
            return int(self._db.execute("SELECT COUNT(*) FROM artifact").fetchone()[0])

    def observe_reads(self) -> AbstractContextManager[ArtifactReads]:
        return self._decoded_reuse.observe_reads()

    def decoded_reuse_economics(self) -> dict[str, int]:
        """Count served hits, decode lookups and admissions since invalidation."""
        with self._lock:
            return self._decoded_reuse.economics(self._db)


class WorkspaceMapStore(WorkspaceMapQueryMixin):
    def __init__(self, db_path: Path) -> None:
        self.db_path = canonical_host_path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(self.db_path, check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        configure_sqlite_connection(self._db)
        # Serialize schema checks and creation so a concurrent first open
        # cannot discard partially initialized tables during index creation.
        self._db.execute("BEGIN IMMEDIATE")
        if not self._schema_is_current():
            self._discard_incompatible_schema_locked()
        # executescript() commits an active transaction before running.
        # Put BEGIN IMMEDIATE inside the script so schema publication stays
        # serialized until its final COMMIT.
        self._db.executescript(
            """
            BEGIN IMMEDIATE;
            CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS file_map (
              path TEXT PRIMARY KEY,
              file_digest TEXT NOT NULL,
              artifact_key TEXT NOT NULL,
              language TEXT NOT NULL,
              module_name TEXT,
              evidence_visibility TEXT NOT NULL,
              full_tokens INTEGER NOT NULL,
              outline TEXT NOT NULL,
              parse_error TEXT,
              index_surface TEXT NOT NULL DEFAULT 'other',
              lexical_count INTEGER NOT NULL DEFAULT 0
            );
            CREATE INDEX IF NOT EXISTS file_python_package_idx
              ON file_map(substr(module_name,1,instr(module_name||'.','.')-1))
              WHERE language='python';
            CREATE TABLE IF NOT EXISTS symbol (
              path TEXT NOT NULL,
              name TEXT NOT NULL,
              qualname TEXT NOT NULL,
              kind TEXT NOT NULL,
              signature TEXT NOT NULL,
              start_line INTEGER NOT NULL,
              end_line INTEGER NOT NULL,
              signature_tokens INTEGER NOT NULL,
              body_tokens INTEGER NOT NULL,
              parent TEXT,
              start_byte_column INTEGER,
              end_byte_column INTEGER,
              PRIMARY KEY(path, qualname)
            );
            CREATE INDEX IF NOT EXISTS symbol_name_idx ON symbol(name);
            CREATE INDEX IF NOT EXISTS symbol_qualname_idx ON symbol(qualname);
            CREATE INDEX IF NOT EXISTS symbol_callable_path_idx ON symbol(path) WHERE kind IN ('function','method');
            CREATE TABLE IF NOT EXISTS edge (
              path TEXT NOT NULL,
              source TEXT,
              kind TEXT NOT NULL,
              target TEXT NOT NULL,
              target_short TEXT,
              line INTEGER,
              confidence TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS edge_target_idx ON edge(target);
            CREATE INDEX IF NOT EXISTS edge_target_short_idx ON edge(target_short);
            CREATE INDEX IF NOT EXISTS edge_target_short_path_line_idx ON edge(target_short,path,line);
            CREATE INDEX IF NOT EXISTS edge_source_idx ON edge(source);
            CREATE INDEX IF NOT EXISTS edge_path_line_idx ON edge(path,line);
            CREATE INDEX IF NOT EXISTS edge_path_source_line_idx ON edge(path,source,line);
            CREATE INDEX IF NOT EXISTS edge_call_path_idx ON edge(path) WHERE kind='call';
            CREATE INDEX IF NOT EXISTS edge_import_path_idx ON edge(path) WHERE kind='import';
            CREATE TABLE IF NOT EXISTS lexical (
              path TEXT NOT NULL,
              token TEXT NOT NULL,
              line INTEGER NOT NULL,
              PRIMARY KEY(token,path,line)
            ) WITHOUT ROWID;
            CREATE INDEX IF NOT EXISTS lexical_path_idx ON lexical(path);
            CREATE TABLE IF NOT EXISTS project_node (
              project_id TEXT PRIMARY KEY,
              kind TEXT NOT NULL,
              root TEXT NOT NULL,
              manifest TEXT NOT NULL,
              producer TEXT NOT NULL,
              metadata TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS project_node_root_idx ON project_node(root);
            CREATE TABLE IF NOT EXISTS project_edge (
              source TEXT NOT NULL,
              target TEXT NOT NULL,
              kind TEXT NOT NULL,
              confidence TEXT NOT NULL,
              producer TEXT NOT NULL,
              PRIMARY KEY(source,target,kind,producer)
            );
            CREATE INDEX IF NOT EXISTS project_edge_target_idx ON project_edge(target);
            CREATE TABLE IF NOT EXISTS native_definition (
              path TEXT NOT NULL,
              symbol TEXT NOT NULL,
              display_name TEXT NOT NULL,
              line INTEGER NOT NULL,
              end_line INTEGER NOT NULL,
              producer TEXT NOT NULL,
              relationships_json TEXT NOT NULL DEFAULT '[]',
              relationships_truncated INTEGER NOT NULL DEFAULT 0,
              PRIMARY KEY(path,symbol,line,producer)
            );
            CREATE INDEX IF NOT EXISTS native_definition_name_idx ON native_definition(display_name);
            CREATE TABLE IF NOT EXISTS native_edge (
              path TEXT NOT NULL,
              source TEXT,
              target_symbol TEXT NOT NULL,
              target_name TEXT NOT NULL,
              line INTEGER NOT NULL,
              producer TEXT NOT NULL,
              occurrence_metadata_json TEXT,
              PRIMARY KEY(path,target_symbol,line,producer)
            );
            CREATE INDEX IF NOT EXISTS native_edge_target_idx ON native_edge(target_name);
            CREATE TABLE IF NOT EXISTS native_file_edge (
              source TEXT NOT NULL,
              target TEXT NOT NULL,
              kind TEXT NOT NULL,
              confidence TEXT NOT NULL,
              producer TEXT NOT NULL,
              specifier TEXT,
              PRIMARY KEY(source,target,kind,producer)
            );
            CREATE INDEX IF NOT EXISTS native_file_edge_target_idx ON native_file_edge(target);
            CREATE TABLE IF NOT EXISTS derived_node (
              node_id TEXT PRIMARY KEY,
              path TEXT NOT NULL,
              kind TEXT NOT NULL,
              identity TEXT NOT NULL,
              dependencies TEXT NOT NULL,
              input_identities TEXT NOT NULL,
              producer TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS derived_node_path_idx ON derived_node(path);
            CREATE INDEX IF NOT EXISTS derived_node_kind_idx ON derived_node(kind);
            CREATE INDEX IF NOT EXISTS derived_node_identity_idx ON derived_node(identity);
            COMMIT;
            """
        )
        configure_symbol_indexes(self._db)
        self._lock = threading.RLock()
        # Process-local diagnostics for repository-read amplification. These
        # counters are observational only and are never persisted as authority.
        self._read_counters: dict[str, int] = {}
        self._decoded_symbols: _DecodedSymbols | None = None
        self._bulk_file_write_batch_size = 0
        self._bulk_file_write_count = 0
        self._bulk_file_write_committed = 0
        self._bulk_file_write_on_commit: Callable[[int], None] | None = None
        self._publication_transaction_active = False
        self._read_snapshot_active = False

    @contextmanager
    def read_snapshot(self) -> Generator[None, None, None]:
        """Observe one committed workspace publication without blocking WAL writers.

        Nested reads share this connection's snapshot. A status observation must
        not join an unpublished write transaction or mutate the selected rows.
        """
        with self._lock:
            if self._read_snapshot_active:
                yield
                return
            if self._db.in_transaction:
                raise RuntimeError(
                    "cannot start CodeMap read snapshot inside a transaction"
                )
            query_only = int(self._db.execute("PRAGMA query_only").fetchone()[0])
            self._db.execute("PRAGMA query_only=ON")
            try:
                self._db.execute("BEGIN")
                self._read_snapshot_active = True
                yield
            finally:
                try:
                    if self._db.in_transaction:
                        self._db.execute("ROLLBACK")
                finally:
                    self._read_snapshot_active = False
                    self._db.execute(f"PRAGMA query_only={query_only}")

    @contextmanager
    def publication_transaction(self) -> Generator[None, None, None]:
        """Own one atomic, cross-process CodeMap generation publication.

        BEGIN IMMEDIATE serializes writers while WAL keeps the previously
        committed generation readable. Repository rows, retained enrichment,
        generation metadata, and publication status become visible together at
        commit; interruption rolls the whole candidate generation back instead
        of exposing partial authority.
        """

        with self._lock:
            if self._publication_transaction_active or self._db.in_transaction:
                raise RuntimeError(
                    "nested CodeMap publication transactions are not supported"
                )
            self._db.execute("BEGIN IMMEDIATE")
            self._publication_transaction_active = True
            committed = False
            try:
                yield
                self._db.execute("COMMIT")
                committed = True
            finally:
                if not committed and self._db.in_transaction:
                    self._db.execute("ROLLBACK")
                self._publication_transaction_active = False

    def _count_read(self, name: str) -> None:
        self._read_counters[name] = self._read_counters.get(name, 0) + 1

    def reset_read_counters(self) -> None:
        self._read_counters.clear()

    def read_counters(self) -> dict[str, int]:
        return dict(self._read_counters)

    def _begin_bulk_file_writes(
        self, batch_size: int, on_commit: Callable[[int], None] | None
    ) -> None:
        if batch_size < 1:
            raise ValueError("batch_size must be >= 1")
        with self._lock:
            if self._bulk_file_write_batch_size:
                raise RuntimeError("nested bulk file writes are not supported")
            if self._db.in_transaction and not self._publication_transaction_active:
                raise RuntimeError("cannot start bulk file writes inside a transaction")
            self._bulk_file_write_batch_size = batch_size
            self._bulk_file_write_count = 0
            self._bulk_file_write_committed = 0
            self._bulk_file_write_on_commit = on_commit

    def _clear_bulk_file_write_state(self) -> None:
        self._bulk_file_write_batch_size = 0
        self._bulk_file_write_count = 0
        self._bulk_file_write_on_commit = None

    def _rollback_bulk_file_writes(self) -> None:
        with self._lock:
            try:
                if self._db.in_transaction and not self._publication_transaction_active:
                    self._db.execute("ROLLBACK")
            finally:
                self._clear_bulk_file_write_state()

    def _commit_bulk_file_writes(self) -> None:
        with self._lock:
            try:
                if self._db.in_transaction:
                    pending = self._bulk_file_write_count
                    if not self._publication_transaction_active:
                        self._db.execute("COMMIT")
                    self._bulk_file_write_committed += pending
                    callback = self._bulk_file_write_on_commit
                    if callback is not None and pending:
                        callback(self._bulk_file_write_committed)
            finally:
                self._clear_bulk_file_write_state()

    @contextmanager
    def bulk_file_writes(
        self, *, batch_size: int = 32, on_commit: Callable[[int], None] | None = None
    ) -> Generator[None, None, None]:
        """Batch file writes without weakening generation publication authority.

        Standalone callers retain bounded commits. During CodeMap sync, the
        enclosing publication transaction owns commit/rollback so no file batch
        becomes visible before the complete generation is published.
        """
        self._begin_bulk_file_writes(batch_size, on_commit)
        try:
            yield
        except Exception:
            self._rollback_bulk_file_writes()
            raise
        else:
            self._commit_bulk_file_writes()

    _CURRENT_TABLES = frozenset(
        {
            "meta",
            "file_map",
            "symbol",
            "edge",
            "lexical",
            "project_node",
            "project_edge",
            "native_definition",
            "native_edge",
            "native_file_edge",
            "derived_node",
        }
    )

    @staticmethod
    def _column_names(db: sqlite3.Connection, table: str) -> tuple[str, ...]:
        return tuple(
            str(row[1]) for row in db.execute(f"PRAGMA table_info({table})").fetchall()
        )

    def _schema_is_current(self) -> bool:
        """Accept only the current generated CodeMap schema; old cache shapes are disposable."""
        tables = {
            str(row[0])
            for row in self._db.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
            ).fetchall()
        }
        if not tables:
            return True
        if tables != self._CURRENT_TABLES or self._column_names(self._db, "symbol") != (
            "path",
            "name",
            "qualname",
            "kind",
            "signature",
            "start_line",
            "end_line",
            "signature_tokens",
            "body_tokens",
            "parent",
            "start_byte_column",
            "end_byte_column",
        ):
            return False
        if self._column_names(self._db, "native_definition") != (
            "path",
            "symbol",
            "display_name",
            "line",
            "end_line",
            "producer",
            "relationships_json",
            "relationships_truncated",
        ) or self._column_names(self._db, "native_edge") != (
            "path",
            "source",
            "target_symbol",
            "target_name",
            "line",
            "producer",
            "occurrence_metadata_json",
        ):
            return False
        if self._column_names(self._db, "edge") != (
            "path",
            "source",
            "kind",
            "target",
            "target_short",
            "line",
            "confidence",
        ):
            return False
        if self._column_names(self._db, "file_map") != (
            "path",
            "file_digest",
            "artifact_key",
            "language",
            "module_name",
            "evidence_visibility",
            "full_tokens",
            "outline",
            "parse_error",
            "index_surface",
            "lexical_count",
        ):
            return False
        row = self._db.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='lexical'"
        ).fetchone()
        shape = "" if row is None else "".join(str(row[0] or "").lower().split())
        return "withoutrowid" in shape and "primarykey(token,path,line)" in shape

    def _discard_incompatible_schema_locked(self) -> None:
        """Discard generated state while the caller owns SQLite writer authority."""
        if self._schema_is_current():
            return
        rows = self._db.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
        ).fetchall()
        for row in rows:
            name = str(row[0]).replace('"', '""')
            self._db.execute(f'DROP TABLE "{name}"')

    def _discard_incompatible_schema(self) -> None:
        """Discard generated CodeMap state instead of migrating historical local schemas."""
        with sqlite_transaction(self._db, begin="BEGIN IMMEDIATE"):
            self._discard_incompatible_schema_locked()

    def bind_workspace(
        self,
        workspace: str | Path,
        *,
        allow_unbound_existing: bool = False,
    ) -> None:
        """Bind this durable CodeMap state to exactly one canonical workspace.

        A fresh state directory may be claimed once. Existing unbound state is
        only adoptable when the caller can prove ownership structurally (for
        example because the state directory lives inside that workspace).
        """

        canonical = str(canonical_host_path(workspace))
        key = "state.workspace"
        with self._lock:
            if self._db.in_transaction:
                raise RuntimeError("cannot bind workspace inside an active transaction")
            with sqlite_transaction(self._db, begin="BEGIN IMMEDIATE"):
                row = self._db.execute(
                    "SELECT value FROM meta WHERE key=?", (key,)
                ).fetchone()
                if row is not None:
                    bound = str(row[0])
                    if bound != canonical:
                        raise WorkspaceStateMismatchError(
                            "CodeMap state directory is already bound to a different workspace: "
                            f"{bound!r} != {canonical!r}"
                        )
                    return

                existing = (
                    self._db.execute("SELECT 1 FROM file_map LIMIT 1").fetchone()
                    is not None
                    or self._db.execute("SELECT 1 FROM meta LIMIT 1").fetchone()
                    is not None
                )
                if existing and not allow_unbound_existing:
                    raise WorkspaceStateMismatchError(
                        "existing external CodeMap state is not workspace-bound; "
                        "remove or clean that state directory before reusing it"
                    )
                self._db.execute(
                    "INSERT INTO meta(key,value) VALUES (?,?)",
                    (key, canonical),
                )

    def close(self) -> None:
        with self._lock:
            self._decoded_symbols = None
            self._db.close()

    def meta(self, key: str, default: str | None = None) -> str | None:
        with self._lock:
            row = self._db.execute(
                "SELECT value FROM meta WHERE key=?", (key,)
            ).fetchone()
        return default if row is None else str(row[0])

    def meta_items(self, *, prefix: str = "") -> list[tuple[str, str]]:
        with self._lock:
            if prefix:
                rows = self._db.execute(
                    "SELECT key,value FROM meta WHERE key LIKE ? ORDER BY key",
                    (prefix + "%",),
                ).fetchall()
            else:
                rows = self._db.execute(
                    "SELECT key,value FROM meta ORDER BY key"
                ).fetchall()
        return [(str(row[0]), str(row[1])) for row in rows]

    def set_meta(self, key: str, value: str) -> None:
        with self._lock:
            owns_transaction = not self._db.in_transaction
            self._db.execute(
                "INSERT INTO meta(key,value) VALUES (?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (key, value),
            )
            if owns_transaction:
                self._db.commit()

    def compare_and_set_meta(
        self, key: str, *, expected: str | None, value: str
    ) -> bool:
        """Atomically replace one metadata value only from the expected authority."""

        with self._lock:
            if self._db.in_transaction:
                raise RuntimeError(
                    "cannot compare-and-set metadata inside an active transaction"
                )
            with sqlite_transaction(self._db, begin="BEGIN IMMEDIATE"):
                row = self._db.execute(
                    "SELECT value FROM meta WHERE key=?", (key,)
                ).fetchone()
                current = None if row is None else str(row[0])
                if current != expected:
                    return False
                self._db.execute(
                    "INSERT INTO meta(key,value) VALUES (?,?) "
                    "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                    (key, value),
                )
                return True

    def set_meta_many(self, values: dict[str, str]) -> None:
        if not values:
            return
        with self._lock:
            if self._db.in_transaction and not self._publication_transaction_active:
                raise RuntimeError(
                    "cannot publish sync metadata inside an active transaction"
                )
            owns_transaction = not self._db.in_transaction
            self._db.executemany(
                "INSERT INTO meta(key,value) VALUES (?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                list(values.items()),
            )
            if owns_transaction:
                self._db.commit()

    def generation(self) -> int:
        return int(self.meta("generation", "0") or 0)

    def bump_generation(self) -> int:
        """Atomically advance the durable CodeMap generation.

        Generation is shared durable state. Keep the read-modify-write under
        the active publication authority, or acquire one standalone SQLite
        writer transaction when called outside CodeMap sync.
        """

        def bump_locked() -> int:
            row = self._db.execute(
                "SELECT value FROM meta WHERE key='generation'"
            ).fetchone()
            value = int(row[0]) + 1 if row is not None else 1
            self._db.execute(
                "INSERT INTO meta(key,value) VALUES ('generation',?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (str(value),),
            )
            return value

        with self._lock:
            if self._publication_transaction_active:
                return bump_locked()
            if self._db.in_transaction:
                raise RuntimeError(
                    "cannot bump generation inside an active transaction"
                )
            with sqlite_transaction(self._db, begin="BEGIN IMMEDIATE"):
                return bump_locked()

    def file_row(self, path: str) -> sqlite3.Row | None:
        self._count_read("file_row")
        with self._lock:
            return self._db.execute(
                "SELECT * FROM file_map WHERE path=?", (path,)
            ).fetchone()

    def has_files(self) -> bool:
        """Cheap readiness probe; avoids full-table COUNTs on query hot paths."""
        with self._lock:
            return (
                self._db.execute("SELECT 1 FROM file_map LIMIT 1").fetchone()
                is not None
            )

    def file_rows(self, paths: Iterable[str]) -> dict[str, dict]:
        unique = sorted({str(path) for path in paths if path})
        if not unique:
            return {}
        self._count_read("file_rows")
        result: dict[str, dict] = {}
        with self._lock:
            for start in range(0, len(unique), 500):
                chunk = unique[start : start + 500]
                self._count_file_batch("file_row_batches", len(chunk))
                placeholders = ",".join("?" for _ in chunk)
                rows = self._db.execute(
                    f"SELECT * FROM file_map WHERE path IN ({placeholders})",
                    tuple(chunk),
                ).fetchall()
                result.update({str(row["path"]): dict(row) for row in rows})
        return result

    def paths(self) -> set[str]:
        with self._lock:
            return {
                str(row[0]) for row in self._db.execute("SELECT path FROM file_map")
            }

    def paths_named(self, filename: str) -> tuple[str, ...]:
        """Return indexed basename candidates without rediscovering the workspace."""
        suffix = "/" + filename
        with self._lock:
            return tuple(
                str(row[0])
                for row in self._db.execute(
                    "SELECT path FROM file_map WHERE path=? OR substr(path, -?)=? ORDER BY path",
                    (filename, len(suffix), suffix),
                )
            )

    def _finish_file_write(self, *, bulk_write: bool, owns_transaction: bool) -> None:
        if not bulk_write:
            if owns_transaction:
                self._db.execute("COMMIT")
            return
        self._bulk_file_write_count += 1
        if self._bulk_file_write_count < self._bulk_file_write_batch_size:
            return
        committed = self._bulk_file_write_count
        if not self._publication_transaction_active:
            self._db.execute("COMMIT")
        self._bulk_file_write_committed += committed
        self._bulk_file_write_count = 0
        callback = self._bulk_file_write_on_commit
        if callback is not None:
            callback(self._bulk_file_write_committed)

    def set_file(
        self,
        path: str,
        artifact: ParsedArtifact,
        *,
        module_name: str | None,
        visibility: EvidenceVisibility,
        index_surface: str = "other",
    ) -> dict[str, tuple[str, ...]]:
        new_nodes = derive_file_nodes(path, artifact)
        old_nodes = {row["kind"]: row for row in self.derived_nodes(path)}
        changed_kinds = tuple(
            node.kind
            for node in new_nodes
            if old_nodes.get(node.kind, {}).get("identity") != node.identity
        )
        preserved_kinds = tuple(
            node.kind
            for node in new_nodes
            if old_nodes.get(node.kind, {}).get("identity") == node.identity
        )
        shielded_kinds = tuple(
            node.kind
            for node in new_nodes
            if old_nodes.get(node.kind, {}).get("identity") == node.identity
            and tuple(old_nodes[node.kind].get("input_identities", ()))
            != node.input_identities
        )
        with self._lock:
            bulk_write = self._bulk_file_write_batch_size > 0
            owns_transaction = not self._db.in_transaction
            if owns_transaction:
                self._db.execute("BEGIN")
            try:
                self._db.execute("DELETE FROM symbol WHERE path=?", (path,))
                self._db.execute("DELETE FROM edge WHERE path=?", (path,))
                self._db.execute("DELETE FROM lexical WHERE path=?", (path,))
                self._db.execute("DELETE FROM derived_node WHERE path=?", (path,))
                self._db.execute(
                    """INSERT INTO file_map(path,file_digest,artifact_key,language,module_name,evidence_visibility,full_tokens,outline,parse_error,index_surface,lexical_count)
                    VALUES (?,?,?,?,?,?,?,?,?,?,?)
                    ON CONFLICT(path) DO UPDATE SET
                      file_digest=excluded.file_digest, artifact_key=excluded.artifact_key,
                      language=excluded.language, module_name=excluded.module_name,
                      evidence_visibility=excluded.evidence_visibility, full_tokens=excluded.full_tokens,
                      outline=excluded.outline, parse_error=excluded.parse_error,
                      index_surface=excluded.index_surface, lexical_count=excluded.lexical_count""",
                    (
                        path,
                        artifact.file_digest,
                        artifact.artifact_key,
                        artifact.language,
                        module_name,
                        visibility.value,
                        artifact.full_tokens,
                        artifact.outline,
                        artifact.parse_error,
                        index_surface,
                        len(artifact.lexical),
                    ),
                )
                self._db.executemany(
                    """INSERT INTO symbol(path,name,qualname,kind,signature,start_line,end_line,signature_tokens,body_tokens,parent,start_byte_column,end_byte_column)
                    VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
                    [
                        (
                            path,
                            s.name,
                            s.qualname,
                            s.kind,
                            s.signature,
                            *_stored_span(s.start_line, s.end_line),
                            s.signature_tokens,
                            s.body_tokens,
                            s.parent,
                            *_stored_columns(s.start_byte_column, s.end_byte_column),
                        )
                        for s in artifact.symbols
                    ],
                )
                self._db.executemany(
                    "INSERT INTO edge(path,source,kind,target,target_short,line,confidence) VALUES (?,?,?,?,?,?,?)",
                    [
                        (
                            path,
                            e.source,
                            e.kind,
                            e.target,
                            e.target.rsplit(".", 1)[-1],
                            e.line,
                            e.confidence,
                        )
                        for e in artifact.edges
                    ],
                )
                # Group writes by the leading key without reordering artifact evidence.
                lexical = [(path, item.token, item.line) for item in artifact.lexical]
                lexical.sort(key=itemgetter(1))
                self._db.executemany(
                    "INSERT INTO lexical(path,token,line) VALUES (?,?,?)", lexical
                )
                nodes = new_nodes
                self._db.executemany(
                    "INSERT INTO derived_node(node_id,path,kind,identity,dependencies,input_identities,producer) VALUES (?,?,?,?,?,?,?)",
                    [
                        (
                            node.node_id,
                            node.path,
                            node.kind,
                            node.identity,
                            json.dumps(list(node.dependencies), separators=(",", ":")),
                            json.dumps(
                                list(node.input_identities), separators=(",", ":")
                            ),
                            node.producer,
                        )
                        for node in nodes
                    ],
                )
                self._finish_file_write(
                    bulk_write=bulk_write, owns_transaction=owns_transaction
                )
            except Exception:
                if owns_transaction and self._db.in_transaction:
                    self._db.execute("ROLLBACK")
                self._bulk_file_write_count = 0
                raise
        return {
            "changed_kinds": changed_kinds,
            "preserved_kinds": preserved_kinds,
            "shielded_kinds": shielded_kinds,
        }

    def paths_under(self, prefix: str) -> set[str]:
        clean = prefix.strip("/")
        if not clean:
            return self.paths()
        # Repository paths use '/' as the normalized segment separator. Under
        # SQLite's BINARY ordering every descendant therefore lies in the
        # contiguous range [clean + "/", clean + "0"). Keeping the exact path
        # as a separate equality term preserves file-prefix queries while
        # letting the file_map primary-key index bound descendant reads instead
        # of rescanning it through LIKE for every requested prefix.
        lower = clean + "/"
        upper = clean + "0"
        with self._lock:
            rows = self._db.execute(
                "SELECT path FROM file_map WHERE path=? OR (path>=? AND path<?)",
                (clean, lower, upper),
            ).fetchall()
        return {str(row[0]) for row in rows}

    def delete_paths(self, paths: Iterable[str]) -> int:
        values = list(paths)
        if not values:
            return 0

        def delete_locked() -> None:
            for path in values:
                self._db.execute("DELETE FROM symbol WHERE path=?", (path,))
                self._db.execute("DELETE FROM edge WHERE path=?", (path,))
                self._db.execute("DELETE FROM lexical WHERE path=?", (path,))
                self._db.execute("DELETE FROM derived_node WHERE path=?", (path,))
                self._db.execute("DELETE FROM file_map WHERE path=?", (path,))

        with self._lock:
            if self._publication_transaction_active:
                delete_locked()
            else:
                with sqlite_transaction(self._db):
                    delete_locked()
        return len(values)

    def replace_native_file_edges(
        self, producer_prefix: str, edges: Sequence[_NativeFileEdge]
    ) -> None:
        def replace_locked() -> None:
            self._db.execute(
                "DELETE FROM native_file_edge WHERE producer LIKE ?",
                (producer_prefix + "%",),
            )
            self._db.executemany(
                "INSERT OR REPLACE INTO native_file_edge(source,target,kind,confidence,producer,specifier) VALUES (?,?,?,?,?,?)",
                [
                    (
                        edge.source,
                        edge.target,
                        edge.kind,
                        edge.confidence,
                        edge.producer,
                        edge.specifier,
                    )
                    for edge in edges
                ],
            )

        with self._lock:
            if self._publication_transaction_active:
                replace_locked()
            else:
                with sqlite_transaction(self._db):
                    replace_locked()

    def native_file_edges(self) -> list[dict]:
        with self._lock:
            rows = self._db.execute(
                "SELECT source,target,kind,confidence,producer,specifier FROM native_file_edge ORDER BY source,target"
            ).fetchall()
        return [dict(row) for row in rows]

    def native_file_edges_from(self, path: str) -> list[dict]:
        with self._lock:
            rows = self._db.execute(
                "SELECT source,target,kind,confidence,producer,specifier FROM native_file_edge WHERE source=? ORDER BY target",
                (path,),
            ).fetchall()
        return [dict(row) for row in rows]

    def replace_native_occurrences(
        self,
        producer: str,
        definitions: Sequence[Mapping[str, object]],
        edges: Sequence[Mapping[str, object]],
    ) -> None:
        def replace_locked() -> None:
            self._db.execute(
                "DELETE FROM native_definition WHERE producer=?", (producer,)
            )
            self._db.execute("DELETE FROM native_edge WHERE producer=?", (producer,))
            self._db.executemany(
                "INSERT OR REPLACE INTO native_definition(path,symbol,display_name,line,end_line,producer,relationships_json,relationships_truncated) VALUES (?,?,?,?,?,?,?,?)",
                [
                    (
                        row["path"],
                        row["symbol"],
                        row["display_name"],
                        int(cast(int, row["line"])),
                        int(cast(int, row["end_line"])),
                        producer,
                        row.get("relationships_json", "[]"),
                        int(bool(row.get("relationships_truncated", False))),
                    )
                    for row in definitions
                ],
            )
            self._db.executemany(
                "INSERT OR REPLACE INTO native_edge(path,source,target_symbol,target_name,line,producer,occurrence_metadata_json) VALUES (?,?,?,?,?,?,?)",
                [
                    (
                        row["path"],
                        row.get("source"),
                        row["target_symbol"],
                        row["target_name"],
                        int(cast(int, row["line"])),
                        producer,
                        json.dumps(
                            row["occurrence_metadata"],
                            sort_keys=True,
                            separators=(",", ":"),
                        )
                        if row.get("occurrence_metadata") is not None
                        else None,
                    )
                    for row in edges
                ],
            )

        with self._lock:
            if self._publication_transaction_active:
                replace_locked()
            else:
                with sqlite_transaction(self._db):
                    replace_locked()

    def native_definitions(self, query: str, limit: int = 100) -> list[dict]:
        q = f"%{query.lower()}%"
        with self._lock:
            rows = self._db.execute(
                "SELECT * FROM native_definition WHERE lower(display_name) LIKE ? OR lower(symbol) LIKE ? ORDER BY path,line LIMIT ?",
                (q, q, limit),
            ).fetchall()
        return [dict(row) for row in rows]

    def native_definitions_for_path(
        self,
        path: str,
        *,
        name: str,
        line: int | None = None,
        limit: int = 129,
        producer: str | None = None,
    ) -> list[dict]:
        """Bounded exact path/name definitions, optionally at one source locator."""
        conditions = ["path=?", "display_name=?"]
        parameters: list[object] = [path, name]
        if line is not None:
            conditions.append("line=?")
            parameters.append(line)
        if producer is not None:
            conditions.append("producer=?")
            parameters.append(producer)
        parameters.append(limit)
        with self._lock:
            rows = self._db.execute(
                "SELECT * FROM native_definition "
                f"WHERE {' AND '.join(conditions)} "
                "ORDER BY symbol,producer LIMIT ?",
                parameters,
            ).fetchall()
        return [dict(row) for row in rows]

    def native_definitions_for_symbol(
        self,
        symbol: str,
        *,
        producer: str,
        limit: int = 65,
        document_path: str | None = None,
    ) -> list[dict]:
        """Bounded exact SCIP definition candidates for one producer symbol."""
        scope = " AND path=?" if document_path is not None else ""
        parameters = (
            (symbol, producer, document_path, limit)
            if document_path is not None
            else (symbol, producer, limit)
        )
        with self._lock:
            rows = self._db.execute(
                "SELECT * FROM native_definition "
                f"WHERE symbol=? AND producer=?{scope} ORDER BY path,line LIMIT ?",
                parameters,
            ).fetchall()
        return [dict(row) for row in rows]

    def native_relationships_mentioning(
        self,
        symbols: list[str],
        *,
        producer: str,
        document_path: str,
        limit: int = 129,
    ) -> list[dict]:
        """Select explicit producer records, preserving their original direction."""
        if not symbols:
            return []
        placeholders = ",".join("?" for _ in symbols)
        with self._lock:
            rows = self._db.execute(
                "SELECT DISTINCT d.* FROM native_definition d, "
                "json_each(CASE WHEN json_type(d.relationships_json)='array' "
                "THEN d.relationships_json ELSE json_extract(d.relationships_json,'$.relationships') END) r "
                "WHERE d.producer=? "
                f"AND json_extract(r.value,'$.target_symbol') IN ({placeholders}) "
                "AND (json_extract(r.value,'$.target_symbol') NOT LIKE 'local %' OR d.path=?) "
                "ORDER BY d.path,d.symbol,d.line LIMIT ?",
                (producer, *symbols, document_path, limit),
            ).fetchall()
        return [dict(row) for row in rows]

    def native_refs(self, query: str, limit: int = 200) -> list[dict]:
        q = f"%{query.lower()}%"
        with self._lock:
            rows = self._db.execute(
                "SELECT * FROM native_edge WHERE lower(target_name) LIKE ? OR lower(target_symbol) LIKE ? ORDER BY path,line LIMIT ?",
                (q, q, limit),
            ).fetchall()
        return [self._native_reference_value(row) for row in rows]

    @staticmethod
    def _native_reference_value(row: sqlite3.Row) -> dict:
        value = dict(row)
        metadata = value.pop("occurrence_metadata_json")
        value["occurrence_metadata"] = (
            json.loads(metadata) if metadata is not None else None
        )
        return value

    def native_edges_from(
        self, path: str, source: str | None = None, limit: int = 200
    ) -> list[dict]:
        with self._lock:
            if source is None:
                rows = self._db.execute(
                    "SELECT * FROM native_edge WHERE path=? ORDER BY line LIMIT ?",
                    (path, limit),
                ).fetchall()
            else:
                rows = self._db.execute(
                    "SELECT * FROM native_edge WHERE path=? AND source=? ORDER BY line LIMIT ?",
                    (path, source, limit),
                ).fetchall()
        return [self._native_reference_value(row) for row in rows]

    def replace_project_graph(
        self, producer: str, nodes: Sequence[ProjectNode], edges: Sequence[ProjectEdge]
    ) -> None:
        def replace_locked() -> None:
            self._db.execute("DELETE FROM project_edge WHERE producer=?", (producer,))
            self._db.execute("DELETE FROM project_node WHERE producer=?", (producer,))
            self._db.executemany(
                "INSERT INTO project_node(project_id,kind,root,manifest,producer,metadata) VALUES (?,?,?,?,?,?)",
                [
                    (
                        node.project_id,
                        node.kind,
                        node.root,
                        node.manifest,
                        node.producer,
                        json.dumps(
                            node.metadata, sort_keys=True, separators=(",", ":")
                        ),
                    )
                    for node in nodes
                ],
            )
            self._db.executemany(
                "INSERT OR REPLACE INTO project_edge(source,target,kind,confidence,producer) VALUES (?,?,?,?,?)",
                [
                    (
                        edge.source,
                        edge.target,
                        edge.kind,
                        edge.confidence,
                        edge.producer,
                    )
                    for edge in edges
                ],
            )

        with self._lock:
            if self._publication_transaction_active:
                replace_locked()
            else:
                with sqlite_transaction(self._db):
                    replace_locked()

    def project_nodes(self) -> list[dict]:
        with self._lock:
            rows = self._db.execute(
                "SELECT project_id,kind,root,manifest,producer,metadata FROM project_node ORDER BY root,project_id"
            ).fetchall()
        out = []
        for row in rows:
            value = dict(row)
            try:
                value["metadata"] = json.loads(value["metadata"])
            except (TypeError, json.JSONDecodeError):
                value["metadata"] = {}
            out.append(value)
        return out

    def project_edges(self) -> list[dict]:
        with self._lock:
            rows = self._db.execute(
                "SELECT source,target,kind,confidence,producer FROM project_edge ORDER BY source,target,kind"
            ).fetchall()
        return [dict(row) for row in rows]

    def projects_for_path(self, path: str) -> list[dict]:
        clean = path.strip("/")
        rows = self.project_nodes()
        matches = []
        for row in rows:
            root = str(row["root"]).strip("/")
            if root in {"", "."} or clean == root or clean.startswith(root + "/"):
                matches.append(row)
        matches.sort(key=lambda row: len(str(row["root"])), reverse=True)
        return matches

    def project_dependents(
        self, project_ids: set[str], max_depth: int = 12
    ) -> set[str]:
        reverse: dict[str, set[str]] = {}
        for edge in self.project_edges():
            reverse.setdefault(str(edge["target"]), set()).add(str(edge["source"]))
        seen = set(project_ids)
        frontier = set(project_ids)
        for _ in range(max_depth):
            nxt: set[str] = set()
            for project_id in frontier:
                nxt.update(reverse.get(project_id, ()))
            nxt -= seen
            if not nxt:
                break
            seen.update(nxt)
            frontier = nxt
        return seen

    def clear(self) -> dict[str, int]:
        tables = (
            "native_file_edge",
            "native_edge",
            "native_definition",
            "project_edge",
            "project_node",
            "lexical",
            "edge",
            "symbol",
            "file_map",
        )
        with self.publication_transaction():
            before = self.stats()
            # Disposal is a publication, not a new generation namespace. Keeping
            # this counter prevents caches/read scopes from accepting an older
            # authority after clear followed by a rebuild of the same store.
            self.bump_generation()
            for table in tables:
                self._db.execute(f"DELETE FROM {table}")
            self._db.execute(
                "DELETE FROM meta WHERE key NOT IN ('state.workspace', 'generation')"
            )
        return before

    def stats(self) -> dict[str, int]:
        with self._lock:
            return {
                "files": int(
                    self._db.execute("SELECT COUNT(*) FROM file_map").fetchone()[0]
                ),
                "symbols": int(
                    self._db.execute("SELECT COUNT(*) FROM symbol").fetchone()[0]
                ),
                "edges": int(
                    self._db.execute("SELECT COUNT(*) FROM edge").fetchone()[0]
                ),
                "lexical_occurrences": int(
                    self._db.execute("SELECT COUNT(*) FROM lexical").fetchone()[0]
                ),
                "parse_errors": int(
                    self._db.execute(
                        "SELECT COUNT(*) FROM file_map WHERE parse_error IS NOT NULL"
                    ).fetchone()[0]
                ),
                "projects": int(
                    self._db.execute("SELECT COUNT(*) FROM project_node").fetchone()[0]
                ),
                "project_edges": int(
                    self._db.execute("SELECT COUNT(*) FROM project_edge").fetchone()[0]
                ),
                "native_definitions": int(
                    self._db.execute(
                        "SELECT COUNT(*) FROM native_definition"
                    ).fetchone()[0]
                ),
                "native_edges": int(
                    self._db.execute("SELECT COUNT(*) FROM native_edge").fetchone()[0]
                ),
                "native_file_edges": int(
                    self._db.execute(
                        "SELECT COUNT(*) FROM native_file_edge"
                    ).fetchone()[0]
                ),
            }

    def economics_counts_by_surface(self) -> RepositoryIndexEconomics:
        """Return exact economics from compact per-file facts, not lexical scans."""
        with self._lock:
            rows = self._db.execute(
                """SELECT index_surface,COUNT(*) files,SUM(lexical_count) lexical_occurrences,
                          SUM(CASE WHEN parse_error IS NOT NULL THEN 1 ELSE 0 END) parse_errors
                   FROM file_map GROUP BY index_surface ORDER BY index_surface"""
            ).fetchall()
        surfaces: dict[str, dict[str, int]] = {}
        files = lexical = parse_errors = 0
        for row in rows:
            count = int(row["files"] or 0)
            occurrences = int(row["lexical_occurrences"] or 0)
            errors = int(row["parse_errors"] or 0)
            files += count
            lexical += occurrences
            parse_errors += errors
            if occurrences:
                surfaces[str(row["index_surface"])] = {
                    "files_with_lexical_evidence": count,
                    "lexical_occurrences": occurrences,
                }
        return {
            "files": files,
            "lexical_occurrences": lexical,
            "parse_errors": parse_errors,
            "surfaces": surfaces,
        }

    def lexical_counts_by_path(self) -> dict[str, int]:
        """Return measured lexical occurrence counts keyed by indexed path."""
        with self._lock:
            rows = self._db.execute(
                "SELECT path,COUNT(*) n FROM lexical GROUP BY path"
            ).fetchall()
        return {str(row["path"]): int(row["n"]) for row in rows}

    def language_counts(self) -> dict[str, int]:
        with self._lock:
            rows = self._db.execute(
                "SELECT language,COUNT(*) n FROM file_map GROUP BY language ORDER BY n DESC"
            ).fetchall()
        return {str(row[0]): int(row[1]) for row in rows}

    def top_level_counts(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for path in self.paths():
            top = path.split("/", 1)[0]
            counts[top] = counts.get(top, 0) + 1
        return dict(sorted(counts.items(), key=lambda item: (-item[1], item[0])))
