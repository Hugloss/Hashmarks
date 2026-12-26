"""Bounded, disposable SQLite reuse of qualified Python verifier syntax."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from threading import RLock
from types import MappingProxyType
from typing import TYPE_CHECKING

from hashmarks.producer_identity import native_producer_implementation_identity
from hashmarks.sqlite_boundary import configure_sqlite_connection

from .verification_reference_syntax import AttributeUse, VerificationReferenceIndex

if TYPE_CHECKING:
    from pathlib import Path

    from .python_binding_scope import PythonBindingSource

_MAX_ENTRIES = 4096
_MAX_PAYLOAD_BYTES = 128 * 1024


def _encode(index: VerificationReferenceIndex) -> bytes:
    data = {
        "guards": {k: list(v) for k, v in index.guards.items()},
        "uncertain_imports": list(index.uncertain_imports),
        "name_uses": {k: list(v) for k, v in index.name_uses.items()},
        "attributes": [
            [
                name,
                line,
                [[u.imported, u.suffix, u.test, u.module_scope_receiver] for u in uses],
            ]
            for (name, line), uses in index.attributes.items()
        ],
        "bare_calls": [
            [name, line, list(uses)] for (name, line), uses in index.bare_calls.items()
        ],
        "unresolved": list(index.unresolved_attribute_calls),
        "flat_tests": list(index.flat_tests),
        "used_typing_guard": index.used_typing_guard,
        "keywords": index.keyword_arguments,
    }
    return json.dumps(data, separators=(",", ":")).encode()


def _decode(payload: bytes) -> VerificationReferenceIndex:
    data = json.loads(payload)
    return VerificationReferenceIndex(
        guards=MappingProxyType({k: frozenset(v) for k, v in data["guards"].items()}),
        uncertain_imports=frozenset(data["uncertain_imports"]),
        name_uses=MappingProxyType(
            {k: frozenset(v) for k, v in data["name_uses"].items()}
        ),
        attributes=MappingProxyType(
            {
                (name, line): frozenset(AttributeUse(*u) for u in uses)
                for name, line, uses in data["attributes"]
            }
        ),
        bare_calls=MappingProxyType(
            {(name, line): frozenset(uses) for name, line, uses in data["bare_calls"]}
        ),
        unresolved_attribute_calls=frozenset(
            (name, line) for name, line in data["unresolved"]
        ),
        flat_tests=frozenset(data["flat_tests"]),
        used_typing_guard=data["used_typing_guard"],
        keyword_arguments=tuple(
            (name, start, end) for name, start, end in data["keywords"]
        ),
    )


class ReferenceIndexDiskCache:
    """Open lazily, replace one row atomically, and fall back to observation on failure."""

    def __init__(self, state_dir: Path) -> None:
        self._path = state_dir / "verification-references.sqlite3"
        self._lock = RLock()
        self._db: sqlite3.Connection | None = None

    @staticmethod
    def key(source: PythonBindingSource, typing_guards: bool) -> bytes:
        grammar, raw = source.syntax_key
        inputs = [
            native_producer_implementation_identity(),
            grammar,
            source.node_bound,
            typing_guards,
        ]
        digest = hashlib.sha256(json.dumps(inputs).encode())
        digest.update(raw)
        return digest.digest()

    def _connection(self) -> sqlite3.Connection:
        if self._db is None:
            db = sqlite3.connect(self._path, check_same_thread=False)
            try:
                configure_sqlite_connection(db, busy_timeout_ms=0)
                db.execute(
                    "CREATE TABLE IF NOT EXISTS reference_index ("
                    "cache_key BLOB UNIQUE NOT NULL, digest BLOB NOT NULL, payload BLOB NOT NULL)"
                )
            except sqlite3.Error:
                db.close()
                raise
            self._db = db
        return self._db

    def close(self) -> None:
        with self._lock:
            if self._db is not None:
                self._db.close()
                self._db = None

    def get(self, key: bytes) -> VerificationReferenceIndex | None:
        try:
            with self._lock:
                row = (
                    self._connection()
                    .execute(
                        "SELECT digest, payload FROM reference_index WHERE cache_key=? "
                        "AND length(payload)<=? AND length(digest)=32",
                        (key, _MAX_PAYLOAD_BYTES),
                    )
                    .fetchone()
                )
            if row is None or not isinstance(row[1], bytes):
                return None
            if row[0] != hashlib.sha256(key + row[1]).digest():
                return None
            return _decode(row[1])
        except (
            sqlite3.Error,
            ValueError,
            TypeError,
            KeyError,
            AttributeError,
            RecursionError,
        ):
            return None

    def put(self, key: bytes, index: VerificationReferenceIndex) -> None:
        payload = _encode(index)
        if len(payload) > _MAX_PAYLOAD_BYTES:
            return
        try:
            with self._lock, self._connection() as db:
                db.execute(
                    "INSERT OR REPLACE INTO reference_index(cache_key,digest,payload) VALUES(?,?,?)",
                    (key, hashlib.sha256(key + payload).digest(), payload),
                )
                db.execute(
                    "DELETE FROM reference_index WHERE rowid <= "
                    "(SELECT rowid FROM reference_index ORDER BY rowid DESC LIMIT 1 OFFSET ?)",
                    (_MAX_ENTRIES,),
                )
        except sqlite3.Error:
            return
