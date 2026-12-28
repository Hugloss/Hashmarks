"""Filesystem admission and age checks shared by derived-cache owners."""

from __future__ import annotations

import errno
import logging
import math
import os
import sqlite3
import stat
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import TYPE_CHECKING, TypeVar

from .paths import absolute_file_path, canonical_host_path

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator
    from pathlib import Path

DEFAULT_AGE_DAYS = 14.0
CHECK_INTERVAL = 24 * 60 * 60
_T = TypeVar("_T")
logger = logging.getLogger(__name__)


def cutoff_time(days: float, now: datetime | None) -> float:
    seconds = days * 86400
    if not math.isfinite(seconds) or seconds < 0:
        raise ValueError("max_age_days must be a finite, non-negative number")
    return (now or datetime.now(timezone.utc)).timestamp() - seconds


def real_directory(path: Path) -> bool:
    """Never canonicalize a linked cleanup target into an admitted directory."""
    try:
        return (
            ".." not in path.parts
            and path.is_dir()
            and canonical_host_path(path) == absolute_file_path(path)[1]
        )
    except (OSError, RuntimeError):
        return False


def regular_file(path: Path) -> os.stat_result | None:
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    if stat.S_ISREG(info.st_mode) and info.st_nlink == 1:
        return info
    return None


def safe_database(path: Path) -> bool:
    """SQLite may access sidecars even when only the database was selected."""
    for suffix in ("", "-shm", "-wal", "-journal"):
        candidate = path.with_name(path.name + suffix)
        if os.path.lexists(candidate) and regular_file(candidate) is None:
            return False
    return True


@contextmanager
def cleanup_entry(path: Path) -> Iterator[tuple[str, int | None]]:
    """Pin the inspected parent across removal where relative handles exist."""
    parent = path.parent
    if not real_directory(parent):
        raise OSError("cache parent is not a real directory")
    if os.open not in os.supports_dir_fd:
        yield str(path), None
        return
    original = parent.lstat()
    fd = os.open(parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        if not os.path.samestat(original, os.fstat(fd)):
            raise OSError("cache parent changed")
        yield path.name, fd
    finally:
        os.close(fd)


def remove_if_stale(path: Path, cutoff: float, *, dry_run: bool) -> int | None:
    info = regular_file(path)
    if info is None or info.st_mtime > cutoff:
        return None
    if not dry_run:
        with cleanup_entry(path) as (name, fd):
            current = os.stat(name, dir_fd=fd, follow_symlinks=False)
            if (
                not os.path.samestat(current, info)
                or current.st_ctime_ns != info.st_ctime_ns
            ):
                return None
            os.unlink(name, dir_fd=fd)
    return info.st_size


def _update_marker(marker: Path, fd: int, timestamp: float) -> None:
    if os.utime in os.supports_fd:
        os.utime(fd, (timestamp, timestamp))
    elif os.path.samestat(marker.lstat(), os.fstat(fd)):
        os.utime(marker, (timestamp, timestamp), follow_symlinks=False)
    else:
        raise OSError("cache marker changed")


def _claim(marker: Path, timestamp: float, interval: float) -> bool:
    """Only update an ordinary, singly linked marker. Never touch its target."""
    flags = os.O_RDWR | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    try:
        fd = os.open(marker, flags | os.O_CREAT | os.O_EXCL, 0o600)
        created = True
    except FileExistsError:
        if regular_file(marker) is None:
            return False
        fd = os.open(marker, flags)
        created = False
    try:
        if os.name == "posix":
            import fcntl

            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        current = os.fstat(fd)
        if not stat.S_ISREG(current.st_mode) or current.st_nlink != 1:
            return False
        if not created and timestamp - current.st_mtime < interval:
            return False
        _update_marker(marker, fd, timestamp)
        return True
    finally:
        os.close(fd)


def automatic(
    marker: Path,
    action: Callable[[datetime], _T],
    *,
    now: datetime | None = None,
    interval: float = CHECK_INTERVAL,
) -> _T | None:
    """Throttle before scanning. A failed maintenance attempt cannot fail a read."""
    if os.environ.get("HASHMARKS_DISABLE_AUTO_PRUNE") == "1":
        return None
    try:
        moment = now or datetime.now(timezone.utc)
        info = regular_file(marker)
        if info and moment.timestamp() - info.st_mtime < interval:
            return None
        if real_directory(marker.parent) and _claim(
            marker, moment.timestamp(), interval
        ):
            return action(moment)
    except (OSError, sqlite3.Error, ValueError, RecursionError, NotImplementedError):
        logger.debug("Skipping automatic cache maintenance", exc_info=True)
    return None


def _lock_cache_directory(fd: int, *, exclusive: bool, wait: bool) -> bool:
    if os.name != "posix":
        return False
    import fcntl

    operation = fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH
    try:
        fcntl.flock(fd, operation if wait else operation | fcntl.LOCK_NB)
    except BlockingIOError:
        if exclusive:
            return False
        raise
    except OSError as exc:
        if exc.errno not in (errno.ENOTSUP, errno.ENOSYS):
            raise
        return False
    return True


@contextmanager
def cache_directory_lock(
    folder: Path, *, exclusive: bool, create: bool = False
) -> Iterator[int | None]:
    """Coordinate store lifetime and explicit retirement without a lock file.

    A new reader may have waited on a directory that was just retired. In
    that case reopen the newly created directory before connecting SQLite.
    Unsupported hosts never get an exclusive removal handle.
    """
    if os.name != "posix":
        if create:
            folder.mkdir(parents=True, exist_ok=True)
        yield None
        return
    for _ in range(2):
        if create:
            folder.mkdir(parents=True, exist_ok=True)
        try:
            fd = os.open(folder, os.O_DIRECTORY | os.O_RDONLY | os.O_NOFOLLOW)
        except FileNotFoundError:
            continue
        try:
            locked = _lock_cache_directory(fd, exclusive=exclusive, wait=create)
            try:
                current = folder.lstat()
            except FileNotFoundError:
                continue
            if os.path.samestat(current, os.fstat(fd)):
                yield fd if locked else None
                return
        finally:
            os.close(fd)
    raise OSError("cache directory changed while acquiring its lock")
