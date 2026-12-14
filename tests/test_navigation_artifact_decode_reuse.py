"""Non-authoritative decoded artifact reuse: cache proof and invalidation."""

from __future__ import annotations

import json
import sqlite3
from dataclasses import replace
from pathlib import Path

import pytest

from hashmarks.codemap import artifact_decode_reuse
from hashmarks.codemap.model import (
    EdgeRecord,
    LexicalRecord,
    ParsedArtifact,
    SymbolRecord,
)
from hashmarks.codemap.repository_index_store import ArtifactStore


def _artifact() -> ParsedArtifact:
    return ParsedArtifact(
        artifact_key="sha256:frozen-candidate",
        file_digest="sha256:source",
        language="python",
        parser="test-parser",
        full_tokens=3,
        outline="original",
        symbols=(
            SymbolRecord(
                name="compute",
                qualname="compute",
                kind="function",
                signature="def compute(): ...",
                start_line=1,
                end_line=2,
                signature_tokens=2,
                body_tokens=1,
            ),
        ),
        edges=(EdgeRecord(source="compute", kind="calls", target="external"),),
        lexical=(LexicalRecord(token="compute", line=1),),
    )


def test_stable_content_address_reuses_exact_immutable_decoding(
    tmp_path: Path,
) -> None:
    store = ArtifactStore(tmp_path / "artifact.sqlite3")
    try:
        frozen = _artifact()
        store.put(frozen)
        first = store.get(frozen.artifact_key)
        assert first == frozen
        assert first is not None
        # Previously this rebuilt every symbol, edge and lexical object.
        assert store.get(frozen.artifact_key) is first
        assert store.get("absent") is None
        assert first.as_dict() == frozen.as_dict()
    finally:
        store.close()


def test_writer_mutation_invalidates_even_existing_content_address(
    tmp_path: Path,
) -> None:
    store = ArtifactStore(tmp_path / "artifact.sqlite3")
    try:
        frozen = _artifact()
        store.put(frozen)
        first = store.get(frozen.artifact_key)
        assert first is not None
        with sqlite3.connect(store.db_path) as writer:
            modified = replace(frozen, outline="external revision")
            writer.execute(
                "UPDATE artifact SET payload=? WHERE artifact_key=?",
                (json.dumps(modified.as_dict()), frozen.artifact_key),
            )
        observed = store.get(frozen.artifact_key)
        assert observed is not first
        assert observed is not None and observed.outline == "external revision"
        assert store.get(frozen.artifact_key) is observed
    finally:
        store.close()


def test_same_connection_direct_changes_are_detected(tmp_path: Path) -> None:
    store = ArtifactStore(tmp_path / "artifact.sqlite3")
    try:
        frozen = _artifact()
        store.put(frozen)
        assert store.get(frozen.artifact_key) is not None
        store._db.execute(
            "DELETE FROM artifact WHERE artifact_key=?", (frozen.artifact_key,)
        )
        store._db.commit()
        assert store.get(frozen.artifact_key) is None
    finally:
        store.close()


def test_put_delete_clear_and_close_cannot_replay_old_decoding(tmp_path: Path) -> None:
    store = ArtifactStore(tmp_path / "artifact.sqlite3")
    frozen = _artifact()
    store.put(frozen)
    first = store.get(frozen.artifact_key)
    assert first is not None
    store.delete(frozen.artifact_key)
    assert store.get(frozen.artifact_key) is None
    store.put(frozen)
    assert store.get(frozen.artifact_key) == frozen
    assert store.clear() == 1
    assert store.get(frozen.artifact_key) is None
    store.close()


def test_bounded_admission_falls_back_to_canonical_decode(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(artifact_decode_reuse, "_MAX_CACHED_PAYLOAD_CHARS", 1)
    store = ArtifactStore(tmp_path / "artifact.sqlite3")
    try:
        frozen = _artifact()
        store.put(frozen)
        first = store.get(frozen.artifact_key)
        second = store.get(frozen.artifact_key)
        assert first == second == frozen
        assert first is not second
    finally:
        store.close()


def test_forged_payload_key_cannot_populate_a_different_lookup_key(
    tmp_path: Path,
) -> None:
    store = ArtifactStore(tmp_path / "artifact.sqlite3")
    try:
        frozen = _artifact()
        store.put(frozen)
        forged = replace(frozen, artifact_key="different-key")
        with sqlite3.connect(store.db_path) as writer:
            writer.execute(
                "UPDATE artifact SET payload=? WHERE artifact_key=?",
                (json.dumps(forged.as_dict()), frozen.artifact_key),
            )
        # Preserve the canonical SQLite read's behavior under corrupted
        # payloads, but never let that result masquerade as a *different* row.
        observed = store.get(frozen.artifact_key)
        assert observed is not None and observed.artifact_key == "different-key"
        assert store.get("different-key") is None
    finally:
        store.close()


@pytest.mark.parametrize("mib", [0, 1, 16, 32, 64])
def test_configured_decoded_budget_is_bounded_and_observable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, mib: int
) -> None:
    monkeypatch.setenv("HASHMARKS_DECODE_REUSE_PAYLOAD_MIB", str(mib))
    store = ArtifactStore(tmp_path / "artifact.sqlite3")
    try:
        frozen = _artifact()
        store.put(frozen)
        empty = store.decoded_reuse_economics()
        assert empty == {
            "entries": 0,
            "payload_chars": 0,
            "limit_chars": mib * 1024 * 1024,
        }
        first = store.get(frozen.artifact_key)
        second = store.get(frozen.artifact_key)
        assert first == second == frozen
        assert first is not None
        assert (first is second) is (mib > 0)
        occupied = store.decoded_reuse_economics()
        assert occupied["entries"] == (1 if mib > 0 else 0)
        assert (occupied["payload_chars"] > 0) is (mib > 0)
    finally:
        store.close()


@pytest.mark.parametrize("invalid", ["-1", "65", "1.5", " 16", "abc", ""])
def test_invalid_cache_budget_fails_explicitly(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, invalid: str
) -> None:
    monkeypatch.setenv("HASHMARKS_DECODE_REUSE_PAYLOAD_MIB", invalid)
    database = tmp_path / "artifact.sqlite3"
    with pytest.raises(ValueError, match="integer from 0 to 64"):
        ArtifactStore(database)
    assert not database.exists()


def test_cache_economics_invalidates_after_external_mutation(
    tmp_path: Path,
) -> None:
    store = ArtifactStore(tmp_path / "artifact.sqlite3")
    try:
        frozen = _artifact()
        store.put(frozen)
        assert store.get(frozen.artifact_key) == frozen
        assert store.decoded_reuse_economics()["entries"] == 1
        with sqlite3.connect(store.db_path) as writer:
            writer.execute(
                "DELETE FROM artifact WHERE artifact_key=?", (frozen.artifact_key,)
            )
        assert store.decoded_reuse_economics()["entries"] == 0
        assert store.get(frozen.artifact_key) is None
    finally:
        store.close()
