"""Retention of disposable Hashmarks scratch, separate from persistent stores."""

from __future__ import annotations

import logging
import os
import shutil
import stat
import threading
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING

from .cache_retention import (
    CHECK_INTERVAL,
    DEFAULT_AGE_DAYS,
    automatic,
    cleanup_entry,
    cutoff_time,
    real_directory,
    remove_if_stale,
)
from .paths import absolute_file_path

if TYPE_CHECKING:
    from collections.abc import Iterator

logger = logging.getLogger(__name__)
AUTOMATIC_PRUNE_INTERVAL_SECONDS = CHECK_INTERVAL
AUTOMATIC_MAX_AGE_DAYS = DEFAULT_AGE_DAYS

# The state directory can also contain user files, SQLite journals and runtime
# sockets. Only known scratch producers give us a reason to delete anything.
_RUN_DIRECTORIES = frozenset(
    {"backend-e2e", "benchmarks", "repository-evaluation", "metrics"}
)


@dataclass(frozen=True)
class StatePruneReport:
    state_dir: Path
    removed: tuple[Path, ...] = ()
    reclaimed_bytes: int = 0
    dry_run: bool = False
    context_blobs: int = 0
    context_bytes: int = 0


def _stale_tree_size(root: Path, cutoff: float) -> int | None:
    """A recent, unreadable, linked or independently owned member vetoes removal."""
    info = root.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_mtime > cutoff or root.is_mount():
        return None
    size = 0
    pending = [root]
    while pending:
        directory = pending.pop()
        with os.scandir(directory) as children:
            for child in children:
                meta = child.stat(follow_symlinks=False)
                if child.name in {".git", ".hashmarks"} or meta.st_mtime > cutoff:
                    return None
                if stat.S_ISDIR(meta.st_mode):
                    if meta.st_dev != info.st_dev or os.path.ismount(child.path):
                        return None
                    pending.append(Path(child.path))
                elif stat.S_ISREG(meta.st_mode) and meta.st_nlink == 1:
                    size += meta.st_size
                else:
                    return None
    return size


def _remove_tree(entry: Path, cutoff: float, *, dry_run: bool) -> int | None:
    if not real_directory(entry):
        return None
    original = entry.lstat()
    size = _stale_tree_size(entry, cutoff)
    if size is None or dry_run:
        return size
    # In-place writes below a run do not update the run directory's mtime.
    if not real_directory(entry) or _stale_tree_size(entry, cutoff) != size:
        return None
    with cleanup_entry(entry) as (name, fd):
        current = os.stat(name, dir_fd=fd, follow_symlinks=False)
        if (
            not os.path.samestat(original, current)
            or current.st_ctime_ns != original.st_ctime_ns
        ):
            return None
        shutil.rmtree(name, dir_fd=fd)
    return size


def _run_candidates(entry: Path, cutoff: float) -> Iterator[Path]:
    if not real_directory(entry) or entry.is_mount():
        return
    if (entry / ".git").exists() or (entry / ".hashmarks").exists():
        return
    if _stale_tree_size(entry, cutoff) is not None:
        yield entry
        return
    # A new run must not pin all its older siblings indefinitely.
    for run in sorted(entry.iterdir()):
        if run.name.startswith("."):
            continue
        if run.is_dir() or (entry.name == "metrics" and run.match("baseline-*.json")):
            yield run


def _scratch_candidates(root: Path, cutoff: float) -> Iterator[Path]:
    if (root / ".git").exists():
        return
    for entry in sorted(root.iterdir()):
        if entry.name in _RUN_DIRECTORIES:
            yield from _run_candidates(entry, cutoff)
        elif entry.name == "scratch" and entry.is_dir():
            yield entry
        elif entry.match("vitest-vite-*.mjs") and entry.is_file():
            yield entry


def _prune_scratch(state: Path, cutoff: float, *, dry_run: bool) -> StatePruneReport:
    removed = []
    size = 0
    for entry in _scratch_candidates(state, cutoff):
        try:
            if entry.is_dir():
                amount = _remove_tree(entry, cutoff, dry_run=dry_run)
            else:
                amount = remove_if_stale(entry, cutoff, dry_run=dry_run)
        except FileNotFoundError:
            continue
        if amount is not None:
            removed.append(entry)
            size += amount
    return StatePruneReport(state, tuple(removed), size, dry_run)


