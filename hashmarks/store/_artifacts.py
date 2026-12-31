from __future__ import annotations

import errno
import json
import os
import shutil
import sqlite3
import threading
import time
from collections.abc import Generator, Iterable
from contextlib import AbstractContextManager, ExitStack, closing, suppress
from pathlib import Path
from typing import cast

from hashmarks.cache_retention import (
    cache_directory_lock,
    real_directory,
    regular_file,
    safe_database,
)
from hashmarks.paths import absolute_file_path, canonical_host_path
from hashmarks.records import (
    ArtifactBinding,
    EdgeRecord,
    LexicalRecord,
    ParsedArtifact,
    SymbolRecord,
)
from hashmarks.sqlite_boundary import configure_sqlite_connection, sqlite_transaction

from ._decode_reuse import ArtifactReads, ParsedArtifactReadReuse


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


def _store_bytes(path: Path) -> int:
    return sum(
        info.st_size
        for suffix in ("", "-wal", "-shm")
        if (info := regular_file(path.with_name(path.name + suffix))) is not None
    )


def _compact(db: sqlite3.Connection, path: Path) -> None:
    # VACUUM needs space for a copy of the live rows and its journal.
    # Released pages are reusable even if another writer prevents compaction.
    free_pages = db.execute("PRAGMA freelist_count").fetchone()[0]
    if not free_pages:
        return
    pages = db.execute("PRAGMA page_count").fetchone()[0]
    size = db.execute("PRAGMA page_size").fetchone()[0]
    if shutil.disk_usage(path.parent).free > 2 * (pages - free_pages) * size:
        db.execute("VACUUM")
        db.execute("PRAGMA wal_checkpoint(TRUNCATE)")


_ARTIFACT_TABLE = "artifact (artifact_key TEXT PRIMARY KEY, payload TEXT NOT NULL, created REAL NOT NULL)"


def _expired_artifacts(db: sqlite3.Connection, cutoff: float) -> tuple[int, int, int]:
    """Validate the owned schema before counting eligible and retained rows."""
    schema = db.execute(
        "SELECT type, name, sql FROM sqlite_schema ORDER BY type, name"
    ).fetchall()
    if schema != [
        ("index", "sqlite_autoindex_artifact_1", None),
        ("table", "artifact", "CREATE TABLE " + _ARTIFACT_TABLE),
    ]:
        raise ValueError("unrecognized artifact store")
    count, size = db.execute(
        "SELECT count(*), coalesce(sum(length(CAST(payload AS BLOB))), 0) FROM artifact WHERE created<=?",
        (cutoff,),
    ).fetchone()
    total = db.execute("SELECT count(*) FROM artifact").fetchone()[0]
    return int(count), int(size), int(total)


def _require_stable_database(path: Path) -> None:
    if not real_directory(path.parent) or not safe_database(path):
        raise ValueError("unsafe artifact store path")
    for suffix in ("-wal", "-journal"):
        sidecar = regular_file(path.with_name(path.name + suffix))
        if sidecar is not None and sidecar.st_size:
            raise ValueError("artifact store has an outstanding journal")


def _cache_access_unavailable(exc: OSError | sqlite3.OperationalError) -> bool:
    if isinstance(exc, OSError):
        return exc.errno in {errno.EACCES, errno.EPERM, errno.EROFS}
    # Do not reinterpret a locked or corrupted database as an access failure.
    code = getattr(exc, "sqlite_errorcode", 0)
    return code == sqlite3.SQLITE_CANTOPEN or code & 0xFF == sqlite3.SQLITE_READONLY


