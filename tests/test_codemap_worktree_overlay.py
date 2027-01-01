from __future__ import annotations

import subprocess
from dataclasses import dataclass
from typing import TYPE_CHECKING
from unittest.mock import DEFAULT, Mock

import pytest

from hashmarks.codemap import CodeMap
from hashmarks.codemap.cache_locations import default_base_snapshot
from hashmarks.codemap.git_observation import (
    _parse_git_overlay_paths,
    git_base_identity,
    git_overlay_paths,
)
from hashmarks.codemap.parsers import artifact_key_for
from hashmarks.codemap.providers import TreeSitterRangeProvider

if TYPE_CHECKING:
    from pathlib import Path

    from hashmarks.codemap.providers import StructuralNode, StructuralTree

pytestmark = pytest.mark.host_git


def _git(repo: Path, *args: str) -> str:
    return subprocess.check_output(["git", "-C", str(repo), *args], text=True).strip()


def _repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    subprocess.run(
        ["git", "-C", str(repo), "config", "user.email", "t@example.invalid"],
        check=True,
    )
    subprocess.run(["git", "-C", str(repo), "config", "user.name", "T"], check=True)
    (repo / "a.py").write_text("def alpha():\n    return 1\n")
    (repo / "b.py").write_text("def beta():\n    return 2\n")
    subprocess.run(["git", "-C", str(repo), "add", "."], check=True)
    subprocess.run(["git", "-C", str(repo), "commit", "-qm", "base"], check=True)
    return repo


def test_clean_base_sync_publishes_shared_snapshot(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "cache"))
    repo = _repo(tmp_path)
    with CodeMap(repo) as codemap:
        result = codemap.index.sync()
    base = git_base_identity(repo)
    assert base is not None
    snapshot = default_base_snapshot(repo, base)
    assert snapshot.is_relative_to(tmp_path / "cache")
    assert snapshot.is_file()
    assert result.overlay_paths == 0


def test_sibling_worktree_reuses_clean_base_snapshot_and_keeps_dirty_overlay_local(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "cache"))
    repo = _repo(tmp_path)
    with CodeMap(repo) as codemap:
        first = codemap.index.sync()
    sibling = tmp_path / "sibling"
    subprocess.run(
        [
            "git",
            "-C",
            str(repo),
            "worktree",
            "add",
            "-q",
            "--detach",
            str(sibling),
            "HEAD",
        ],
        check=True,
    )
    # The sibling uses a different workspace DB/state, but same common-dir artifact/base cache.
    with CodeMap(sibling) as codemap:
        reused = codemap.index.sync()
    assert reused.base_snapshot_reused == 2
    assert reused.parsed_artifacts == 0
    (sibling / "b.py").write_text("def beta():\n    return 3\n")
    with CodeMap(sibling) as codemap:
        dirty = codemap.index.sync()
    assert dirty.overlay_paths == 1
    assert dirty.base_snapshot_reused == 1
    assert codemap is not None


def test_assume_unchanged_path_must_match_snapshot_bytes_before_reuse(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "cache"))
    repo = _repo(tmp_path)
    with CodeMap(repo) as codemap:
        codemap.index.sync()

    subprocess.run(
        ["git", "-C", str(repo), "update-index", "--assume-unchanged", "a.py"],
        check=True,
    )
    (repo / "a.py").write_text("def omega():\n    return 1\n", encoding="utf-8")

    assert _git(repo, "status", "--porcelain") == ""
    assert git_overlay_paths(repo) == set()

    with CodeMap(repo) as codemap:
        result = codemap.index.sync()
        assert result.overlay_paths == 0
        assert result.base_snapshot_reused == 1
        assert result.parsed_artifacts == 1
        assert codemap.store.symbol("alpha") == []
        assert codemap.store.symbol("omega")


class _EmptyNode:
    type = "module"
    start_byte = 0
    end_byte = 0
    start_point = (0, 0)
    end_point = (0, 0)
    children: tuple[StructuralNode, ...] = ()
    named_children: tuple[StructuralNode, ...] = ()

    def child_by_field_name(self, _name: str, /) -> None:
        return None