def prune_state_dir(
    state_dir: Path,
    *,
    max_age_days: float = DEFAULT_AGE_DAYS,
    dry_run: bool = False,
    now: datetime | None = None,
) -> StatePruneReport:
    """Prune owned scratch and context payloads without creating a cache."""
    from .codemap.context_cache import prune_context_cache

    cutoff = cutoff_time(max_age_days, now)
    if not real_directory(state_dir):
        raise ValueError(f"state directory is not a real directory: {state_dir}")
    scratch = (
        _prune_scratch(state_dir, cutoff, dry_run=dry_run)
        if state_dir.name == ".hashmarks"
        else StatePruneReport(state_dir, dry_run=dry_run)
    )
    count, size = prune_context_cache(state_dir, cutoff, dry_run=dry_run)
    return StatePruneReport(
        state_dir, scratch.removed, scratch.reclaimed_bytes + size, dry_run, count, size
    )


def maybe_prune_state_dir(
    state_dir: Path,
    *,
    now: datetime | None = None,
    interval_seconds: float = CHECK_INTERVAL,
    max_age_days: float = DEFAULT_AGE_DAYS,
) -> StatePruneReport | None:
    if state_dir.name != ".hashmarks":
        return None
    return automatic(
        state_dir / ".prune-last-run",
        lambda moment: _prune_scratch(
            state_dir, cutoff_time(max_age_days, moment), dry_run=False
        ),
        now=now,
        interval=interval_seconds,
    )


def find_state_dirs(roots: list[Path], *, max_depth: int = 3) -> tuple[Path, ...]:
    """Collect distinct state roots without following links or entering caches."""
    found: set[Path] = set()
    for root in roots:
        if not real_directory(root):
            continue
        stack = [(absolute_file_path(root)[1], 0)]
        while stack:
            current, depth = stack.pop()
            if current.name == ".hashmarks":
                found.add(current)
            elif depth < max_depth:
                stack.extend(
                    (child, depth + 1)
                    for child in current.iterdir()
                    if child.name != ".git" and real_directory(child)
                )
    return tuple(sorted(found))


def maintain_caches(
    state_dir: Path, *, artifact_db: Path | None = None, include_context: bool = True
) -> None:
    """General scratch cleanup is limited to the reserved repository state root."""
    if os.environ.get("HASHMARKS_DISABLE_AUTO_PRUNE") == "1":
        return
    from .codemap.cache_locations import LOCAL_ARTIFACT_DB, maybe_prune_shared_cache
    from .codemap.context_cache import maybe_prune_context_cache

    report = maybe_prune_state_dir(state_dir)
    if report and report.reclaimed_bytes:
        logger.info("Pruned %d scratch bytes", report.reclaimed_bytes)
    if include_context:
        maybe_prune_context_cache(state_dir)
    if artifact_db is None:
        return
    if artifact_db == state_dir / LOCAL_ARTIFACT_DB:
        from .store import ArtifactStore

        if artifact_db.is_file():
            automatic(
                state_dir / ".artifact-prune-last-run",
                lambda moment: ArtifactStore.prune_expired(
                    artifact_db, cutoff_time(DEFAULT_AGE_DAYS, moment), dry_run=False
                ),
            )
    else:
        shared = maybe_prune_shared_cache(artifact_db)
        if shared and shared.reclaimed_bytes:
            logger.info("Pruned %d shared cache bytes", shared.reclaimed_bytes)


def start_automatic_prune_thread(
    state_dir: Path,
    *,
    artifact_db: Path | None = None,
    check_interval_seconds: float = 3600.0,
    stop_event: threading.Event | None = None,
) -> threading.Thread:
    """Refresh all retention windows while a service remains open."""
    stop = stop_event or threading.Event()

    def loop() -> None:
        while not stop.wait(check_interval_seconds):
            maintain_caches(state_dir, artifact_db=artifact_db)

    thread = threading.Thread(
        target=loop, name="hashmarks-automatic-prune", daemon=True
    )
    thread.start()
    return thread


@contextmanager
def automatic_pruning(
    state_dir: Path, *, artifact_db: Path | None = None
) -> Iterator[None]:
    """Own maintenance lifetime independently of the server's open stores."""
    stop = threading.Event()
    thread = None
    if os.environ.get("HASHMARKS_DISABLE_AUTO_PRUNE") != "1":
        try:
            thread = start_automatic_prune_thread(
                state_dir, artifact_db=artifact_db, stop_event=stop
            )
        except RuntimeError:
            logger.debug("Could not start cache maintenance", exc_info=True)
    try:
        yield
    finally:
        stop.set()
        if thread is not None:
            thread.join(timeout=1)
