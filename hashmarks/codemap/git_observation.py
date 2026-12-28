"""Read-only Git observation for CodeMap base and overlay evidence.

This module observes Git state only. It never mutates a repository, and a
``None`` result always means Git could not prove the fact, never that the
repository is clean.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

from hashmarks.paths import canonical_host_path


def git_common_dir(workspace: Path) -> Path | None:
    """Canonical common directory shared by worktrees, or None if unproven."""
    try:
        completed = subprocess.run(
            ["git", "-C", str(workspace), "rev-parse", "--git-common-dir"],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            check=False,
            timeout=2,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if completed.returncode != 0 or not completed.stdout.strip():
        return None
    value = Path(completed.stdout.strip())
    if not value.is_absolute():
        value = workspace / value
    return canonical_host_path(value)


def git_base_identity(workspace: Path) -> str | None:
    try:
        completed = subprocess.run(
            ["git", "-C", str(workspace), "rev-parse", "HEAD^{tree}"],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            check=False,
            timeout=2,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    value = completed.stdout.strip() if completed.returncode == 0 else ""
    return value or None


def _parse_git_overlay_paths(
    output: bytes, *, state_rel: str | None = None
) -> set[str] | None:
    if not output:
        return set()
    # Missing terminator means the final record is incomplete: unknown.
    if not output.endswith(b"\0"):
        return None
    out, records = set(), output[:-1].split(b"\0")
    i = 0
    while i < len(records):
        if (i := _add_git_overlay_record(records, i, out)) is None:
            return None
    excluded = tuple(value for value in (".hashmarks", state_rel) if value)
    return {
        path
        for path in out
        if not any(path == root or path.startswith(root + "/") for root in excluded)
    }


def _add_git_overlay_record(records: list[bytes], i: int, out: set[str]) -> int | None:
    record, i = records[i], i + 1
    if not record or len(record) < 4:
        return None
    if b"R" in record[:2] or b"C" in record[:2]:
        if i >= len(records) or not records[i]:
            return None
        out.add(os.fsdecode(records[i]).replace("\\", "/"))
        i += 1
    out.add(os.fsdecode(record[3:]).replace("\\", "/"))
    return i


def git_overlay_paths(
    workspace: Path, *, state_rel: str | None = None
) -> set[str] | None:
    """Return paths that differ from HEAD, including staged/untracked/deleted paths.

    None means Git could not prove the overlay, so callers must fall back to
    ordinary filesystem hashing rather than trust a base snapshot.
    """
    try:
        completed = subprocess.run(
            [
                "git",
                "-C",
                str(workspace),
                "status",
                "--porcelain=v1",
                "-z",
                "--untracked-files=all",
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            check=False,
            timeout=5,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if completed.returncode != 0:
        return None
    return _parse_git_overlay_paths(completed.stdout, state_rel=state_rel)
