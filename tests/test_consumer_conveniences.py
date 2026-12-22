"""Public conveniences that keep consumer wrappers thin without new authority."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from contract_assertions import assert_records
from test_structural_locality import _codemap, _write

from hashmarks import (
    CodeMap,
    LocalityEvidence,
    TreeIdentity,
    canonical_packet_bytes,
    canonical_packet_json,
    locality_evidence,
    native_producer_implementation_identity,
    producer_identity_matches,
    tree_identity,
)


def test_canonical_packet_json_orders_keys_and_rejects_non_finite() -> None:
    assert (
        canonical_packet_json({"b": 1, "a": {"d": 4, "c": 3}})
        == '{"a":{"c":3,"d":4},"b":1}'
    )
    assert canonical_packet_bytes({"b": 1, "a": 2}) == b'{"a":2,"b":1}'
    with pytest.raises(ValueError):
        canonical_packet_json({"value": float("nan")})


def test_producer_identity_matches_reports_only_equality() -> None:
    assert producer_identity_matches(None) is True
    assert producer_identity_matches(native_producer_implementation_identity()) is True
    assert producer_identity_matches("sha256:" + "0" * 64) is False


def test_tree_identity_file_and_directory(tmp_path: Path) -> None:
    _write(tmp_path, "a.py", "def a():\n    return 1\n")
    _write(tmp_path, "sub/b.py", "def b():\n    return 2\n")
    file_identity = tree_identity(tmp_path / "a.py")
    assert isinstance(file_identity, TreeIdentity)
    assert file_identity.entry_count == 1
    assert file_identity.byte_count == (tmp_path / "a.py").stat().st_size
    directory_identity = tree_identity(tmp_path)
    assert directory_identity.entry_count == 3  # Two files plus the root entry.
    assert directory_identity.byte_count > file_identity.byte_count
    excluded = tree_identity(tmp_path, exclude_paths=["sub"])
    assert excluded.entry_count == 1
    assert excluded.byte_count == file_identity.byte_count
    assert excluded.sha256 != directory_identity.sha256
    with pytest.raises(ValueError):
        tree_identity(tmp_path / "missing.py")


def test_ephemeral_codemap_owns_disposable_state(tmp_path: Path) -> None:
    _write(tmp_path, "api.py", "def target():\n    return 1\n")
    with CodeMap.ephemeral(tmp_path) as codemap:
        state_dir = codemap.state_dir
        assert codemap.index.sync().generation == 1
        assert codemap.structure.navigation_profile(path="api.py", limit=1)["targets"]
    assert not state_dir.exists()


def test_locality_evidence_projects_target_without_reobservation(
    tmp_path: Path,
) -> None:
    _write(
        tmp_path,
        "api.py",
        "def helper():\n    return 1\n\ndef adapter():\n    return helper()\n",
    )
    with _codemap(tmp_path) as cm:
        packet = cm.structure.locality("api.py::adapter", max_depth=1)
    view = locality_evidence(packet)
    assert isinstance(view, LocalityEvidence)
    assert view.target == "api.py::adapter"
    assert view.evidence_identity == packet["evidence_identity"]
    assert view.nodes == tuple(assert_records(packet["nodes"]))
    target = view.target_node()
    assert target is not None and target["symbol_id"] == view.target_symbol_id
    assert target["qualname"] == "adapter"
    assert view.node(view.target_symbol_id) == target
    assert view.node("missing-symbol") is None
    target["qualname"] = "forged"
    assert view.target_node()["qualname"] == "adapter"
    with pytest.raises(ValueError):
        view.node("")
    with pytest.raises(ValueError):
        locality_evidence({"schema": "unknown"})


def test_locality_evidence_requires_identity_bindings(tmp_path: Path) -> None:
    _write(tmp_path, "api.py", "def target():\n    return 1\n")
    with _codemap(tmp_path) as cm:
        packet = cm.structure.locality("api.py::target", max_depth=1)
    for key in ("target_symbol_id", "repository_identity", "evidence_identity"):
        changed = dict(packet)
        del changed[key]
        with pytest.raises(ValueError):
            locality_evidence(changed)
    assert json.dumps(packet)  # Packet itself remains JSON-serializable.
