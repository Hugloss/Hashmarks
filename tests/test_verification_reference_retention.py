"""Reusing verifier syntax must release the borrowed source and preserve scope."""

from __future__ import annotations

import gc
import os
import weakref
from collections.abc import MutableMapping
from dataclasses import FrozenInstanceError, replace
from pathlib import Path
from typing import cast

import pytest

from hashmarks import python_ast_cache
from hashmarks.codemap import python_binding_scope, verification_reference_syntax
from hashmarks.codemap.source_binding_contract import BindingObservationBound
from hashmarks.codemap.verification_reference_syntax import verification_reference_index
from hashmarks.python_ast_cache import (
    clear_ast_cache,
    python_ast_session,
    read_python_ast,
)


class _TrackableSource(str):
    """Keep the original text but allow a weak reference to its lifetime."""


def test_reference_reuse_survives_tree_eviction_without_pinning_nodes(
    tmp_path: Path,
) -> None:
    path = tmp_path / "test_invoice.py"
    path.write_text("from fees import quote\ndef test_invoice(): quote()\n")
    with python_ast_session():
        snapshot = read_python_ast(path)
        snapshot = replace(snapshot, source=_TrackableSource(snapshot.source))
        handles = [
            weakref.ref(item)
            for item in (snapshot, snapshot.source, snapshot.tree, *snapshot.tree.body)
        ]
        facts = verification_reference_index(snapshot)
        del snapshot
        clear_ast_cache()
    gc.collect()
    assert all(handle() is None for handle in handles)

    assert verification_reference_index(read_python_ast(path)) is facts
    twin = tmp_path / "test_other.py"
    twin.write_bytes(path.read_bytes())
    assert verification_reference_index(read_python_ast(twin)) is facts
    assert facts.name_uses["fees.quote"] == {"test_invoice"}


def test_raw_bytes_grammar_and_stable_read_qualify_reference_reuse(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "test_rates.py"
    path.write_bytes(b"from fees import quote\r\ndef test_rates(): quote()\r\n")
    original = read_python_ast(path)
    first = verification_reference_index(original)
    path.write_bytes(path.read_bytes().replace(b"\r\n", b"\n"))
    normalized = read_python_ast(path)
    assert normalized.source == original.source
    assert verification_reference_index(normalized) is not first

    stat = path.stat()
    replacement = tmp_path / "replacement.py"
    replacement.write_bytes(path.read_bytes().replace(b"fees", b"cost"))
    os.utime(replacement, ns=(stat.st_atime_ns, stat.st_mtime_ns))
    replacement.replace(path)
    changed = read_python_ast(path)
    current = verification_reference_index(changed)
    assert current.bare_calls["quote", 2] == {"cost.quote"}
    assert first.bare_calls["quote", 2] == {"fees.quote"}
    monkeypatch.setattr(python_ast_cache, "python_ast_signature", lambda: "alternate")
    assert verification_reference_index(read_python_ast(path)) is not current


def test_unkeyed_reference_inputs_bypass_retention(tmp_path: Path) -> None:
    path = tmp_path / "test_example.py"
    path.write_text("def test_example(): pass\n")
    snapshot = read_python_ast(path)
    cached = verification_reference_index(snapshot)
    unkeyed = replace(snapshot, syntax_key=None)
    first = verification_reference_index(unkeyed)
    assert first == cached and first is not cached
    assert verification_reference_index(unkeyed) is not first
    assert verification_reference_index(snapshot) is cached


def test_oversized_members_still_get_complete_uncached_facts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "test_total.py"
    path.write_bytes(b"from fees import total\r\ndef test_total(): total()\r\n")
    snapshot = read_python_ast(path)
    assert len(snapshot.source) < snapshot.size_bytes
    with monkeypatch.context() as limited:
        limited.setattr(
            verification_reference_syntax,
            "_MAX_RETAINED_MEMBER_BYTES",
            len(snapshot.source),
        )
        first = verification_reference_index(snapshot)
        assert first.bare_calls["total", 2] == {"fees.total"}
        assert verification_reference_index(snapshot) is not first
    assert verification_reference_index(snapshot) == first


def test_typing_mode_and_binding_budget_cannot_borrow_cached_evidence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "test_guard.py"
    path.write_text(
        "from typing import TYPE_CHECKING\n"
        "if TYPE_CHECKING:\n    from fees import quote\n"
    )
    snapshot = read_python_ast(path)
    guarded = verification_reference_index(snapshot)
    shadowed = verification_reference_index(snapshot, typing_guards=False)
    assert guarded.used_typing_guard and not shadowed.used_typing_guard
    assert guarded.guards["fees.quote"] == {"type-checking-only"}
    assert shadowed.guards["fees.quote"] == {None}
    with monkeypatch.context() as limited:
        limited.setattr(python_binding_scope, "MAX_BINDING_NODES", 2)
        with pytest.raises(BindingObservationBound):
            verification_reference_index(snapshot)
    assert verification_reference_index(snapshot) is guarded


def test_reference_projections_are_deeply_immutable(tmp_path: Path) -> None:
    path = tmp_path / "test_charge.py"
    path.write_text(
        "import rates as module\nfrom fees import quote\n"
        "def test_charge(client):\n"
        "    module.compute(amount=quote())\n    client.charge()\n"
    )
    snapshot = read_python_ast(path)
    facts = verification_reference_index(snapshot)
    for mapping in (facts.guards, facts.name_uses, facts.attributes, facts.bare_calls):
        assert mapping and all(isinstance(v, frozenset) for v in mapping.values())
        with pytest.raises(TypeError):
            cast("MutableMapping[object, object]", mapping)["other"] = None
    assert isinstance(facts.uncertain_imports, frozenset)
    assert isinstance(facts.flat_tests, frozenset)
    assert isinstance(facts.unresolved_attribute_calls, frozenset)
    assert facts.keyword_arguments == (("amount", 4, 4),)
    use = facts.imported_attribute("module.compute", 4)
    assert use is not None
    with pytest.raises(FrozenInstanceError):
        use.__setattr__("test", "modified")
    assert verification_reference_index(snapshot) is facts
    assert use.test == "test_charge"
