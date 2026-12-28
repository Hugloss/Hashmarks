from __future__ import annotations

import contextlib
import json
import os
import re
import sqlite3
import threading
import time
from dataclasses import dataclass
from datetime import datetime
from itertools import islice
from typing import TYPE_CHECKING, Any

from hashmarks.cache_retention import (
    CHECK_INTERVAL,
    DEFAULT_AGE_DAYS,
    automatic,
    cutoff_time,
    real_directory,
    regular_file,
    remove_if_stale,
    safe_database,
)
from hashmarks.cas import CAS
from hashmarks.digest import Digest, hash_bytes
from hashmarks.paths import absolute_file_path, canonical_host_path
from hashmarks.sqlite_boundary import configure_sqlite_connection, sqlite_transaction

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

_CONTEXT_ACTION_DOMAIN = b"hashmarks.context-action.v1\0"
_CONTEXT_CAS_EVICTION_MARKER = ".context-cas-eviction-last-run"
CONTEXT_CAS_MAX_AGE_DAYS = DEFAULT_AGE_DAYS


def canonical_json_bytes(value: object) -> bytes:
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")


def context_action_hash(action: dict[str, Any]) -> str:
    return hash_bytes(canonical_json_bytes(action), domain=_CONTEXT_ACTION_DOMAIN).hash


@dataclass(frozen=True, slots=True)
class CachedContext:
    action_hash: str
    result_digest: Digest
    payload: dict[str, Any]


class ContextCache:
    """Action-key -> content-addressed context payload mapping.

    The SQLite row is only an index. Payload bytes live in the ordinary local
    CAS and are rehashed on read. Cache state is derived and disposable.
    """

    def __init__(self, state_dir: str | Path) -> None:
        root = canonical_host_path(state_dir)
        root.mkdir(parents=True, exist_ok=True)
        cas = root / "context-cas"
        self.db_path = root / "context-cache.sqlite3"
        if (os.path.lexists(cas) and not real_directory(cas)) or not safe_database(
            self.db_path
        ):
            raise ValueError(
                "context cache must use real directories and regular store files"
            )
        self.cas = CAS(cas)
        self._lock = threading.RLock()
        self._db = sqlite3.connect(
            self.db_path, check_same_thread=False, isolation_level=None
        )
        configure_sqlite_connection(self._db)
        self._db.execute(
            """
            CREATE TABLE IF NOT EXISTS context_cache (
                action_hash TEXT PRIMARY KEY,
                blob_hash TEXT NOT NULL,
                blob_size INTEGER NOT NULL
            )
            """
        )
        maybe_prune_context_cache(root)

    def evict_stale(
        self,
        *,
        max_age_days: float = CONTEXT_CAS_MAX_AGE_DAYS,
        now: datetime | None = None,
    ) -> int:
        """Expire derived content and its action mappings under one writer lock."""
        with self._lock:
            _, size = prune_context_cache(
                self.db_path.parent, cutoff_time(max_age_days, now)
            )
        return size

    def close(self) -> None:
        with self._lock:
            self._db.close()

    def put(self, action: dict[str, Any], payload: dict[str, Any]) -> CachedContext:
        action_hash = context_action_hash(action)
        data = canonical_json_bytes(payload)
        # Cross-process exclusion also covers an existing digest being reused.
        with self._lock, sqlite_transaction(self._db, begin="BEGIN IMMEDIATE"):
            digest = self.cas.put_bytes(data)
            _note_use(self.cas._path(digest))
            self._db.execute(
                """
                INSERT INTO context_cache(action_hash, blob_hash, blob_size)
                VALUES (?, ?, ?)
                ON CONFLICT(action_hash) DO UPDATE SET
                    blob_hash=excluded.blob_hash,
                    blob_size=excluded.blob_size
                """,
                (action_hash, digest.hash, digest.size),
            )
        return CachedContext(
            action_hash=action_hash, result_digest=digest, payload=payload
        )

    def get(self, action: dict[str, Any]) -> CachedContext | None:
        action_hash = context_action_hash(action)
        with self._lock:
            row = self._db.execute(
                "SELECT blob_hash, blob_size FROM context_cache WHERE action_hash=?",
                (action_hash,),
            ).fetchone()
        if row is None:
            return None
        digest = Digest(hash=str(row[0]), size=int(row[1]))
        try:
            path = self.cas._path(digest)
            data = self.cas.get_bytes(digest)
            payload = json.loads(data)
            _note_use(path)
        except (OSError, FileNotFoundError, json.JSONDecodeError, UnicodeDecodeError):
            with self._lock:
                self._db.execute(
                    "DELETE FROM context_cache WHERE action_hash=? AND blob_hash=?",
                    (action_hash, digest.hash),
                )
            return None
        if not isinstance(payload, dict):
            return None
        return CachedContext(
            action_hash=action_hash, result_digest=digest, payload=payload
        )

    def count(self) -> int:
        with self._lock:
            return int(
                self._db.execute("SELECT COUNT(*) FROM context_cache").fetchone()[0]
            )