@dataclass
class _EmptyTree:
    root_node: StructuralNode


class _EmptyParser:
    def parse(self, _source: bytes, /) -> StructuralTree:
        return _EmptyTree(_EmptyNode())


def _range_provider(version: str) -> TreeSitterRangeProvider:
    return TreeSitterRangeProvider(lambda _: _EmptyParser(), version=version)


@pytest.mark.parametrize("next_provider", ["unavailable", "v2"])
def test_base_snapshot_requires_current_parser_provider_identity(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, next_provider: str
) -> None:
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "cache"))
    repo = _repo(tmp_path)
    with CodeMap(repo, range_provider=_range_provider("v1")) as codemap:
        codemap.index.sync()
        before = {}
        for path in ("a.py", "b.py"):
            row = codemap.store.file_row(path)
            assert row is not None
            before[path] = str(row["artifact_key"])

    provider = (
        TreeSitterRangeProvider(None)
        if next_provider == "unavailable"
        else _range_provider(next_provider)
    )
    with CodeMap(repo, range_provider=provider) as codemap:
        result = codemap.index.sync()
        assert result.base_snapshot_reused == 0
        assert result.parsed_artifacts == 2
        for path in ("a.py", "b.py"):
            row = codemap.store.file_row(path)
            assert row is not None
            assert str(row["artifact_key"]) != before[path]
            assert str(row["artifact_key"]) == artifact_key_for(
                str(row["file_digest"]),
                "python",
                range_provider=codemap.index.range_provider,
            )


def test_base_snapshot_reprojects_current_python_module_identity(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "cache"))
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    subprocess.run(
        ["git", "-C", str(repo), "config", "user.email", "t@example.invalid"],
        check=True,
    )
    subprocess.run(["git", "-C", str(repo), "config", "user.name", "T"], check=True)
    (repo / "src" / "pkg").mkdir(parents=True)
    source = repo / "src" / "pkg" / "mod.py"
    source.write_text("def run():\n    return 1\n", encoding="utf-8")
    manifest = repo / "pyproject.toml"
    manifest.write_text(
        "[project]\nname='fixture'\nversion='0.0.0'\n"
        "[tool.setuptools.package-dir]\n\"\"='src'\n",
        encoding="utf-8",
    )
    subprocess.run(["git", "-C", str(repo), "add", "."], check=True)
    subprocess.run(["git", "-C", str(repo), "commit", "-qm", "base"], check=True)

    with CodeMap(repo) as codemap:
        codemap.index.sync()
        before = codemap.store.file_row("src/pkg/mod.py")
        assert before is not None
        assert before["module_name"] == "pkg.mod"

    manifest.write_text(
        "[project]\nname='fixture'\nversion='0.0.0'\n",
        encoding="utf-8",
    )
    assert git_overlay_paths(repo) == {"pyproject.toml"}

    with CodeMap(repo) as codemap:
        result = codemap.index.sync()
        after = codemap.store.file_row("src/pkg/mod.py")
        assert after is not None
        assert result.base_snapshot_reused == 1
        assert after["module_name"] == "src.pkg.mod"


def test_git_overlay_paths_includes_rename_origin_and_untracked_file(
    tmp_path: Path,
) -> None:
    repo = _repo(tmp_path)
    subprocess.run(["git", "-C", str(repo), "mv", "a.py", "renamed.py"], check=True)
    (repo / "new.py").write_text("value = 1\n", encoding="utf-8")

    assert git_overlay_paths(repo) == {"a.py", "renamed.py", "new.py"}


def test_fastidentity_overlay_is_visible_unless_it_is_the_active_state(
    tmp_path: Path,
) -> None:
    repo = _repo(tmp_path)
    directory = repo / ".fastidentity"
    directory.mkdir()
    (directory / "source.py").write_text("VALUE = 1\n", encoding="utf-8")

    assert git_overlay_paths(repo) == {".fastidentity/source.py"}
    assert git_overlay_paths(repo, state_rel=".fastidentity") == set()


