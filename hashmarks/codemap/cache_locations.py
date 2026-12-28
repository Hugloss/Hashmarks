"""Shared cache-location selection for CodeMap artifacts and base snapshots.

Locations are derived from the Git common-directory anchor when Git can
prove it, and from the workspace itself otherwise. Storage accepts the
resolved locations and never re-derives them.
"""

from __future__ import annotations

import hashlib
import os
from pathlib import Path

from hashmarks.paths import canonical_host_path

from .git_observation import git_common_dir


def _shared_root() -> Path:
    if os.name == "posix":
        base = os.environ.get("XDG_CACHE_HOME")
        if base:
            return canonical_host_path(base) / "hashmarks" / "codemap"
        return canonical_host_path(Path.home() / ".cache" / "hashmarks" / "codemap")
    local = os.environ.get("LOCALAPPDATA")
    if local:
        return canonical_host_path(local) / "Hashmarks" / "codemap"
    return canonical_host_path(Path.home() / ".cache" / "hashmarks" / "codemap")


def repository_cache_key(workspace: Path) -> str:
    anchor = git_common_dir(workspace) or workspace
    return hashlib.sha256(os.fsencode(str(anchor))).hexdigest()[:24]


def default_artifact_db(workspace: Path) -> Path:
    return _shared_root() / repository_cache_key(workspace) / "artifacts.sqlite3"


def default_base_snapshot(workspace: Path, base_identity: str) -> Path:
    return (
        _shared_root()
        / repository_cache_key(workspace)
        / "bases"
        / f"{base_identity}.json"
    )
