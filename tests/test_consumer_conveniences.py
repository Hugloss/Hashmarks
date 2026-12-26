"""Public conveniences that keep consumer wrappers thin without new authority."""

from __future__ import annotations

from pathlib import Path

import pytest
from test_structural_locality import _write

from hashmarks import (
    CodeMap,
    Digest,
    InputCounts,
    RepositoryIdentity,
    TreeIdentity,
    canonical_packet_bytes,
    canonical_packet_json,
    hash_file,
    native_producer_implementation_identity,
    producer_identity_matches,
    tree_identity,
)
from hashmarks.file_store import UnstableFileError


def test_canonical_packet_json_orders_keys_and_rejects_non_finite() -> None:
    assert (
        canonical_packet_json({"b": 1, "a": {"d": 4, "c": 3}})
        == '{"a":{"c":3,"d":4},"b":1}'
    )
    assert canonical_packet_bytes({"b": 1, "a": 2}) == b'{"a":2,"b":1}'
    with pytest.raises(ValueError):
        canonical_packet_json({"value": float("nan")})


def test_producer_identity_matches_reports_only_equality() -> None:
    assert producer_identity_matches(None) is None
    with pytest.raises(ValueError):
        producer_identity_matches(" ")
    assert producer_identity_matches(native_producer_implementation_identity()) is True
    assert producer_identity_matches("sha256:" + "0" * 64) is False


def test_tree_identity_file_and_directory(tmp_path: Path) -> None:
    _write(tmp_path, "a.py", "def a():\n    return 1\n")
    _write(tmp_path, "sub/b.py", "def b():\n    return 2\n")
    file_identity = tree_identity(tmp_path / "a.py")
    assert isinstance(file_identity, TreeIdentity)
    assert file_identity.sha256 == hash_file(tmp_path / "a.py").hash
    assert file_identity.kind == "file"
    assert file_identity.entry_count == 1
    assert file_identity.byte_count == (tmp_path / "a.py").stat().st_size
    directory_identity = tree_identity(tmp_path)
    assert directory_identity.entry_count == 3  # Two files plus the subdirectory.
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


@pytest.mark.parametrize(
    "invalid", [{1: "not-string"}, {"a": [{False: 1}]}, [float("inf")]]
)
def test_canonical_json_rejects_lossy_conversion(invalid: object) -> None:
    for encode in (canonical_packet_json, canonical_packet_bytes):
        with pytest.raises(ValueError):
            encode(invalid)


def test_directory_digest_separates_hashed_and_physical_entries(tmp_path: Path) -> None:
    root = tmp_path / "workspace"
    _write(root, "sub/file", "yes")
    _write(root, "sub/__pycache__/cache", "physical")
    _write(root, "excluded", "ignored")
    observed = tree_identity(root, exclude_paths=("excluded",), verify=True)
    with RepositoryIdentity(
        root, mode="local", state_dir=tmp_path / "state"
    ) as identity:
        native = identity.observe_directory(exclude_paths=("excluded",), verify=True)
    assert observed.kind == "directory"
    assert observed.sha256 == native.inputs.snapshot.hash
    assert observed.freshness == native.inputs.freshness
    assert observed.excluded_paths == ("excluded",)
    assert observed.counts == native.inputs.counts == InputCounts(1, 1, 0, 3)
    assert (
        observed.materialization_counts
        == native.materialization_counts
        == InputCounts(2, 2, 0, 11)
    )
    assert (observed.byte_count, observed.entry_count) == (11, 4)


def test_tree_identity_never_silently_changes_selection(tmp_path: Path) -> None:
    source = tmp_path / "input.txt"
    source.write_bytes(b"sample")
    with pytest.raises(ValueError):
        tree_identity(source, exclude_paths=["input.txt"])
    with pytest.raises(ValueError):
        tree_identity(tmp_path, exclude_paths="input.txt")
    with pytest.raises(ValueError):
        tree_identity(tmp_path, exclude_paths=["../outside"])
    for target in (source, tmp_path):
        link = tmp_path / f"link-{target.name}"
        try:
            link.symlink_to(target, target_is_directory=target.is_dir())
        except OSError:
            pytest.skip("symlinks unavailable")
        with pytest.raises(ValueError):
            tree_identity(link)


def test_ephemeral_codemap_cleans_up_after_exception(tmp_path: Path) -> None:
    _write(tmp_path, "api.py", "def target(): pass\n")
    state_dir: Path | None = None
    with (
        pytest.raises(RuntimeError, match="observation interrupted"),
        CodeMap.ephemeral(tmp_path) as cm,
    ):
        state_dir = cm.state_dir
        cm.index.sync()
        assert state_dir.is_dir()
        raise RuntimeError("observation interrupted")
    assert state_dir is not None and not state_dir.exists()


def test_unstable_file_never_returns_a_tree_identity(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = tmp_path / "changing"
    source.write_bytes(b"first")

    def change_during_read(path: Path) -> Digest:
        digest = hash_file(path)
        with path.open("ab") as stream:
            stream.write(b"x")
        return digest

    monkeypatch.setattr("hashmarks.file_store.hash_file", change_during_read)
    with pytest.raises(UnstableFileError):
        tree_identity(source)
