from __future__ import annotations

import hashlib
import os
import subprocess
from pathlib import Path

import pytest

from hashmarks.codemap import CodeMap
from hashmarks.codemap.cache_locations import (
    _shared_root,
    default_artifact_db,
    default_base_snapshot,
    repository_cache_key,
)
from hashmarks.codemap.git_observation import git_common_dir
from hashmarks.paths import canonical_host_path

pytestmark = pytest.mark.host_git


def _expected_key(anchor: Path) -> str:
    """Independently recompute the frozen key rule from the anchor alone."""
    return hashlib.sha256(os.fsencode(str(canonical_host_path(anchor)))).hexdigest()[
        :24
    ]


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
    subprocess.run(["git", "-C", str(repo), "add", "."], check=True)
    subprocess.run(["git", "-C", str(repo), "commit", "-qm", "base"], check=True)
    return repo


def _common_dir_anchor(repo: Path) -> Path:
    value = Path(_git(repo, "rev-parse", "--git-common-dir"))
    return repo / value if not value.is_absolute() else value


def test_cache_key_is_24_hex_over_common_dir_anchor(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    key = repository_cache_key(repo)
    assert len(key) == 24
    assert all(char in "0123456789abcdef" for char in key)
    assert key == _expected_key(_common_dir_anchor(repo))


def test_sibling_linked_worktree_shares_cache_key(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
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
    assert repository_cache_key(sibling) == repository_cache_key(repo)
    assert repository_cache_key(sibling) == _expected_key(_common_dir_anchor(repo))


def test_non_git_directory_keys_on_workspace_itself(tmp_path: Path) -> None:
    plain = tmp_path / "plain"
    plain.mkdir()
    assert repository_cache_key(plain) == _expected_key(plain)


def _stub_common_dir(monkeypatch: pytest.MonkeyPatch, stdout: str) -> None:
    def fake_run(args: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(args, 0, stdout=stdout, stderr="")

    monkeypatch.setattr(subprocess, "run", fake_run)


def test_relative_and_absolute_common_dirs_agree(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = _repo(tmp_path)
    _stub_common_dir(monkeypatch, ".git\n")
    relative = repository_cache_key(repo)
    _stub_common_dir(monkeypatch, str(repo / ".git") + "\n")
    assert repository_cache_key(repo) == relative == _expected_key(repo / ".git")


@pytest.mark.parametrize("mode", ["missing", "failed", "empty", "timeout"])
def test_unavailable_common_dir_falls_back_to_workspace(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, mode: str
) -> None:
    repo = _repo(tmp_path)

    def fake_run(args: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        if mode == "timeout":
            assert kwargs["timeout"] == 2
            raise subprocess.TimeoutExpired(args, 2)
        if mode == "missing":
            raise OSError("git unavailable")
        if mode == "failed":
            return subprocess.CompletedProcess(args, 128, stdout="", stderr="")
        return subprocess.CompletedProcess(args, 0, stdout=" \n", stderr="")

    monkeypatch.setattr(subprocess, "run", fake_run)
    assert repository_cache_key(repo) == _expected_key(repo)


@pytest.mark.skipif(os.name != "posix", reason="POSIX cache root")
def test_shared_root_uses_xdg_cache_home_on_posix(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "xdg"))
    assert (
        _shared_root()
        == canonical_host_path(tmp_path / "xdg") / "hashmarks" / "codemap"
    )


@pytest.mark.skipif(os.name != "posix", reason="POSIX cache root")
def test_shared_root_defaults_under_home_cache_on_posix(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("XDG_CACHE_HOME", raising=False)
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    assert _shared_root() == (
        canonical_host_path(Path.home() / ".cache") / "hashmarks" / "codemap"
    )


@pytest.mark.skipif(os.name == "posix", reason="off-POSIX root only runs on Windows")
def test_shared_root_uses_local_app_data_off_posix(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    assert _shared_root() == (
        canonical_host_path(tmp_path / "local") / "Hashmarks" / "codemap"
    )


def test_default_paths_assemble_shared_root_key_and_filenames(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    repo = _repo(tmp_path)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "cache"))
    root = (
        canonical_host_path(tmp_path / "cache")
        / ("hashmarks" if os.name == "posix" else "Hashmarks")
        / "codemap"
    )
    assert default_artifact_db(repo) == (
        root / repository_cache_key(repo) / "artifacts.sqlite3"
    )
    assert default_base_snapshot(repo, "deadbeef") == (
        root / repository_cache_key(repo) / "bases" / "deadbeef.json"
    )


def test_git_common_dir_resolves_relative_and_absolute(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = _repo(tmp_path)
    _stub_common_dir(monkeypatch, ".git\n")
    assert git_common_dir(repo) == canonical_host_path(repo / ".git")
    _stub_common_dir(monkeypatch, str(repo / ".git") + "\n")
    assert git_common_dir(repo) == canonical_host_path(repo / ".git")


def test_git_common_dir_unavailable_returns_none(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = _repo(tmp_path)

    def fake_run(args: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        raise OSError("git unavailable")

    monkeypatch.setattr(subprocess, "run", fake_run)
    assert git_common_dir(repo) is None


def test_caller_overrides_bypass_default_artifact_db(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    repo = _repo(tmp_path)
    artifact_db = tmp_path / "explicit-artifacts.sqlite3"
    with CodeMap(repo, state_dir=tmp_path / "state", artifact_db=artifact_db) as cm:
        assert cm.artifacts.db_path == canonical_host_path(artifact_db)
        assert cm.artifacts.db_path != default_artifact_db(repo)


def test_status_reader_sees_sibling_first_write_without_creating_a_cache(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cache = tmp_path / "cache"
    monkeypatch.setenv("XDG_CACHE_HOME", str(cache))
    monkeypatch.setenv("LOCALAPPDATA", str(cache))
    repo = _repo(tmp_path)
    sibling = tmp_path / "sibling"
    _git(repo, "worktree", "add", "-q", "--detach", str(sibling), "HEAD")
    with CodeMap(repo) as reader:
        assert reader.index.status()["artifact_count"] == 0
        assert reader.artifacts.decoded_reuse_economics()["entries"] == 0
        assert not cache.exists()
        with CodeMap(sibling) as writer:
            assert writer.index.sync().parsed_artifacts == 1
        assert reader.index.status()["artifact_count"] == 1
        result = reader.index.sync()
        assert result.reused_artifacts == result.base_snapshot_reused == 1
        assert reader.source.symbol("alpha")["matches"]
    assert len(list(cache.rglob("artifacts.sqlite3"))) == 1


def test_ephemeral_clean_git_sync_leaves_no_shared_cache(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cache = tmp_path / "cache"
    monkeypatch.setenv("XDG_CACHE_HOME", str(cache))
    monkeypatch.setenv("LOCALAPPDATA", str(cache))
    repo = _repo(tmp_path)
    with CodeMap.ephemeral(repo) as cm:
        state = cm.state_dir
        assert cm.index.sync().base_identity == _git(repo, "rev-parse", "HEAD^{tree}")
        assert cm.source.symbol("alpha")["matches"]
    assert not state.exists()
    assert not cache.exists()
    assert not (repo / ".hashmarks").exists()
