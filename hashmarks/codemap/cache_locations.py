"""Cache-location selection for CodeMap artifacts and base snapshots.

Only a proven Git common directory gives worktrees a shared cache.
Unanchored workspaces keep artifacts with their bound CodeMap state.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import stat
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from hashmarks.cache_retention import (
    CHECK_INTERVAL,
    DEFAULT_AGE_DAYS,
    automatic,
    cache_directory_lock,
    cleanup_entry,
    cutoff_time,
    real_directory,
    remove_if_stale,
    safe_database,
)
from hashmarks.client import default_state_dir
from hashmarks.paths import canonical_host_path

from .git_observation import git_common_dir


def _shared_root() -> Path:
    if os.name == "posix":
        base = os.environ.get("XDG_CACHE_HOME")
        if base:
            return canonical_host_path(base) / "hashmarks" / "codemap"
        return canonical_host_path(Path.home() / ".cache") / "hashmarks" / "codemap"
    local = os.environ.get("LOCALAPPDATA")
    if local:
        return canonical_host_path(local) / "Hashmarks" / "codemap"
    return canonical_host_path(Path.home() / ".cache") / "hashmarks" / "codemap"


def _anchor_key(anchor: Path) -> str:
    return hashlib.sha256(os.fsencode(str(anchor))).hexdigest()[:24]


def repository_cache_key(workspace: Path) -> str:
    """Keep the original address rule, including for legacy workspace keys."""
    return _anchor_key(git_common_dir(workspace) or workspace)


LOCAL_ARTIFACT_DB = "codemap-artifacts.sqlite3"


def default_artifact_db(workspace: Path, *, state_dir: Path | None = None) -> Path:
    common = git_common_dir(workspace)
    if common is None:
        db = (state_dir or default_state_dir(workspace)) / LOCAL_ARTIFACT_DB
    else:
        db = _shared_root() / _anchor_key(common) / _ARTIFACT_DB
    if not safe_database(db):
        raise ValueError("unsafe artifact store path")
    return db


def default_base_snapshot(workspace: Path, base_identity: str) -> Path:
    return (
        _shared_root()
        / repository_cache_key(workspace)
        / "bases"
        / f"{base_identity}.json"
    )


def write_base_snapshot(path: Path, payload: dict[str, object]) -> None:
    data = json.dumps(payload, sort_keys=True, separators=(",", ":")) + "\n"
    with cache_directory_lock(path.parent.parent, exclusive=False, create=True):
        path.parent.mkdir(exist_ok=True)
        temp = path.with_suffix(".json.tmp")
        temp.write_text(data, encoding="utf-8")
        os.replace(temp, path)


@dataclass(frozen=True)
class SharedCachePruneReport:
    shared_root: Path
    removed: tuple[Path, ...] = ()
    reclaimed_bytes: int = 0
    artifact_rows: int = 0
    artifact_payload_bytes: int = 0
    skipped_databases: tuple[Path, ...] = ()
    keys_scanned: int = 0
    idle_keys: int = 0
    empty_databases: int = 0
    expired_databases: int = 0
    database_disk_bytes: int = 0
    directory_disk_bytes: int = 0
    snapshot_disk_bytes: int = 0
    retained_payload_bytes: int = 0

    @property
    def removable_disk_bytes(self) -> int:
        """Whole-file allocations only. Never count an expired payload twice."""
        return (
            self.database_disk_bytes
            + self.directory_disk_bytes
            + self.snapshot_disk_bytes
        )


@dataclass
class _PruneTotals:
    removed: list[Path] = field(default_factory=list)
    skipped: list[Path] = field(default_factory=list)
    scanned: int = 0
    keys: int = 0
    empty: int = 0
    expired: int = 0
    rows: int = 0
    payload: int = 0
    retained_payload: int = 0
    reclaimed: int = 0
    database_disk: int = 0
    directory_disk: int = 0
    snapshot_disk: int = 0

    def record_idle(
        self,
        folder: Path,
        contents: dict[Path, os.stat_result],
        count: int,
        payload: int,
    ) -> None:
        db = folder / _ARTIFACT_DB
        if db in contents:
            self.empty += int(count == 0)
            self.expired += int(count > 0)
            self.rows += count
            self.payload += payload
            self.database_disk += _allocation(contents[db])
            self.reclaimed += contents[db].st_size
        self.keys += 1
        for path, info in contents.items():
            if stat.S_ISDIR(info.st_mode):
                self.directory_disk += _allocation(info)
            elif path.parent != folder:
                self.removed.append(path)
                self.snapshot_disk += _allocation(info)
                self.reclaimed += info.st_size

    def report(self, root: Path) -> SharedCachePruneReport:
        return SharedCachePruneReport(
            shared_root=root,
            removed=tuple(sorted(self.removed)),
            reclaimed_bytes=self.reclaimed,
            artifact_rows=self.rows,
            artifact_payload_bytes=self.payload,
            skipped_databases=tuple(sorted(self.skipped)),
            keys_scanned=self.scanned,
            idle_keys=self.keys,
            empty_databases=self.empty,
            expired_databases=self.expired,
            database_disk_bytes=self.database_disk,
            directory_disk_bytes=self.directory_disk,
            snapshot_disk_bytes=self.snapshot_disk,
            retained_payload_bytes=self.retained_payload,
        )


SHARED_CACHE_PRUNE_INTERVAL_SECONDS = CHECK_INTERVAL
SHARED_CACHE_MAX_AGE_DAYS = DEFAULT_AGE_DAYS
_SHARED_PRUNE_MARKER = ".prune-last-run"


_SNAPSHOT = re.compile(r"(?:[a-f0-9]{40}|[a-f0-9]{64})\.json(?:\.tmp)?")
_ARTIFACT_DB = "artifacts.sqlite3"


def _allocation(info: os.stat_result) -> int:
    blocks = getattr(info, "st_blocks", None)
    return int(blocks) * 512 if blocks is not None else info.st_size


def _prune_snapshots(
    bases: Path, cutoff: float, totals: _PruneTotals, *, dry_run: bool
) -> None:
    if not real_directory(bases):
        return
    for path in bases.iterdir():
        if not _SNAPSHOT.fullmatch(path.name):
            continue
        try:
            info = path.lstat()
            size = remove_if_stale(path, cutoff, dry_run=dry_run)
        except FileNotFoundError:
            continue
        if size is not None:
            totals.removed.append(path)
            totals.reclaimed += size
            totals.snapshot_disk += _allocation(info)


def _idle_contents(folder: Path, cutoff: float) -> dict[Path, os.stat_result] | None:
    """An opaque cache key can prove inactivity, never that a checkout vanished."""
    directory = folder.lstat()
    if (
        directory.st_mtime > cutoff
        or not stat.S_ISDIR(directory.st_mode)
        or folder.is_mount()
    ):
        return None
    contents = {folder: directory}
    for path in folder.iterdir():
        info = path.lstat()
        if info.st_mtime > cutoff:
            return None
        if path.name == "bases":
            if not _idle_snapshots(path, cutoff, contents):
                return None
        elif not _owned_file(path, info):
            return None
        contents[path] = info
    return contents


def _owned_file(path: Path, info: os.stat_result) -> bool:
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        return False
    return path.name == _ARTIFACT_DB or (
        path.name == _SHARED_PRUNE_MARKER and info.st_size == 0
    )


def _idle_snapshots(
    bases: Path, cutoff: float, contents: dict[Path, os.stat_result]
) -> bool:
    if not real_directory(bases) or bases.is_mount():
        return False
    for path in bases.iterdir():
        if not _SNAPSHOT.fullmatch(path.name):
            return False
        info = path.lstat()
        if (
            not stat.S_ISREG(info.st_mode)
            or info.st_nlink != 1
            or info.st_mtime > cutoff
        ):
            return False
        contents[path] = info
    return True


def _unchanged(
    contents: dict[Path, os.stat_result], current: dict[Path, os.stat_result] | None
) -> bool:
    return (
        current is not None
        and current.keys() == contents.keys()
        and all(
            os.path.samestat(info, current[path])
            and info.st_ctime_ns == current[path].st_ctime_ns
            and info.st_mtime_ns == current[path].st_mtime_ns
            for path, info in contents.items()
        )
    )


def _remove_idle(folder: Path, contents: dict[Path, os.stat_result]) -> None:
    # Never recursively delete a key. New or unrelated children must survive.
    for path, info in contents.items():
        if stat.S_ISDIR(info.st_mode):
            continue
        with cleanup_entry(path) as (name, fd):
            current = os.stat(name, dir_fd=fd, follow_symlinks=False)
            if (
                not os.path.samestat(info, current)
                or current.st_ctime_ns != info.st_ctime_ns
            ):
                raise OSError("cache file changed before removal")
            os.unlink(name, dir_fd=fd)
    for path in (folder / "bases", folder):
        if path in contents:
            with cleanup_entry(path) as (name, fd):
                if not os.path.samestat(
                    contents[path], os.stat(name, dir_fd=fd, follow_symlinks=False)
                ):
                    raise OSError("cache directory changed before removal")
                os.rmdir(name, dir_fd=fd)


def _retire_idle(
    folder: Path, cutoff: float, totals: _PruneTotals, *, dry_run: bool
) -> bool:
    from hashmarks.store import ArtifactStore

    if folder.lstat().st_mtime > cutoff:
        return False
    with cache_directory_lock(folder, exclusive=True) as fd:
        contents = _idle_contents(folder, cutoff) if fd is not None else None
        if contents is None:
            return False
        db = folder / _ARTIFACT_DB
        count = payload = 0
        if db in contents:
            count, payload, total = ArtifactStore.inspect_expiry(db, cutoff)
            if total != count:
                return False
        if not _unchanged(contents, _idle_contents(folder, cutoff)):
            raise OSError("cache activity changed during inspection")
        if not dry_run:
            _remove_idle(folder, contents)
        totals.record_idle(folder, contents, count, payload)
        return True


def prune_shared_cache(
    *,
    max_age_days: float = DEFAULT_AGE_DAYS,
    now: datetime | None = None,
    dry_run: bool = False,
    keys: Iterable[str] | None = None,
) -> SharedCachePruneReport:
    """Prune shared data, or retire only whole caches in an explicit selection."""
    cutoff = cutoff_time(max_age_days, now)
    root = _shared_root()
    if keys is not None:
        return _prune_selected(root, keys, cutoff, dry_run=dry_run)
    if not real_directory(root):
        return SharedCachePruneReport(shared_root=root)
    # Only the explicit --shared command enumerates unrelated repositories.
    with os.scandir(root) as entries:
        return _prune_folders(
            root, (Path(e.path) for e in entries), cutoff, dry_run=dry_run, retire=True
        )


def _prune_selected(
    root: Path, keys: Iterable[str], cutoff: float, *, dry_run: bool
) -> SharedCachePruneReport:
    # Validate the entire selection before touching the first directory. An
    # empty file must never turn a targeted cleanup into a global sweep.
    selected = dict.fromkeys(keys)
    if not selected or any(not re.fullmatch("[a-f0-9]{24}", k) for k in selected):
        raise ValueError("expected one 24-character lowercase hex cache key per line")
    totals = _PruneTotals()
    if not os.path.lexists(root):
        return totals.report(root)
    if not real_directory(root):
        raise ValueError("unsafe shared cache root")
    for key in selected:
        folder = root / key
        try:
            folder.lstat()
        except FileNotFoundError:
            continue
        totals.scanned += 1
        try:
            if real_directory(folder) and _retire_idle(
                folder, cutoff, totals, dry_run=dry_run
            ):
                continue
        except (sqlite3.Error, ValueError, OSError):
            pass
        # A busy or changed selection must never fall back to deleting rows
        # or snapshots from a retained cache, even with a zero-day cutoff.
        totals.skipped.append(folder / _ARTIFACT_DB)
    return totals.report(root)


def _prune_retained(
    folder: Path, cutoff: float, totals: _PruneTotals, *, dry_run: bool, explicit: bool
) -> None:
    from hashmarks.store import ArtifactStore

    _prune_snapshots(folder / "bases", cutoff, totals, dry_run=dry_run)
    db = folder / _ARTIFACT_DB
    if not os.path.lexists(db):
        return
    # Opening an otherwise idle database for writing creates sidecars and
    # refreshes its parent directory even when there is nothing to delete.
    if explicit and not dry_run and not ArtifactStore.inspect_expiry(db, cutoff)[0]:
        return
    count, data_bytes, saved = ArtifactStore.prune_expired(db, cutoff, dry_run=dry_run)
    totals.rows += count
    totals.payload += data_bytes
    totals.retained_payload += data_bytes
    totals.reclaimed += saved


def _prune_folders(
    root: Path,
    folders: Iterable[Path],
    cutoff: float,
    *,
    dry_run: bool,
    retire: bool = False,
) -> SharedCachePruneReport:
    totals = _PruneTotals()
    for folder in folders:
        if not re.fullmatch("[a-f0-9]{24}", folder.name) or not real_directory(folder):
            continue
        totals.scanned += 1
        try:
            if retire and _retire_idle(folder, cutoff, totals, dry_run=dry_run):
                continue
            # A second simultaneous prune must not open SQLite during removal.
            with cache_directory_lock(folder, exclusive=False):
                _prune_retained(
                    folder, cutoff, totals, dry_run=dry_run, explicit=retire
                )
        except (sqlite3.Error, ValueError, OSError):
            totals.skipped.append(folder / _ARTIFACT_DB)
    return totals.report(root)


def maybe_prune_shared_cache(
    artifact_db: Path,
    *,
    now: datetime | None = None,
    interval_seconds: float = CHECK_INTERVAL,
    max_age_days: float = DEFAULT_AGE_DAYS,
) -> SharedCachePruneReport | None:
    """Touch only the repository key already selected by the current CodeMap."""
    if os.environ.get("HASHMARKS_DISABLE_AUTO_PRUNE") == "1":
        return None
    try:
        root = _shared_root()
    except (OSError, ValueError, RuntimeError):
        return None
    folder = artifact_db.parent
    if (
        folder.parent != root
        or artifact_db.name != "artifacts.sqlite3"
        or not re.fullmatch("[a-f0-9]{24}", folder.name)
    ):
        return None
    return automatic(
        folder / _SHARED_PRUNE_MARKER,
        lambda moment: _prune_folders(
            root, (folder,), cutoff_time(max_age_days, moment), dry_run=False
        ),
        now=now,
        interval=interval_seconds,
    )