def test_current_map_validates_base_without_repeated_payload_or_path_reads(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from unittest.mock import patch

    from hashmarks.store import _decode_reuse

    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "cache"))
    # Enough for both bindings. A map hit need not retain two full artifacts.
    monkeypatch.setattr(_decode_reuse, "_MAX_CACHED_PAYLOAD_CHARS", 1024)
    repo = _repo(tmp_path)
    with CodeMap(repo) as cm:
        cold = cm.index.sync()
        first = cm.structure.navigation_profile(overlap=True)
        # Only an explicit base observation primes the shared binding cache.
        assert cm.index.sync().base_snapshot_reused == 2
        statements: list[str] = []
        cm.artifacts._db.set_trace_callback(statements.append)
        with patch.object(cm.store, "file_row", wraps=cm.store.file_row) as per_path:
            warm = cm.index.sync()
            per_path.assert_not_called()
        assert warm.generation == cold.generation
        assert warm.base_snapshot_reused == warm.reused_artifacts == 2
        assert warm.economics["persisted_file_writes"] == 0
        assert cm.structure.navigation_profile(overlap=True) == first
        assert not any("SELECT payload FROM artifact" in sql for sql in statements)
        assert any("data_version" in sql for sql in statements)
        row = cm.store.file_row("a.py")
        assert row is not None
        # A map hit is independent of the continued presence of a shared artifact.
        cm.artifacts.delete(row["artifact_key"])
        missing = cm.index.sync()
        assert missing.base_snapshot_reused == 1
        assert missing.reused_artifacts == 2
        assert missing.generation == cold.generation
        assert cm.store.symbol("alpha")


@pytest.mark.parametrize("field", ["artifact_key", "file_digest", "language", "parser"])
def test_misbound_artifact_cannot_publish_into_an_empty_map(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, field: str
) -> None:
    import json
    import sqlite3

    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "cache"))
    repo = _repo(tmp_path)
    artifacts = tmp_path / "shared.sqlite3"
    with CodeMap(repo, state_dir=tmp_path / "first", artifact_db=artifacts) as cm:
        canonical = cm.index.sync()
        row = cm.store.file_row("a.py")
        assert row is not None
        key = row["artifact_key"]
        original = cm.artifacts.get(key)
        assert original is not None
        corrupt = original.as_dict()
        corrupt[field] = "different"
        corrupt["symbols"] = []
    with sqlite3.connect(artifacts) as writer:
        writer.execute(
            "UPDATE artifact SET payload=? WHERE artifact_key=?",
            (json.dumps(corrupt), key),
        )
    with CodeMap(repo, state_dir=tmp_path / "second", artifact_db=artifacts) as cm:
        # A stale starting digest forces the second lookup after a stable read.
        recovered, reused = cm.index._parse_or_reuse(
            "a.py", repo / "a.py", "python", "outdated"
        )
        assert not reused
        assert recovered == original
        result = cm.index.sync()
        assert cm.store.symbol("alpha")
        assert result.workspace_fingerprint == canonical.workspace_fingerprint
        assert result.base_snapshot_reused == result.reused_artifacts == 1
        assert result.parsed_artifacts == 1


