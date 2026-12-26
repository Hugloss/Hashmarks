"""Disk reuse must preserve qualified, immutable verifier facts across processes."""

from __future__ import annotations

import sqlite3
from collections.abc import MutableMapping
from contextlib import closing
from pathlib import Path
from typing import cast
from unittest.mock import patch

import pytest

from hashmarks import CodeMap, python_ast_cache
from hashmarks.codemap import python_binding_scope
from hashmarks.codemap import verification_reference_syntax as syntax
from hashmarks.codemap.source_binding_contract import BindingObservationBound
from hashmarks.codemap.verification_reference_cache import ReferenceIndexDiskCache


@pytest.fixture(autouse=True)
def _cold_memory_cache() -> None:
    syntax._reference_facts.cache_clear()


def _source(root: Path) -> Path:
    path = root / "test_invoice.py"
    path.write_text(
        "import rates as module\nfrom fees import quote\n"
        "from typing import TYPE_CHECKING\nif TYPE_CHECKING:\n    from fees import optional\n"
        "def test_charge(client):\n    module.compute(amount=quote())\n    client.charge()\n"
    )
    return path


def test_reopened_reference_index_preserves_all_facts_and_bounds(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = _source(tmp_path)
    snapshot = python_ast_cache.read_python_source(path)
    with closing(ReferenceIndexDiskCache(tmp_path)) as writer:
        cold = syntax.verification_reference_index(snapshot, disk_cache=writer)
    syntax._reference_facts.cache_clear()
    with closing(ReferenceIndexDiskCache(tmp_path)) as reader:

        def read() -> syntax.VerificationReferenceIndex:
            return syntax.verification_reference_index(
                python_ast_cache.read_python_source(path), disk_cache=reader
            )

        with patch.object(syntax, "_observe_references", side_effect=AssertionError):
            warm = read()
        assert warm == cold and warm is not cold
        for mapping in (warm.guards, warm.attributes, warm.bare_calls, warm.name_uses):
            with pytest.raises(TypeError):
                cast("MutableMapping[object, object]", mapping)["other"] = None
        shadowed = syntax.verification_reference_index(
            snapshot, typing_guards=False, disk_cache=reader
        )
        assert warm.guards["fees.optional"] == {"type-checking-only"}
        assert shadowed.guards["fees.optional"] == {None}
        with monkeypatch.context() as limited:
            limited.setattr(python_binding_scope, "MAX_BINDING_NODES", 2)
            with pytest.raises(BindingObservationBound):
                read()
        with monkeypatch.context() as changed:
            changed.setattr(
                python_ast_cache, "python_ast_signature", lambda: "different"
            )
            with patch.object(
                syntax, "_observe_references", wraps=syntax._observe_references
            ) as scan:
                assert read() == cold
                assert scan.call_count == 1
        path.write_text(path.read_text().replace("fees", "cost"))
        assert read().name_uses["cost.quote"] == {"test_charge"}


def test_misbound_rows_and_unavailable_store_reobserve_source(tmp_path: Path) -> None:
    path = _source(tmp_path)
    snapshot = python_ast_cache.read_python_source(path)
    with closing(ReferenceIndexDiskCache(tmp_path)) as cache:
        cold = syntax.verification_reference_index(snapshot, disk_cache=cache)
    syntax._reference_facts.cache_clear()
    with closing(sqlite3.connect(cache._path)) as db, db:
        db.execute("UPDATE reference_index SET payload=?", (b'{"attributes":[]}',))
    for root in (tmp_path, tmp_path / "missing"):
        syntax._reference_facts.cache_clear()
        with (
            closing(ReferenceIndexDiskCache(root)) as reader,
            patch.object(
                syntax, "_observe_references", wraps=syntax._observe_references
            ) as scan,
        ):
            assert (
                syntax.verification_reference_index(snapshot, disk_cache=reader) == cold
            )
            assert scan.call_count == 1


def test_oversized_verifier_bypasses_both_caches(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    snapshot = python_ast_cache.read_python_source(_source(tmp_path))
    monkeypatch.setattr(syntax, "_MAX_RETAINED_MEMBER_BYTES", snapshot.size_bytes - 1)
    with closing(ReferenceIndexDiskCache(tmp_path)) as cache:
        first = syntax.verification_reference_index(snapshot, disk_cache=cache)
        assert (
            syntax.verification_reference_index(snapshot, disk_cache=cache) is not first
        )
        assert not cache._path.exists()


def test_reopened_task_rechecks_imports_before_reusing_verifier(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "fees.py").write_text("def calculate_fee(): return 42\n")
    path = repo / "test_fee.py"
    path.write_text(
        "from fees import calculate_fee\ndef test_invoice(): calculate_fee()\n"
    )
    task = "Change calculate_fee in fees.py"
    state = tmp_path / "state"
    with CodeMap(repo, state_dir=state) as cm:
        cm.index.sync()
        first = cm.tasks.verification_relevance(task)
        assert first["candidates"][0].get("direct_reference") is True
    syntax._reference_facts.cache_clear()
    with CodeMap(repo, state_dir=state) as cm:
        with patch.object(syntax, "_observe_references", side_effect=AssertionError):
            assert cm.tasks.verification_relevance(task) == first
        path.write_text(path.read_text().replace("fees", "gone"))
        cm.index.sync([path.name])
        changed = cm.tasks.verification_relevance(task)
        assert changed["candidates"][0].get("direct_reference") is False
        assert changed.get("negative_evidence_admissible") is False
