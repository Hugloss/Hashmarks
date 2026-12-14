"""Bounded decoding reuse for immutable, content-addressed parsed artifacts.

One ArtifactStore instance owns this non-authoritative, in-memory view. A
reused artifact is never a substitute for source-byte and policy qualification.
Any change to this SQLite connection or another connection invalidates it.
The admission cap is measured in serialized payload characters, not RSS.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .model import ParsedArtifact

_MAX_CACHED_ARTIFACTS = 2048
_MAX_CACHED_PAYLOAD_CHARS = 64 * 1024 * 1024


@dataclass(slots=True)
class ParsedArtifactReadReuse:
    """Per-owner decoded evidence with SQLite change detection and fixed bounds."""

    _token: tuple[int, int] | None = None
    _artifacts: dict[str, ParsedArtifact] = field(default_factory=dict, repr=False)
    _payload_chars: int = 0

    @staticmethod
    def _sqlite_token(db: sqlite3.Connection) -> tuple[int, int]:
        row = db.execute("PRAGMA data_version").fetchone()
        if row is None:
            raise RuntimeError("artifact SQLite data_version is unavailable")
        return int(row[0]), db.total_changes

    def _observe(self, db: sqlite3.Connection) -> tuple[int, int]:
        token = self._sqlite_token(db)
        if token != self._token:
            self.clear()
            self._token = token
        return token

    def get(
        self, db: sqlite3.Connection, key: str
    ) -> tuple[ParsedArtifact | None, tuple[int, int]]:
        token = self._observe(db)
        return self._artifacts.get(key), token

    def retain(
        self,
        db: sqlite3.Connection,
        token: tuple[int, int],
        key: str,
        artifact: ParsedArtifact,
        payload_chars: int,
    ) -> None:
        # A corrupt row may claim an artifact key other than its SQLite key.
        # Canonical reads can expose that mismatch but cannot retain it under
        # a *different* lookup key and thereby bypass that key's SQLite row.
        if artifact.artifact_key != key:
            return
        # A writer may have modified or deleted the row during JSON decoding.
        if self._observe(db) != token:
            return
        if (
            key in self._artifacts
            or len(self._artifacts) >= _MAX_CACHED_ARTIFACTS
            or payload_chars > _MAX_CACHED_PAYLOAD_CHARS - self._payload_chars
        ):
            return
        # Do not evict existing entries under a sequential full-repo scan:
        # that would repeatedly miss on every subsequent identical scan.
        self._artifacts[key] = artifact
        self._payload_chars += payload_chars

    def clear(self) -> None:
        self._artifacts.clear()
        self._payload_chars = 0
        self._token = None
