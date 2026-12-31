"""Non-authoritative decoded artifact reuse: cache proof and invalidation."""

from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from dataclasses import replace
from pathlib import Path

import pytest

from hashmarks.records import (
    ArtifactBinding,
    EdgeRecord,
    LexicalRecord,
    ParsedArtifact,
    SymbolRecord,
)
from hashmarks.store import ArtifactStore, _artifacts, _decode_reuse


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
    monkeypatch.setattr(_decode_reuse, "_MAX_CACHED_PAYLOAD_CHARS", 1)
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
            "hits": 0,
            "misses": 0,
            "retained": 0,
            "rejected": 0,
        }
        first = store.get(frozen.artifact_key)
        second = store.get(frozen.artifact_key)
        assert first == second == frozen
        assert first is not None
        assert (first is second) is (mib > 0)
        occupied = store.decoded_reuse_economics()
        assert occupied["entries"] == (1 if mib > 0 else 0)
        assert (occupied["payload_chars"] > 0) is (mib > 0)
        # First read misses and retains; second read hits only when retained.
        # With a zero budget nothing is retained, so both reads miss.
        assert occupied["misses"] == (1 if mib > 0 else 2)
        assert occupied["hits"] == (1 if mib > 0 else 0)
        assert occupied["retained"] == (1 if mib > 0 else 0)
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


