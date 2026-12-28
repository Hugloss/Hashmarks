"""Validated external diagnostic endpoints, below observation and revision.

Endpoint validation knows only packet shape, identity and claim
canonicalization. It imports neither diagnostic delta construction nor
source reads, and grants no freshness authority.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Mapping, Sequence

from hashmarks.json_value import CanonicalJsonValue
from hashmarks.paths import normalize_relative_path

from .diagnostic_provenance import (
    COLLECTION_STATES,
    _revision_scope,
    diagnostic_member_claims,
)

DIAGNOSTIC_ENDPOINT_MAX_BYTES = 524_288
MAX_DIAGNOSTICS = 256
MAX_DIAGNOSTIC_STRING = 8_192
_OUTCOMES = frozenset(
    {
        "pass",
        "fail",
        "not-run",
        "blocked-environment",
        "blocked-supply",
        "blocked-permission",
        "invalid-baseline",
        "stale",
    }
)


FILE_REVISION = re.compile(r"[0-9a-f]{64}\Z")
MAX_REVISION_MEMBERS = 32

EXTERNAL_DIAGNOSTIC_OBSERVATION_SCHEMA = "hashmarks.external-diagnostic-observation.v1"


def diagnostic_identity(row: Mapping[str, object]) -> str:
    """Preserve the existing diagnostic fact identity, excluding provenance."""
    facts = {
        key: row.get(key)
        for key in ("tool", "rule", "path", "symbol", "line", "column", "message")
        if row.get(key) is not None
    }
    raw = json.dumps(
        facts, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")
    return "sha256:" + hashlib.sha256(raw).hexdigest()


def normalize_source_revision_claims(
    claims: object, scope_paths: object
) -> dict[str, str] | None:
    """Validate explicit producer claims without inventing missing revisions."""
    if claims is None:
        return None
    if not isinstance(claims, Mapping) or len(claims) > MAX_REVISION_MEMBERS:
        raise ValueError("source_revisions must be a mapping of at most 32 members")
    scope = _revision_scope(scope_paths)
    normalized: dict[str, str] = {}
    for raw_path, revision in claims.items():
        if not isinstance(raw_path, str):
            raise ValueError("source_revisions paths must be strings")
        path = normalize_relative_path(raw_path, allow_root=False)
        if path not in scope:
            raise ValueError("source_revisions must be within declared scope_paths")
        if path in normalized:
            raise ValueError("source_revisions contain duplicate normalized paths")
        if not isinstance(revision, str) or not FILE_REVISION.fullmatch(revision):
            raise ValueError("source_revisions values must be 64 lowercase hex digits")
        normalized[path] = revision
    return dict(sorted(normalized.items()))


def _diagnostic_json_size(value: object) -> int:
    raw = CanonicalJsonValue(value, name="diagnostic evidence").encoded
    if len(raw) > DIAGNOSTIC_ENDPOINT_MAX_BYTES:
        raise ValueError("diagnostic evidence exceeds encoded byte limit")
    return len(raw)


def _diagnostic_text(value: object, field: str, *, required: bool = False) -> None:
    if value is None and not required:
        return
    if not isinstance(value, str) or len(value) > MAX_DIAGNOSTIC_STRING:
        raise ValueError(f"diagnostic {field} must be a bounded string")
    if required and not value.strip():
        raise ValueError(f"diagnostic {field} must be nonempty")


def _diagnostic_header(packet: Mapping[str, object]) -> None:
    for field in ("producer", "repository_identity"):
        _diagnostic_text(packet.get(field), field, required=True)
    _diagnostic_text(packet.get("environment_identity"), "environment_identity")
    generation = packet.get("codemap_generation")
    if type(generation) is not int or generation < 0:
        raise ValueError("diagnostic codemap_generation must be a nonnegative integer")
    if (
        not isinstance(packet.get("outcome"), str)
        or packet.get("outcome") not in _OUTCOMES
    ):
        raise ValueError("unsupported external observation outcome")
    if (
        packet.get("authority") != "observation-only"
        or packet.get("execution_effect") != "none"
    ):
        raise ValueError("diagnostic evidence must preserve observation-only authority")
    collection = packet.get("collection")
    if collection is not None and (
        not isinstance(collection, Mapping)
        or not isinstance(collection.get("state"), str)
        or collection.get("state") not in COLLECTION_STATES
        or collection.get("authority") != "producer-claimed"
    ):
        raise ValueError("invalid producer-claimed diagnostic collection")


def _diagnostic_rows(value: object) -> Sequence[Mapping[str, object]]:
    if not isinstance(value, (list, tuple)) or len(value) > MAX_DIAGNOSTICS:
        raise ValueError("diagnostics must contain at most 256 rows")
    for row in value:
        if not isinstance(row, Mapping):
            raise ValueError("diagnostics must contain objects")
        for field in ("tool", "rule", "path", "symbol", "message"):
            _diagnostic_text(row.get(field), field)
        for field in ("line", "column"):
            location = row.get(field)
            if location is not None and (type(location) is not int or location < 1):
                raise ValueError(f"diagnostic {field} must be a positive integer")
    return value


def diagnostic_endpoint_claims(packet: Mapping[str, object]) -> dict[str, object]:
    scope = sorted(_revision_scope(packet.get("scope_paths", ())))
    revisions = normalize_source_revision_claims(packet.get("source_revisions"), scope)
    return {
        "scope_paths": scope,
        **({"source_revisions": revisions} if "source_revisions" in packet else {}),
        **diagnostic_member_claims(packet),
    }


def validated_diagnostic_endpoint(
    packet: Mapping[str, object],
) -> dict[str, Mapping[str, object]]:
    if packet.get("schema") != EXTERNAL_DIAGNOSTIC_OBSERVATION_SCHEMA:
        raise ValueError("expected external diagnostic observation schema")
    _diagnostic_json_size(packet)
    _diagnostic_header(packet)
    diagnostic_endpoint_claims(packet)
    if not isinstance(packet.get("diagnostics"), list):
        raise ValueError("serialized diagnostics must be a list")
    rows = _diagnostic_rows(packet.get("diagnostics"))
    if type(packet.get("diagnostic_count")) is not int or packet.get(
        "diagnostic_count"
    ) != len(rows):
        raise ValueError("diagnostic_count must account for all diagnostic rows")
    indexed: dict[str, Mapping[str, object]] = {}
    for row in rows:
        if not isinstance(row, Mapping) or row.get("identity") != diagnostic_identity(
            row
        ):
            raise ValueError("diagnostic identity mismatch")
        identity = str(row["identity"])
        if identity in indexed and CanonicalJsonValue(
            indexed[identity]
        ) != CanonicalJsonValue(row):
            raise ValueError("conflicting diagnostic rows share one fact identity")
        indexed[identity] = row
    return indexed