def _note_use(path: Path) -> None:
    """A cache hit or deduplicated write keeps a blob warm, at most once a day."""
    with contextlib.suppress(OSError, NotImplementedError):
        if time.time() - path.lstat().st_mtime >= CHECK_INTERVAL:
            os.utime(path, follow_symlinks=False)


def _expired_blobs(root: Path, cutoff: float) -> Iterator[Path]:
    for prefix in root.iterdir():
        if not re.fullmatch("[0-9a-f]{2}", prefix.name) or not real_directory(prefix):
            continue
        for path in prefix.iterdir():
            if not (
                path.name.startswith(".tmp-") or re.fullmatch("[0-9a-f]{62}", path.name)
            ):
                continue
            info = regular_file(path)
            if info is not None and info.st_mtime <= cutoff:
                yield path


def _evict_blobs(
    root: Path, cutoff: float, db: sqlite3.Connection | None, *, dry_run: bool
) -> tuple[int, int]:
    count = size = 0
    candidates = _expired_blobs(root, cutoff)
    # Check ages again under the same writer exclusion as put(). Only hold
    # the lock for a bounded set of unlinks, never during discovery.
    while batch := list(islice(candidates, 128)):
        with (
            sqlite_transaction(db, begin="BEGIN IMMEDIATE")
            if db is not None
            else contextlib.nullcontext()
        ):
            for path in batch:
                try:
                    amount = remove_if_stale(path, cutoff, dry_run=dry_run)
                except FileNotFoundError:
                    continue
                if amount is None:
                    continue
                count += 1
                size += amount
                if db is not None and not path.name.startswith(".tmp-"):
                    db.execute(
                        "DELETE FROM context_cache WHERE blob_hash=?",
                        (path.parent.name + path.name,),
                    )
    return count, size


def prune_context_cache(
    state: Path, cutoff: float, *, dry_run: bool = False
) -> tuple[int, int]:
    """Collect only CAS shard members. A preview never opens or creates SQLite."""
    root = state / "context-cas"
    path = state / "context-cache.sqlite3"
    if not real_directory(root) or not safe_database(path):
        return 0, 0
    if dry_run or not path.exists():
        return _evict_blobs(root, cutoff, None, dry_run=dry_run)
    with contextlib.closing(
        sqlite3.connect(
            absolute_file_path(path)[1].as_uri() + "?mode=rw", uri=True, timeout=0
        )
    ) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute(
            "CREATE INDEX IF NOT EXISTS context_blob_hash ON context_cache(blob_hash)"
        )
        return _evict_blobs(root, cutoff, db, dry_run=False)


def maybe_prune_context_cache(state: Path) -> tuple[int, int] | None:
    if not (state / "context-cas").is_dir():
        return None
    return automatic(
        state / _CONTEXT_CAS_EVICTION_MARKER,
        lambda now: prune_context_cache(
            state, cutoff_time(CONTEXT_CAS_MAX_AGE_DAYS, now)
        ),
    )