def test_binding_projection_is_never_returned_as_a_full_artifact(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = ArtifactStore(tmp_path / "artifact.sqlite3")
    try:
        frozen = _artifact()
        store.put(frozen)

        def unexpected_record(*args: object, **kwargs: object) -> None:
            pytest.fail("A binding read materialized a full artifact record")

        with monkeypatch.context() as bounded:
            bounded.setattr(_artifacts, "LexicalRecord", unexpected_record)
            bounded.setattr(_artifacts, "EdgeRecord", unexpected_record)
            assert store.binding(frozen.artifact_key) == frozen.binding()
        assert store.binding("other") is None
        assert (
            store.decoded_reuse_economics()["payload_chars"]
            == frozen.binding().payload_chars()
        )
        full = store.get(frozen.artifact_key)
        assert full == frozen
        # A binding cannot serve a full read. Both reads and the absent key miss.
        costs = store.decoded_reuse_economics()
        assert (costs["hits"], costs["misses"], costs["retained"]) == (0, 3, 2)
        assert store.get(frozen.artifact_key) is full
        assert store.binding(frozen.artifact_key) == frozen.binding()
        assert store.decoded_reuse_economics()["entries"] == 1
        assert (
            store.decoded_reuse_economics()["payload_chars"]
            > frozen.binding().payload_chars()
        )
    finally:
        store.close()


@pytest.mark.parametrize(
    ("field", "corrupt", "error"),
    [
        ("full_tokens", "bad", ValueError),
        ("symbols", [{"name": "partial"}], KeyError),
        ("edges", [{"kind": "calls"}], KeyError),
        ("edges", [{"kind": "calls", "target": "other", "line": "bad"}], ValueError),
        ("lexical", [{"line": 1}], KeyError),
        ("lexical", [{"token": "entry", "line": "bad"}], ValueError),
        ("lexical", None, TypeError),
    ],
)
def test_binding_checks_record_conversions_before_retaining_any_evidence(
    tmp_path: Path, field: str, corrupt: object, error: type[Exception]
) -> None:
    store = ArtifactStore(tmp_path / "artifact.sqlite3")
    try:
        frozen = _artifact()
        store.put(frozen)
        key = frozen.artifact_key
        malformed = {**frozen.as_dict(), field: corrupt}
        with store._db:
            store._db.execute(
                "UPDATE artifact SET payload=? WHERE artifact_key=?",
                (json.dumps(malformed), key),
            )
        with store.observe_reads() as costs:
            with pytest.raises(error) as compact:
                store.binding(key)
            with pytest.raises(error) as full:
                store.get(key)
        assert costs.binding.payload_rows == costs.full.payload_rows == 1
        assert costs.binding.decodes == costs.full.decodes == 0
        assert compact.value.args == full.value.args
        assert store.decoded_reuse_economics()["entries"] == 0
    finally:
        store.close()


@pytest.mark.parametrize("external", [False, True])
def test_binding_projection_rechecks_sqlite_and_rejects_misbound_rows(
    tmp_path: Path, external: bool
) -> None:
    store = ArtifactStore(tmp_path / "artifact.sqlite3")
    writer = sqlite3.connect(store.db_path) if external else store._db
    try:
        frozen = _artifact()
        store.put(frozen)
        key = frozen.artifact_key
        assert store.binding(key) == frozen.binding()
        for replacement in (
            replace(frozen, file_digest="new"),
            replace(frozen, artifact_key="other"),
        ):
            writer.execute(
                "UPDATE artifact SET payload=? WHERE artifact_key=?",
                (json.dumps(replacement.as_dict()), key),
            )
            writer.commit()
            assert store.binding(key) == replacement.binding()
        assert store.get(key) == replace(frozen, artifact_key="other")
        assert store.decoded_reuse_economics()["entries"] == 0
        assert store.binding("other") is None
    finally:
        if external:
            writer.close()
        store.close()


def test_binding_and_full_decoding_share_the_same_limits(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(_decode_reuse, "_MAX_CACHED_ARTIFACTS", 1)
    frozen = _artifact()
    other = replace(frozen, artifact_key="sha256:second-candidate")
    charge = frozen.binding().payload_chars()
    for budget in (0, charge - 1, charge, charge * 2):
        monkeypatch.setattr(_decode_reuse, "_MAX_CACHED_PAYLOAD_CHARS", budget)
        store = ArtifactStore(tmp_path / f"artifact-{budget}.sqlite3")
        try:
            store.put(frozen)
            store.put(other)
            assert store.binding(frozen.artifact_key) == frozen.binding()
            assert store.binding(other.artifact_key) == other.binding()
            assert store.get(frozen.artifact_key) == frozen
            economics = store.decoded_reuse_economics()
            assert economics["entries"] == int(budget >= charge)
            assert economics["payload_chars"] == (charge if budget >= charge else 0)
        finally:
            store.close()


@pytest.mark.parametrize("budget", [0, 64])
def test_projection_reads_match_sql_and_lexical_construction(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, budget: int
) -> None:
    from unittest.mock import patch

    monkeypatch.setenv("HASHMARKS_DECODE_REUSE_PAYLOAD_MIB", str(budget))
    store = ArtifactStore(tmp_path / "artifact.sqlite3")
    frozen = _artifact()
    key = frozen.artifact_key
    queries: list[str] = []
    try:
        store.put(frozen)
        store._db.set_trace_callback(queries.append)
        with (
            store.observe_reads() as observed,
            patch.object(
                _artifacts, "LexicalRecord", wraps=LexicalRecord
            ) as constructed,
        ):
            assert store.binding(key) == frozen.binding()
            assert store.binding(key) == frozen.binding()
            assert store.get(key) == frozen
            assert store.get(key) == frozen
            assert store.get("absent") is None
        counts = store.decoded_reuse_economics()
        binding, full = observed.binding, observed.full
        retained = int(budget > 0)
        assert binding.hits == full.hits == full.upgrades == retained
        assert (
            binding.decodes
            == binding.payload_rows
            == binding.payload_queries
            == 2 - retained
        )
        assert binding.lexical_records == binding.upgrades == 0
        assert full.decodes == full.payload_rows == 2 - retained
        assert full.payload_queries == full.payload_rows + 1
        assert constructed.call_count == full.lexical_records == full.decodes
        assert counts["rejected"] == (0 if budget else 4)
        assert counts["hits"] == full.hits + binding.hits
        sql = sum(q.startswith("SELECT payload FROM artifact") for q in queries)
        assert sql == counts["misses"] == full.payload_queries + binding.payload_queries
        assert key not in repr(observed.record())
    finally:
        store.close()


@pytest.mark.parametrize("external", [False, True])
def test_read_totals_survive_cache_invalidation_without_crossing_stores(
    tmp_path: Path, external: bool
) -> None:
    from contextlib import closing

    frozen = _artifact()
    key = frozen.artifact_key
    with (
        closing(ArtifactStore(tmp_path / "artifact.sqlite3")) as store,
        closing(ArtifactStore(store.db_path)) as other,
    ):
        store.put(frozen)
        with store.observe_reads() as costs:
            assert store.binding(key) == frozen.binding()
            assert store.decoded_reuse_economics()["misses"] == 1
            assert other.get(key) == frozen
            writer = other if external else store
            writer.delete(key)
            writer.put(replace(frozen, outline="changed"))
            assert store.decoded_reuse_economics()["misses"] == 0
            assert store.get(key) == replace(frozen, outline="changed")
            assert store.decoded_reuse_economics()["misses"] == 1
        assert costs.binding.payload_queries == costs.full.payload_queries == 1
        assert costs.full.upgrades == 0
        assert store.get(key) is not None
        assert costs.full.hits == 0


def test_fallback_does_not_retain_a_decode_from_the_old_connection(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    local = tmp_path / "local" / "artifact.sqlite3"
    with closing(
        ArtifactStore(tmp_path / "shared" / "artifact.sqlite3", local_fallback=local)
    ) as store:
        frozen = _artifact()
        new = replace(frozen, artifact_key="sha256:local-only")
        store.put(frozen)
        decode = _artifacts._decode_artifact

        def switch_during_decode(
            payload: str, *, binding_only: bool
        ) -> ParsedArtifact | ArtifactBinding:
            store._db.execute("PRAGMA query_only=ON")
            store.put(new)
            return decode(payload, binding_only=binding_only)

        with monkeypatch.context() as scoped:
            scoped.setattr(_artifacts, "_decode_artifact", switch_during_decode)
            assert store.get(frozen.artifact_key) == frozen
        assert store.db_path == local
        assert store.get(frozen.artifact_key) is None
        assert store.get(new.artifact_key) == new


def test_locked_artifact_store_never_falls_back(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    local = tmp_path / "local" / "artifact.sqlite3"
    with closing(
        ArtifactStore(tmp_path / "shared" / "artifact.sqlite3", local_fallback=local)
    ) as store:

        def locked(key: str, payload: str) -> None:
            raise sqlite3.OperationalError("database is locked")

        monkeypatch.setattr(store, "_put_payload", locked)
        with pytest.raises(sqlite3.OperationalError, match="locked"):
            store.put(_artifact())
        assert store.db_path != local and not local.exists()


def test_unsafe_local_fallback_does_not_follow_database_symlink(tmp_path: Path) -> None:
    local = tmp_path / "local" / "artifact.sqlite3"
    local.parent.mkdir()
    target = tmp_path / "target.sqlite3"
    target.write_bytes(b"not an artifact database")
    try:
        local.symlink_to(target)
    except OSError:
        pytest.skip("symlinks are unavailable on this host")
    with closing(
        ArtifactStore(tmp_path / "shared" / "artifact.sqlite3", local_fallback=local)
    ) as store:
        store._db.execute("PRAGMA query_only=ON")
        with pytest.raises(ValueError, match="unsafe artifact store path"):
            store.put(_artifact())
    assert target.read_bytes() == b"not an artifact database"
