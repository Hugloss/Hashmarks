from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path, PurePath, PurePosixPath, PureWindowsPath

_GLOB_CHARS = frozenset("*?[")
_NATIVE_PATH_TYPE = type(Path())


def native_file_path(value: str | Path) -> Path:
    """Reuse a native spelling without resolving it or trusting subclass I/O."""
    if isinstance(value, str) or type(value) is not _NATIVE_PATH_TYPE:
        return Path(value)
    return value


def absolute_file_path(value: str | Path) -> tuple[str, Path]:
    """Prepare a lexical absolute spelling and native path without resolving links."""
    raw = os.fspath(value)
    absolute = os.path.abspath(raw)
    if (
        not isinstance(value, str)
        and type(value) is _NATIVE_PATH_TYPE
        and raw == absolute
    ):
        return absolute, value
    return absolute, Path(absolute)


def _name_and_suffix(path: str) -> tuple[str, str]:
    member = PurePath(path)
    return member.name, member.suffix


_cached_name_and_suffix = lru_cache(maxsize=4096)(_name_and_suffix)


def member_name_and_suffix(path: str) -> tuple[str, str]:
    """Share only host-lexical filename parts, keyed by the exact spelling."""
    if type(path) is str and len(path) <= 512:
        return _cached_name_and_suffix(path)
    return _name_and_suffix(path)


def _raw_path(value: str | Path) -> str:
    raw = os.fspath(value)
    if "\x00" in raw:
        raise ValueError("input path contains NUL byte")
    return raw.replace("\\", "/")


def canonical_host_path(value: str | Path) -> Path:
    """Return one stable host/control-path spelling.

    Host/control paths identify filesystem objects owned or observed by the
    process (workspace roots, cache roots, SQLite files, watcher roots). They
    are canonicalized exactly once so later ``chdir()`` calls, ``..`` segments,
    and symlinked ancestors cannot change their meaning.

    This helper must *not* be used for workspace identity leaves: identity
    paths are lexical and relative so final symlinks remain symlinks rather
    than being replaced by their targets.
    """
    raw = os.fspath(value)
    if "\x00" in raw:
        raise ValueError("host path contains NUL byte")
    # A native absolute path needs no reconstruction or home expansion.
    # Resolve it again even if its spelling was canonical on a previous read.
    if (
        not isinstance(value, str)
        and type(value) is _NATIVE_PATH_TYPE
        and value.is_absolute()
    ):
        return value.resolve(strict=False)
    return Path(raw).expanduser().resolve(strict=False)


def sqlite_identity_exclusions(db_path: str | Path) -> tuple[Path, ...]:
    """Canonical paths owned by one SQLite database, including sidecars."""
    db = canonical_host_path(db_path)
    return tuple(
        canonical_host_path(candidate)
        for candidate in (
            db,
            Path(str(db) + "-wal"),
            Path(str(db) + "-shm"),
            Path(str(db) + "-journal"),
        )
    )


def canonical_event_relative_path(
    root: str | Path,
    event_path: str | Path,
) -> str | None:
    """Map a watcher event to a canonical relative path without following leaf.

    Watcher paths are observations, not identity authority. Canonicalize the
    event parent so symlink aliases of the workspace collapse, but preserve the
    final path component so a symlink leaf is still identified as the link.
    Events whose canonical parent is outside ``root`` are ignored.
    """
    canonical_root = canonical_host_path(root)
    raw = Path(event_path)
    if not raw.is_absolute():
        raw = canonical_root / raw

    candidate = canonical_host_path(raw.parent) / raw.name
    try:
        rel = candidate.relative_to(canonical_root).as_posix()
    except ValueError:
        return None
    return normalize_relative_path(rel)


def _normalize_spelling(raw: str) -> str:
    # The caller already normalized separators and rejected NUL. Empty
    # components include absolute paths, UNC roots and repeated separators.
    # Leave drives and dot components to the full path parsers below.
    if ":" not in raw and all(part not in ("", ".", "..") for part in raw.split("/")):
        return raw
    path = PurePosixPath(raw)
    # Check the final spelling. Removing a leading "./" can expose a drive.
    normalized = "/".join(path.parts)
    if path.is_absolute() or PureWindowsPath(normalized).drive:
        raise ValueError(f"input path must be relative to workspace: {raw}")
    if ".." in path.parts:
        raise ValueError(f"input path must not contain '..': {raw}")
    return normalized


# Cache only the exact lexical input. Path objects can compare equal despite
# different spellings, and allow_root remains a per-call constraint.
_cached_spelling = lru_cache(maxsize=4096)(_normalize_spelling)


def _normalized_relative(value: str | Path) -> str:
    raw = _raw_path(value)
    if type(raw) is str and len(raw) <= 1024:
        return _cached_spelling(raw)
    return _normalize_spelling(raw)


def normalize_relative_path(value: str | Path, *, allow_root: bool = True) -> str:
    """Normalize a non-glob workspace-relative path without following symlinks."""
    normalized = _normalized_relative(value)
    if not normalized and not allow_root:
        raise ValueError("input path must not be empty")
    return normalized


def member_lookup_path(path: str) -> str | None:
    """Return a repository lookup key when an observed name can be represented."""
    try:
        return normalize_relative_path(path, allow_root=False)
    except ValueError:
        return None


def is_canonical_member_path(path: str) -> bool:
    """An indexed member must survive source lookup without changing identity."""
    return member_lookup_path(path) == path


def normalize_relative_pattern(value: str | Path) -> str:
    """Validate and normalize a workspace-relative literal/glob pattern."""
    normalized = _normalized_relative(value)
    if not normalized:
        raise ValueError("input pattern must not be empty")
    return normalized


def has_glob(pattern: str) -> bool:
    return any(ch in pattern for ch in _GLOB_CHARS)