def test_navigation_sync_observes_workspace_without_git_snapshot_accounting(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import os
    from unittest.mock import patch

    from hashmarks.codemap import indexing_lifecycle as lifecycle

    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "cache"))
    repo = _repo(tmp_path)
    base = git_base_identity(repo)
    assert base is not None
    snapshot = default_base_snapshot(repo, base)
    with CodeMap(repo, state_dir=tmp_path / "state") as cm:
        with (
            patch.object(lifecycle, "git_base_identity", side_effect=AssertionError),
            patch.object(lifecycle, "git_overlay_paths", side_effect=AssertionError),
            patch.object(
                lifecycle, "default_base_snapshot", side_effect=AssertionError
            ),
            patch.object(cm.artifacts, "binding", side_effect=AssertionError),
        ):
            first = cm.structure.navigation_profile(overlap=True)
            assert cm.structure.navigation_profile(overlap=True) == first
            assert not snapshot.exists()
        explicit = cm.index.sync()
        assert explicit.base_identity == base
        assert explicit.overlay_paths == 0
        assert snapshot.is_file()
        clean = snapshot.read_bytes()
        assert cm.index.sync().base_snapshot_reused == 2

        source = repo / "a.py"
        before = source.stat()
        source.write_text("def alpha():\n    return 3\n")
        os.utime(source, ns=(before.st_atime_ns, before.st_mtime_ns))
        (repo / "b.py").unlink()
        (repo / "extra.py").write_text("def extra(): return 42\n")
        with patch.object(lifecycle, "git_overlay_paths", side_effect=AssertionError):
            changed = cm.structure.navigation_profile(overlap=True)
            assert changed["repository_identity"] != first["repository_identity"]
            assert cm.store.paths() == {"a.py", "extra.py"}
            assert cm.index.is_current("a.py")
            assert cm.index.is_current("extra.py")
            assert snapshot.read_bytes() == clean
            observed = cm.index.publication_binding()
        dirty = cm.index.sync()
        assert (dirty.generation, dirty.workspace_fingerprint) == observed
        assert dirty.base_identity == base
        assert dirty.overlay_paths == 3
        assert dirty.base_snapshot_reused == 0
        assert cm.structure.navigation_profile(overlap=True) == changed


@pytest.mark.parametrize(
    ("output", "expected"),
    [
        (b"", set()),
        (b" M a.py\0", {"a.py"}),
        (b"MM a.py\0UU conflict.py\0 A new.py\0", {"a.py", "conflict.py", "new.py"}),
        (b" T  name with spaces.py\0", {" name with spaces.py"}),
        (b" M a.py\0?? new.py\0", {"a.py", "new.py"}),
        (b" D a.py\0", {"a.py"}),
        (b"R  renamed.py\0a.py\0", {"renamed.py", "a.py"}),
        (b"C  copy.py\0orig.py\0", {"copy.py", "orig.py"}),
        (" M café.py\0".encode(), {"café.py"}),
    ],
)
def test_parse_git_overlay_paths_accepts_complete_records(
    output: bytes, expected: set[str]
) -> None:
    assert _parse_git_overlay_paths(output) == expected


@pytest.mark.parametrize(
    "output",
    [
        b"XY .hashmarks/state\0",
        b" M:.hashmarks/state\0",
        b" M a.py\0   b.py\0",
        b"?? new.py\0?M file.py\0",
        b"C  copy.py\0",
        b" M a.py",  # final record without its NUL terminator
        b" M a.py\0 M b.py",  # valid prefix, incomplete final record
        b"R  renamed.py\0",  # rename destination with no origin
        b"R  renamed.py",  # rename destination, unterminated
        b"R  renamed.py\0\0",  # rename with an empty origin
        b"C  copy.py\0\0",  # copy with an empty origin
        b" M a.py\0\0 M b.py\0",  # empty record inside a nonempty stream
        b"\0 M a.py\0",  # leading empty record
        b"\0",  # lone terminator is an empty record, not empty output
        b" M\0",  # record too short to carry a path
    ],
)
def test_parse_git_overlay_paths_rejects_incomplete_records(output: bytes) -> None:
    assert _parse_git_overlay_paths(output) is None


def test_parse_git_overlay_paths_still_excludes_state_paths() -> None:
    assert _parse_git_overlay_paths(
        b"?? .hashmarks/state.json\0 M a.py\0", state_rel=".hashmarks"
    ) == {"a.py"}


def _stub_git_status(monkeypatch: pytest.MonkeyPatch, stdout: bytes) -> None:
    def intercept(args: list[str], **kwargs: object) -> object:
        if "status" in args:
            assert args[3:] == [
                "status",
                "--porcelain=v1",
                "-z",
                "--untracked-files=all",
            ]
            assert kwargs["timeout"] == 5
            return subprocess.CompletedProcess(args, 0, stdout=stdout, stderr=b"")
        return DEFAULT

    monkeypatch.setattr(
        subprocess, "run", Mock(wraps=subprocess.run, side_effect=intercept)
    )