class ArtifactStore:
    """Content-addressed parsed artifacts shared by worktrees of one repository."""

    def __init__(
        self,
        db_path: Path,
        *,
        defer_creation: bool = False,
        local_fallback: Path | None = None,
    ) -> None:
        # Validate cache configuration before creating a persistent SQLite file.
        self._decoded_reuse = ParsedArtifactReadReuse()
        self.db_path = canonical_host_path(db_path)
        # The engine supplies the canonical, already-admitted state parent.
        # Do not resolve the database filename through a possible symlink.
        self._local_fallback = local_fallback
        self._lock = threading.RLock()
        self._lifetime = ExitStack()
        self._connection: sqlite3.Connection | None = None
        self._closed = False
        if not defer_creation or self.db_path.exists():
            self._open()

    def _open(self) -> sqlite3.Connection:
        try:
            return self._open_selected()
        except (OSError, sqlite3.OperationalError) as exc:
            if not self._switch_to_local(exc):
                raise
            return self._open_selected()

    def _switch_to_local(self, exc: OSError | sqlite3.OperationalError) -> bool:
        if self._local_fallback is None or not _cache_access_unavailable(exc):
            return False
        # The caller supplied an already-admitted state-local cache. Close the
        # shared store (including any uncommitted write) before switching.
        self._lifetime.close()
        self._connection = None
        self._decoded_reuse.clear()
        self.db_path, self._local_fallback = self._local_fallback, None
        return True

    def _open_selected(self) -> sqlite3.Connection:
        with ExitStack() as lifetime:
            lifetime.enter_context(
                cache_directory_lock(self.db_path.parent, exclusive=False, create=True)
            )
            if not safe_database(self.db_path):
                raise ValueError("unsafe artifact store path")
            db = lifetime.enter_context(
                closing(sqlite3.connect(self.db_path, check_same_thread=False))
            )
            configure_sqlite_connection(db)
            db.execute("CREATE TABLE IF NOT EXISTS " + _ARTIFACT_TABLE)
            db.commit()
            self._lifetime = lifetime.pop_all()
            self._connection = db
            return db

    @property
    def _db(self) -> sqlite3.Connection:
        """Only writes may materialize an absent store. Call under the store lock."""
        if self._closed:
            raise sqlite3.ProgrammingError("Cannot operate on a closed database.")
        return self._connection or self._open()

    def _missing(self) -> bool:
        # A sibling worktree can publish its first artifact after we opened.
        return (
            self._connection is None and not self._closed and not self.db_path.exists()
        )

    def close(self) -> None:
        with self._lock:
            self._closed = True
            self._decoded_reuse.clear()
            self._lifetime.close()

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
            if self._missing():
                return None
            db = self._db
            cached, token, row = self._decoded_reuse.lookup(
                db, key, binding_only=binding_only
            )
        if row is None:
            return cached
        artifact = _decode_artifact(row[0], binding_only=binding_only)
        with self._lock:
            # A fallback may replace the SQLite connection during decoding.
            # Its data_version/total_changes can coincide with the old store.
            if self._connection is db:
                self._decoded_reuse.retain(db, token, key, artifact, len(row[0]))
        return artifact

    def put(self, artifact: ParsedArtifact) -> None:
        payload = json.dumps(artifact.as_dict(), separators=(",", ":"), sort_keys=True)
        with self._lock:
            try:
                self._put_payload(artifact.artifact_key, payload)
            except (OSError, sqlite3.OperationalError) as exc:
                if not self._switch_to_local(exc):
                    raise
                self._put_payload(artifact.artifact_key, payload)
            self._decoded_reuse.clear()

    def _put_payload(self, key: str, payload: str) -> None:
        self._db.execute(
            "INSERT OR IGNORE INTO artifact (artifact_key,payload,created) VALUES (?,?,?)",
            (key, payload, time.time()),
        )
        self._db.commit()

    def delete(self, key: str) -> None:
        with self._lock:
            if self._missing():
                return
            self._db.execute("DELETE FROM artifact WHERE artifact_key=?", (key,))
            self._db.commit()
            self._decoded_reuse.clear()

    @staticmethod
    def inspect_expiry(path: Path, cutoff: float) -> tuple[int, int, int]:
        """Read a stable main file without creating SQLite sidecars or replaying WAL."""
        _require_stable_database(path)
        original = path.lstat()
        uri = absolute_file_path(path)[1].as_uri() + "?mode=ro&immutable=1"
        with closing(sqlite3.connect(uri, uri=True, timeout=0)) as db:
            db.execute("PRAGMA trusted_schema=OFF")
            db.execute("PRAGMA query_only=ON")
            counts = _expired_artifacts(db, cutoff)
        _require_stable_database(path)
        current = path.lstat()
        if (
            not os.path.samestat(original, current)
            or current.st_ctime_ns != original.st_ctime_ns
        ):
            raise ValueError("artifact store changed during preview")
        return counts

    @staticmethod
    def prune_expired(
        path: Path, cutoff: float, *, dry_run: bool
    ) -> tuple[int, int, int]:
        """Expire derived content by creation time, never unlinking a live store.

        Return row count, payload bytes and observed file-size reduction.
        Reuse on other connections observes commits via SQLite data_version.
        """
        if dry_run:
            count, payload, _ = ArtifactStore.inspect_expiry(path, cutoff)
            return count, payload, 0
        if not real_directory(path.parent) or not safe_database(path):
            raise ValueError("unsafe artifact store path")
        before = _store_bytes(path)
        uri = absolute_file_path(path)[1].as_uri() + "?mode=rw"
        with closing(sqlite3.connect(uri, uri=True, timeout=0)) as db:
            db.execute("PRAGMA trusted_schema=OFF")
            with sqlite_transaction(db, begin="BEGIN IMMEDIATE"):
                count, payload, _ = _expired_artifacts(db, cutoff)
                if count:
                    db.execute("DELETE FROM artifact WHERE created<=?", (cutoff,))
            with suppress(sqlite3.OperationalError, OSError):
                _compact(db, path)
        return count, payload, max(0, before - _store_bytes(path))

    def clear(self) -> int:
        with self._lock:
            if self._missing():
                return 0
            count = int(self._db.execute("SELECT COUNT(*) FROM artifact").fetchone()[0])
            self._db.execute("DELETE FROM artifact")
            self._db.commit()
            self._decoded_reuse.clear()
        return count

    def count(self) -> int:
        with self._lock:
            if self._missing():
                return 0
            return int(self._db.execute("SELECT COUNT(*) FROM artifact").fetchone()[0])

    def observe_reads(self) -> AbstractContextManager[ArtifactReads]:
        return self._decoded_reuse.observe_reads()

    def decoded_reuse_economics(self) -> dict[str, int]:
        """Count served hits, decode lookups and admissions since invalidation."""
        with self._lock:
            return self._decoded_reuse.economics(None if self._missing() else self._db)
