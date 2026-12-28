"""Bounded decoding reuse for immutable, content-addressed parsed artifacts.

One ArtifactStore instance owns this non-authoritative, in-memory view. A
reused artifact is never a substitute for source-byte and policy qualification.
Any change to this SQLite connection or another connection invalidates it.
An already published workspace row only needs the identity fields from an admitted
decode. It can occupy the same slot as a full artifact, subject to the same
SQLite token and limits. Charge the retained payload characters, not RSS.
"""

from __future__ import annotations

import os
import sqlite3
from collections.abc import Generator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import asdict, dataclass, field

from hashmarks.records import ArtifactBinding, ParsedArtifact

_MAX_CACHED_ARTIFACTS = 2048
_MAX_CACHED_PAYLOAD_CHARS = 64 * 1024 * 1024
_CACHE_BUDGET_ENV = "HASHMARKS_DECODE_REUSE_PAYLOAD_MIB"


def configured_payload_budget_chars() -> int:
    """Read an explicit per-process cache budget once, at store construction.

    The override only controls disposable decoded objects, never persistence,
    repository freshness, parser identity or authoritative source evidence.
    Zero disables retention, and invalid budgets fail explicitly.
    """
    raw = os.environ.get(_CACHE_BUDGET_ENV)
    if raw is None:
        return _MAX_CACHED_PAYLOAD_CHARS
    if not raw or len(raw) > 2 or not raw.isascii() or not raw.isdecimal():
        raise ValueError(f"{_CACHE_BUDGET_ENV} must be an integer from 0 to 64")
    mib = int(raw)
    if mib > 64:
        raise ValueError(f"{_CACHE_BUDGET_ENV} must be an integer from 0 to 64")
    return mib * 1024 * 1024


@dataclass(slots=True)
class _ProjectionReads:
    hits: int = 0
    payload_queries: int = 0
    payload_rows: int = 0
    upgrades: int = 0
    decodes: int = 0
    lexical_records: int = 0


@dataclass(slots=True)
class ArtifactReads:
    """Fixed-size operation totals, independent of decoded-cache invalidation."""

    binding: _ProjectionReads = field(default_factory=_ProjectionReads)
    full: _ProjectionReads = field(default_factory=_ProjectionReads)

    def record(self) -> dict[str, dict[str, int]]:
        return {"binding": asdict(self.binding), "full": asdict(self.full)}


@dataclass(slots=True)
class ParsedArtifactReadReuse:
    """Per-owner decoded evidence with SQLite change detection and fixed bounds."""

    _reads: ContextVar[ArtifactReads | None] = field(
        default_factory=lambda: ContextVar("artifact_reads", default=None),
        repr=False,
        compare=False,
        init=False,
    )
    _max_payload_chars: int = field(default_factory=configured_payload_budget_chars)
    _token: tuple[int, int] | None = None
    _artifacts: dict[str, ParsedArtifact | ArtifactBinding] = field(
        default_factory=dict, repr=False
    )
    _payload_chars: int = 0
    # Source-free hit/miss accounting: occupancy alone cannot show whether a
    # read was redundant. Counts reset with the cache on invalidation.
    _hits: int = 0
    _misses: int = 0
    _retained: int = 0
    _rejected: int = 0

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

    @contextmanager
    def observe_reads(self) -> Generator[ArtifactReads]:
        costs = ArtifactReads()
        token = self._reads.set(costs)
        try:
            yield costs
        finally:
            self._reads.reset(token)

    def _costs(self, binding_only: bool) -> _ProjectionReads | None:
        observation = self._reads.get()
        if observation is None:
            return None
        return observation.binding if binding_only else observation.full

    def lookup(
        self, db: sqlite3.Connection, key: str, *, binding_only: bool
    ) -> tuple[
        ParsedArtifact | ArtifactBinding | None, tuple[int, int], sqlite3.Row | None
    ]:
        """Under the store lock, serve a hit or fetch the canonical payload."""
        token = self._observe(db)
        cached = self._artifacts.get(key)
        costs = self._costs(binding_only)
        upgrade = not binding_only and isinstance(cached, ArtifactBinding)
        if cached is not None and not upgrade:
            self._hits += 1
            if costs is not None:
                costs.hits += 1
            return cached, token, None
        self._misses += 1
        row = db.execute(
            "SELECT payload FROM artifact WHERE artifact_key=?", (key,)
        ).fetchone()
        if costs is not None:
            costs.payload_queries += 1
            costs.payload_rows += int(row is not None)
            costs.upgrades += int(upgrade)
        return None, token, row

    def retain(
        self,
        db: sqlite3.Connection,
        token: tuple[int, int],
        key: str,
        artifact: ParsedArtifact | ArtifactBinding,
        payload_chars: int,
    ) -> None:
        # Count completed decodes even when retention is subsequently rejected.
        if (costs := self._costs(isinstance(artifact, ArtifactBinding))) is not None:
            costs.decodes += 1
            if isinstance(artifact, ParsedArtifact):
                costs.lexical_records += len(artifact.lexical)
        # A corrupt row may claim an artifact key other than its SQLite key.
        # Canonical reads can expose that mismatch but cannot retain it under
        # a *different* lookup key and thereby bypass that key's SQLite row.
        if artifact.artifact_key != key:
            self._rejected += 1
            return
        # A writer may have modified or deleted the row during JSON decoding.
        if self._observe(db) != token:
            self._rejected += 1
            return
        existing = self._artifacts.get(key)
        if existing is not None and (
            isinstance(artifact, ArtifactBinding)
            or not isinstance(existing, ArtifactBinding)
        ):
            self._rejected += 1
            return
        if existing is None and len(self._artifacts) >= _MAX_CACHED_ARTIFACTS:
            self._rejected += 1
            return
        # A caller that needs the full object can replace its binding in place,
        # but an over-budget read must leave the smaller projection intact.
        charge = (
            artifact.payload_chars()
            if isinstance(artifact, ArtifactBinding)
            else payload_chars
        )
        delta = charge - (
            existing.payload_chars() if isinstance(existing, ArtifactBinding) else 0
        )
        if (
            not self._max_payload_chars
            or delta > self._max_payload_chars - self._payload_chars
        ):
            self._rejected += 1
            return
        # Do not evict existing entries under a sequential full-repo scan:
        # that would repeatedly miss on every subsequent identical scan.
        self._artifacts[key] = artifact
        self._payload_chars += delta
        self._retained += 1

    def economics(self, db: sqlite3.Connection | None) -> dict[str, int]:
        """Return source-free cache occupancy and hit/miss accounting."""
        if db is not None:
            self._observe(db)
        return {
            "entries": len(self._artifacts),
            "payload_chars": self._payload_chars,
            "limit_chars": self._max_payload_chars,
            "hits": self._hits,
            "misses": self._misses,
            "retained": self._retained,
            "rejected": self._rejected,
        }

    def clear(self) -> None:
        self._artifacts.clear()
        self._payload_chars = 0
        self._token = None
        self._hits = 0
        self._misses = 0
        self._retained = 0
        self._rejected = 0