def test_git_probes_time_out_as_unknown(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def timeout(args: list[str], **kwargs: object) -> None:
        seconds = 5 if "status" in args else 2
        assert kwargs["timeout"] == seconds
        raise subprocess.TimeoutExpired(args, seconds)

    monkeypatch.setattr(subprocess, "run", timeout)
    assert git_base_identity(tmp_path) is None
    assert git_overlay_paths(tmp_path) is None


def test_git_overlay_paths_returns_none_for_truncated_status(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = _repo(tmp_path)
    _stub_git_status(monkeypatch, b" M a.py")
    assert git_overlay_paths(repo) is None


def test_git_overlay_paths_accepts_complete_status(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = _repo(tmp_path)
    _stub_git_status(monkeypatch, b" M a.py\0?? new.py\0")
    assert git_overlay_paths(repo) == {"a.py", "new.py"}


def test_unknown_overlay_neither_reads_nor_replaces_clean_base_snapshot(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from hashmarks.codemap import indexing_lifecycle as lifecycle

    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "cache"))
    repo = _repo(tmp_path)
    base = git_base_identity(repo)
    assert base is not None
    snapshot = default_base_snapshot(repo, base)
    with CodeMap(repo) as codemap:
        codemap.index.sync()
        assert snapshot.is_file()
        clean = snapshot.read_bytes()
        monkeypatch.setattr(lifecycle, "git_base_identity", lambda _ws: base)
        monkeypatch.setattr(lifecycle, "git_overlay_paths", lambda *a, **k: None)
        observed = codemap.index._sync_base_snapshot(full=True)
        assert observed.overlay_paths is None
        assert observed.payload is None
        codemap.index._sync_write_base_snapshot(
            full=True, base_identity=base, overlay_paths=None, skipped=0
        )
        assert snapshot.read_bytes() == clean


def test_skipped_base_snapshot_reports_skipped_not_zero(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "cache"))
    repo = _repo(tmp_path)
    with CodeMap(repo) as codemap:
        result = codemap.index.sync(include_base_snapshot=False)
    assert result.overlay_paths is None
    assert result.overlay_observation == "skipped"
    assert result.as_dict()["overlay_observation"] == "skipped"


def test_unknown_overlay_write_does_not_mint_base_snapshot(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "cache"))
    repo = _repo(tmp_path)
    base = git_base_identity(repo)
    assert base is not None
    snapshot = default_base_snapshot(repo, base)
    assert not snapshot.exists()
    with CodeMap(repo) as codemap:
        codemap.index._sync_write_base_snapshot(
            full=True, base_identity=base, overlay_paths=None, skipped=0
        )
    assert not snapshot.exists()


@pytest.mark.parametrize("output", [b" M a.py", b"\0", b"XY .hashmarks/state\0"])
def test_truncated_status_sync_uses_current_bytes_without_base_snapshot(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, output: bytes
) -> None:
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "cache"))
    repo = _repo(tmp_path)
    base = git_base_identity(repo)
    assert base is not None
    snapshot = default_base_snapshot(repo, base)
    with CodeMap(repo) as codemap:
        codemap.index.sync()
        clean = snapshot.read_bytes()

    (repo / "a.py").write_text("def omega():\n    return 1\n", encoding="utf-8")

    _stub_git_status(monkeypatch, output)
    assert git_base_identity(repo) == base
    assert git_overlay_paths(repo) is None
    with CodeMap(repo) as codemap:
        result = codemap.index.sync()
        assert result.base_snapshot_reused == 0
        assert result.overlay_paths is None
        assert result.overlay_observation == "unknown"
        assert result.as_dict()["overlay_paths"] is None
        assert result.as_dict()["overlay_observation"] == "unknown"
        assert codemap.store.symbol("alpha") == []
        assert codemap.store.symbol("omega")
        assert snapshot.read_bytes() == clean
        snapshot.unlink()
        codemap.index.sync()
        assert not snapshot.exists()


