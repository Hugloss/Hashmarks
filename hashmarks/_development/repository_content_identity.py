"""Legacy v2 developer-selection repository content identity.

This fingerprint intentionally uses the developer shard selector's source
universe and exclusions. Its digest is not interchangeable with the native
RepositoryIdentity observation or a caller's source policy.
"""

from __future__ import annotations

import hashlib
import os
from pathlib import Path

_REPOSITORY_IDENTITY_EXCLUDED_DIRS = frozenset(
    {
        ".git",
        ".venv",
        ".hashmarks",
        ".pytest_cache",
        "__pycache__",
    }
)
_REPOSITORY_IDENTITY_EXCLUDED_SUFFIXES = frozenset({".pyc", ".pyo"})


def _is_excluded_identity_path(path: Path, excluded_roots: tuple[Path, ...]) -> bool:
    for excluded in excluded_roots:
        if path == excluded or excluded in path.parents:
            return True
    return False


def _repository_identity_files(
    root: Path,
    *,
    excluded_paths: tuple[Path, ...] = (),
) -> tuple[Path, ...]:
    root = root.resolve()
    excluded_roots = tuple(path.resolve() for path in excluded_paths)
    files: list[Path] = []
    # Prune runtime trees before traversal. Filtering after root.rglob() still walks
    # every .venv/.hashmarks/cache entry, which makes source identity pathologically
    # slow on WSL/Windows mounts even though those bytes can never own the identity.
    for current, dirnames, filenames in os.walk(root, topdown=True, followlinks=False):
        directory = Path(current)
        dirnames[:] = sorted(
            name
            for name in dirnames
            if name not in _REPOSITORY_IDENTITY_EXCLUDED_DIRS
            and not (directory / name / ".git").exists()
            and not _is_excluded_identity_path(directory / name, excluded_roots)
        )
        for name in sorted(filenames):
            if name == ".git":
                continue
            path = directory / name
            if path.suffix in _REPOSITORY_IDENTITY_EXCLUDED_SUFFIXES:
                continue
            if _is_excluded_identity_path(path, excluded_roots):
                continue
            if path.is_file():
                files.append(path)
    return tuple(sorted(files, key=lambda path: path.relative_to(root).as_posix()))


def repository_content_identity(
    root: Path,
    *,
    excluded_paths: tuple[Path, ...] = (),
) -> str:
    """Hash *developer test-selection* source scope, not native repository identity.

    This legacy v2 fingerprint intentionally uses the developer shard selector's
    source universe and exclusions. Its digest is not interchangeable with the
    native RepositoryIdentity observation or a caller's source policy.
    """
    root = root.resolve()
    digest = hashlib.sha256()
    digest.update(b"hashmarks.repository-content.v2\0")
    files = _repository_identity_files(root, excluded_paths=excluded_paths)
    for path in files:
        rel = path.relative_to(root).as_posix().encode("utf-8")
        data = path.read_bytes()
        digest.update(len(rel).to_bytes(4, "big"))
        digest.update(rel)
        digest.update(len(data).to_bytes(8, "big"))
        digest.update(data)
    return f"sha256:{digest.hexdigest()}:{len(files)}"


# Explicit semantic name for the existing v2 development selection contract.
# Alias only: never create a second digest algorithm or silently change v2 bytes.
developer_selection_source_identity = repository_content_identity
