from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

_SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "agent-hygiene.sh"
_CLEAN = "recorded result\n"
_WHITESPACE = "recorded result  \n"


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(
        ["git", *args],
        cwd=repo,
        text=True,
        capture_output=True,
        check=True,
    ).stdout


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    _git(tmp_path, "init", "-q")
    _git(tmp_path, "config", "core.whitespace", "trailing-space")
    (tmp_path / "receipt.log").write_text(_CLEAN, encoding="utf-8")
    _git(tmp_path, "add", "receipt.log")
    _git(
        tmp_path,
        "-c",
        "user.name=Hashmarks Test",
        "-c",
        "user.email=hashmarks@example.invalid",
        "-c",
        "commit.gpgsign=false",
        "commit",
        "-qm",
        "clean baseline",
    )
    return tmp_path


def _hygiene(repo: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["bash", str(_SCRIPT)],
        cwd=repo,
        text=True,
        capture_output=True,
        check=False,
    )


def test_agent_hygiene_accepts_an_unchanged_clean_tree(repo: Path) -> None:
    result = _hygiene(repo)
    assert result.returncode == 0, result.stdout + result.stderr
    assert _git(repo, "status", "--porcelain") == ""


@pytest.mark.parametrize("state", ["unstaged", "staged", "staged-with-clean-worktree"])
def test_agent_hygiene_rejects_receipt_whitespace_without_rewriting_it(
    repo: Path, state: str
) -> None:
    receipt = repo / "receipt.log"
    receipt.write_text(_WHITESPACE, encoding="utf-8")
    if state != "unstaged":
        _git(repo, "add", "receipt.log")
    if state == "staged-with-clean-worktree":
        receipt.write_text(_CLEAN, encoding="utf-8")
    before = receipt.read_bytes()

    result = _hygiene(repo)

    assert result.returncode != 0
    assert "receipt.log:1: trailing whitespace" in result.stdout
    assert receipt.read_bytes() == before
    assert _git(repo, "show", ":receipt.log") == (
        _CLEAN if state == "unstaged" else _WHITESPACE
    )