@pytest.mark.parametrize(
    ("reply", "count", "state"),
    [
        (b"", 0, "observed"),
        (b" M a.py\0", 1, "observed"),
        (b"?? .hashmarks/local.json\0", 0, "observed"),
        (b" M a.py", None, "unknown"),
        (None, None, "unknown"),
    ],
)
def test_overlay_reporting_agrees_across_sync_consumers(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    reply: bytes | None,
    count: int | None,
    state: str,
) -> None:
    import json

    from hashmarks.cli import main
    from hashmarks.codemap.service import PROTOCOL, CodeMapService

    repo = _repo(tmp_path)
    if count or state == "unknown":
        (repo / "a.py").write_text("def revised(): return 3\n")
    calls = 0

    def status(args: list[str], **kwargs: object) -> object:
        nonlocal calls
        if "status" not in args:
            return DEFAULT
        calls += 1
        return subprocess.CompletedProcess(
            args, 128 if reply is None else 0, stdout=reply or b""
        )

    monkeypatch.setattr(
        subprocess, "run", Mock(wraps=subprocess.run, side_effect=status)
    )
    with CodeMap.ephemeral(repo) as cm:
        api = cm.index.sync()
        assert calls == 1
        if count or state == "unknown":
            assert cm.store.symbol("revised")
        service = CodeMapService(repo)
        service._codemap = cm
        wire = service.dispatch({"protocol": PROTOCOL, "op": "sync"})["result"]
        assert calls == 2
    assert main(["--workspace", str(repo), "map", "sync"]) == 0
    cli = json.loads(capsys.readouterr().out)
    assert calls == 3
    for result in (api.as_dict(), wire, cli):
        assert result["overlay_paths"] == count
        assert result["overlay_observation"] == state


def test_compact_locality_keeps_a_full_sync_without_git_snapshot_work(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import os
    from unittest.mock import patch

    from hashmarks.codemap import indexing_lifecycle as lifecycle

    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "cache"))
    repo = _repo(tmp_path)
    base = git_base_identity(repo)
    assert base is not None
    snapshot = default_base_snapshot(repo, base)
    target = "a.py::alpha"
    with CodeMap(repo, state_dir=tmp_path / "state") as cm:
        with (
            patch.object(lifecycle, "git_base_identity", side_effect=AssertionError),
            patch.object(lifecycle, "git_overlay_paths", side_effect=AssertionError),
            patch.object(
                lifecycle, "default_base_snapshot", side_effect=AssertionError
            ),
        ):
            first = cm.structure.locality(target, result_mode="source-tests")
            for mode in (
                "member",
                "member-brief",
                "dependents",
                "dependents-context",
                "dependents-witnesses",
            ):
                packet = cm.structure.locality(target, result_mode=mode)
                assert packet["freshness"] == first["freshness"]
            assert (
                cm.context.find_member_brief(
                    "alpha", limit=20, result_mode="source-tests"
                )["source_tests"]
                == first
            )
            assert not snapshot.exists()
        explicit = cm.index.sync()
        assert explicit.base_identity == base and snapshot.is_file()
        assert cm.structure.locality(target, result_mode="source-tests") == first
        path = repo / "a.py"
        before = path.stat()
        path.write_text("def alpha():\n    return 3\n")
        os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))
        (repo / "b.py").unlink()
        (repo / "c.py").write_text("def gamma(): pass\n")
        with patch.object(lifecycle, "git_base_identity", side_effect=AssertionError):
            changed = cm.structure.locality(target, result_mode="source-tests")
        assert changed["target_source_identity"] != first["target_source_identity"]
        assert "return 3" in str(changed["definition"])
        assert cm.store.paths() == {"a.py", "c.py"}
        observed = cm.index.publication_binding()
        dirty = cm.index.sync()
        assert (dirty.generation, dirty.workspace_fingerprint) == observed
        assert dirty.overlay_paths == 3
