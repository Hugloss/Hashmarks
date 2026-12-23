"""Public conveniences that keep consumer wrappers thin without new authority."""

from __future__ import annotations

from pathlib import Path

import pytest
from test_structural_locality import _write

from hashmarks import (
    CodeMap,
    TreeIdentity,
    canonical_packet_bytes,
    canonical_packet_json,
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
