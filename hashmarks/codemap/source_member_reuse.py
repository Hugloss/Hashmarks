"""One canonical source-byte acquisition per member within an indexed read scope.

This is *not* a cross-request source cache. The canonical RepositorySource
still owns policy, revision validation, stable-byte reads and failed evidence.
The memo only retains successfully admitted, indexed source-visible bytes in
the disposable DecisionScope attempt. Each reuse first calls ensure_current;
source drift reconciles/restarts the whole observation instead of silently
mixing old and new revisions.

The 8 MiB and 4096-member caps bound retained evidence, not source admission.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from hashmarks.paths import is_canonical_member_path

if TYPE_CHECKING:
    from .repository_source import RepositorySource

_MAX_RETAINED_SOURCE_BYTES = 8 * 1024 * 1024
_MAX_RETAINED_MEMBERS = 4096


@dataclass(frozen=True, slots=True, repr=False)
class _ObservedSourceMember:
    metadata: dict[str, object]
    raw: bytes


@dataclass(slots=True)
class SourceMemberReadReuse:
    """Disposable successful exact member reads; no durable authority."""

    _members: dict[str, _ObservedSourceMember] = field(default_factory=dict, repr=False)
    bytes_retained: int = 0
    hits: int = 0
    misses: int = 0
    admission_rejections: int = 0
    active: bool = True
    elapsed_ns: int | None = None

    def _get(self, path: str) -> _ObservedSourceMember | None:
        if not self.active:
            return None
        return self._members.get(path)

    def _retain(self, path: str, metadata: dict[str, object], raw: bytes) -> None:
        if not self.active or path in self._members:
            return
        # A byte-only cap is insufficient: empty members have zero byte cost.
        if (
            len(self._members) >= _MAX_RETAINED_MEMBERS
            or len(raw) + self.bytes_retained > _MAX_RETAINED_SOURCE_BYTES
        ):
            self.admission_rejections += 1
            return
        self._members[path] = _ObservedSourceMember(dict(metadata), raw)
        self.bytes_retained += len(raw)

    def statistics(self) -> dict[str, int | bool]:
        """Safe scalar accounting; no source paths, metadata or content."""
        return {
            "hits": self.hits,
            "misses": self.misses,
            "admission_rejections": self.admission_rejections,
            "retained_members": len(self._members),
            "retained_source_bytes": self.bytes_retained,
            "active": self.active,
        }

    def discard_members(self) -> None:
        """A new measurement in a held read must reestablish byte availability."""
        self._members.clear()
        self.bytes_retained = 0

    def clear(self) -> None:
        """Invalidate even when an external caller retains the old read scope."""
        self.discard_members()
        self.active = False


def source_member_once(
    source: RepositorySource,
    relpath: str,
    *,
    max_bytes: int | None = None,
) -> tuple[dict[str, object], bytes | None]:
    """Read an indexed member once in one decision; otherwise use the canonical read.

    RepositorySource.member supplies the first read. Before reusing bytes,
    source.ensure_current rechecks admission and the indexed revision.
    Smaller byte budgets apply even to cached bytes. Each reconciliation
    attempt starts with an empty memo.
    """
    if max_bytes is not None and (type(max_bytes) is not int or max_bytes < 0):
        raise ValueError("max_bytes must be a non-negative integer or None")
    # Check indexed paths before consulting the memo. On POSIX a literal
    # backslash can otherwise select a different member's bytes.
    if not is_canonical_member_path(relpath):
        return {
            "path": relpath,
            "state": "unsupported",
            "reason": "noncanonical-source-path",
        }, None
    read_owner = getattr(source, "reads", None)
    scope = getattr(read_owner, "scope", None)
    memo = scope._source_member_reads if scope is not None else None
    if memo is None or memo.elapsed_ns is None:
        return _read_member(source, relpath, max_bytes, memo)
    # One aggregate per read attempt, without per-path diagnostic records.
    started = time.perf_counter_ns()
    result = _read_member(source, relpath, max_bytes, memo)
    memo.elapsed_ns += time.perf_counter_ns() - started
    return result


def _read_member(
    source: RepositorySource,
    relpath: str,
    max_bytes: int | None,
    memo: SourceMemberReadReuse | None,
) -> tuple[dict[str, object], bytes | None]:
    cached = memo._get(relpath) if memo is not None else None
    if cached is not None and memo is not None:
        # If the member drifted after its first stable read, discard the
        # complete decision and retry against the canonical source index.
        source.ensure_current(relpath)
        if max_bytes is not None and len(cached.raw) > max_bytes:
            return {
                "path": relpath,
                "state": "unknown",
                "reason": "source-size-bound",
            }, None
        memo.hits += 1
        return dict(cached.metadata), cached.raw

    metadata, raw = source.member(relpath, include_bytes=True, max_bytes=max_bytes)
    if memo is not None:
        memo.misses += 1
        if (
            raw is not None
            and metadata.get("state") == "known-present"
            and metadata.get("index_state") == "indexed"
            and metadata.get("evidence_visibility") == "source"
        ):
            memo._retain(relpath, metadata, raw)
    return metadata, raw
