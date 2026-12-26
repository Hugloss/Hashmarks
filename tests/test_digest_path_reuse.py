"""Reuse lexical paths across digest operations, never an old filesystem observation."""

import os
from contextlib import closing
from pathlib import Path, PosixPath
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from hashmarks import CodeMap
from hashmarks.digest import FILE_DOMAIN, hash_bytes, hash_file
from hashmarks.file_store import FileDigestStore
from hashmarks.paths import native_file_path


def test_sync_and_reconciliation_reuse_the_discovered_path(tmp_path: Path) -> None:
    rel = "src/member.py"
    path = tmp_path / rel
    path.parent.mkdir()
    path.write_bytes(b"value = 1\n")
    with CodeMap(tmp_path) as cm:
        initial = cm.index.sync()
        prepared = cm.files._member_path(rel)
        store = cm.file_store
        store.reset_stats()
        with patch.object(store, "_metadata", wraps=store._metadata) as probes:
            warm = cm.index.sync()
            assert warm.generation == initial.generation
            assert store.stats()["metadata_checks"] == 1
            assert store.stats()["digest_reuses"] == 1
            assert not cm.index.needs_reconcile(rel)
            assert cm.index.is_current(rel)

            old = path.stat()
            replacement = tmp_path / "replacement"
            replacement.write_bytes(b"value = 2\n")
            os.utime(replacement, ns=(old.st_atime_ns, old.st_mtime_ns))
            replacement.replace(path)
            assert cm.index.needs_reconcile(rel)
            assert not cm.index.is_current(rel)
            assert cm.index.reconcile_path(rel) > warm.generation
            assert cm.index.is_current(rel)
            row = cm.store.file_row(rel)
            assert row is not None and row["file_digest"] == hash_file(path).hash
        assert all(call.args[0] is prepared for call in probes.call_args_list)


def test_forced_batch_reopens_the_prepared_file(tmp_path: Path) -> None:
    path = tmp_path / "member.txt"
    path.write_bytes(b"first")
    with closing(FileDigestStore(tmp_path / "digests.sqlite3")) as store:
        initial = store.digest(path, workspace=tmp_path, relative_path=path.name)
        store.reset_stats()
        with patch.object(Path, "open", autospec=True, side_effect=Path.open) as opened:
            batch = store.digest_many_info(
                [(path, path.name)], workspace=tmp_path, force=True
            )
        assert batch[path.name][0] == initial
        opened.assert_called_once()
        assert opened.call_args.args[0] is path
        assert store.stats()["metadata_checks"] == 2
        assert store.stats()["content_hashes"] == 1


@pytest.mark.parametrize(
    "field", ["st_dev", "st_ino", "st_size", "st_mtime_ns", "st_ctime_ns", "st_mode"]
)
def test_warm_batch_rechecks_each_metadata_field(tmp_path: Path, field: str) -> None:
    path = tmp_path / "member.txt"
    path.write_bytes(b"first")
    files = [(path, path.name)]
    with closing(FileDigestStore(tmp_path / "digests.sqlite3")) as store:
        initial = store.digest_many_info(files, workspace=tmp_path)
        store.reset_stats()
        original_stat = os.stat
        current = path.stat()
        sampled = SimpleNamespace(
            st_dev=current.st_dev,
            st_ino=current.st_ino,
            st_size=current.st_size,
            st_mtime_ns=current.st_mtime_ns,
            st_ctime_ns=current.st_ctime_ns,
            st_mode=current.st_mode,
        )
        if field == "st_mode":
            sampled.st_mode = 0 if current.st_mode & 0o111 else 0o100
        else:
            setattr(sampled, field, getattr(current, field) + 1)

        def stat(target: str | Path, *, follow_symlinks: bool = True) -> object:
            if str(target) == str(path):
                return sampled
            return original_stat(target, follow_symlinks=follow_symlinks)

        with patch.object(os, "stat", side_effect=stat):
            batch = store.digest_many_info(files, workspace=tmp_path)
        assert batch[path.name][0] == initial[path.name][0]
        assert batch[path.name][1] == bool(sampled.st_mode & 0o111)
        assert store.stats()["content_hashes"] == 1
        assert store.stats()["metadata_checks"] == 2
        assert store.stats()["digest_reuses"] == 0


@pytest.mark.skipif(os.name != "posix", reason="literal POSIX backslash")
def test_non_native_inputs_keep_host_spelling_and_native_io(tmp_path: Path) -> None:
    class CustomPath(PosixPath):
        pass

    path = tmp_path / r"src\member.txt"
    path.write_bytes(b"literal")
    (tmp_path / "src").mkdir()
    (tmp_path / "src/member.txt").write_bytes(b"nested")
    expected = hash_bytes(b"literal", domain=FILE_DOMAIN)
    with (
        closing(FileDigestStore(tmp_path / "digests.sqlite3")) as store,
        patch.object(CustomPath, "open", side_effect=AssertionError),
        patch.object(CustomPath, "stat", side_effect=AssertionError),
    ):
        for value in (str(path), CustomPath(path)):
            assert type(native_file_path(value)) is type(path)
            assert hash_file(value) == expected
            assert store.read_bytes_stable(value, max_bytes=7) == (b"literal", expected)
            assert store.digest_many(
                [(value, path.name)], workspace=tmp_path, force=True
            ) == {path.name: expected}


def test_reconciliation_rechecks_every_admission_and_digest(
    tmp_path: Path,
) -> None:
    rel = "src/member.py"
    path = tmp_path / rel
    path.parent.mkdir()
    path.write_text("value = 1\n")
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        store = cm.file_store
        with (
            cm.store.reconciliation_snapshot(),
            patch.object(cm.files, "decide", wraps=cm.files.decide) as decide,
            patch.object(store, "_metadata", wraps=store._metadata) as metadata,
            patch.object(
                Path, "is_symlink", autospec=True, side_effect=Path.is_symlink
            ) as links,
            patch.object(
                Path, "is_file", autospec=True, side_effect=Path.is_file
            ) as regular,
        ):
            for _ in range(3):
                assert not cm.index.needs_reconcile("./src/member.py")
            assert [call.args[0] for call in decide.call_args_list] == [rel] * 3
            for probe in (links, regular, metadata):
                assert [call.args[0] for call in probe.call_args_list].count(path) == 3
            marker = path.parent / ".git"
            marker.mkdir()
            assert cm.index.needs_reconcile(rel)
            assert metadata.call_count == 3
            marker.rmdir()
            assert not cm.index.needs_reconcile(rel)
            assert metadata.call_count == 4


@pytest.mark.parametrize("rule", ['visibility="outline"', "index=false"])
def test_policy_replacement_during_leaf_probe_invalidates_admission(
    tmp_path: Path,
    rule: str,
) -> None:
    rel = "member.py"
    path = tmp_path / rel
    path.write_text("value = 1\n")
    policy = tmp_path / ".hashmarks-context.toml"
    original = Path.is_file
    with CodeMap(tmp_path) as cm:
        cm.index.sync()

        def refresh(leaf: Path) -> bool:
            if leaf == path:
                policy.write_text(f'[[rule]]\npattern="{rel}"\n{rule}\n')
                assert cm.files.refresh_policy()
            return original(leaf)

        with patch.object(Path, "is_file", refresh):
            assert cm.index.needs_reconcile(rel)
        assert cm.index.needs_reconcile(rel)
