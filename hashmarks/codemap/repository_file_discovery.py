from __future__ import annotations

import json
import os
import stat
from collections import deque
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path, PurePath
from typing import TypeVar

from hashmarks.paths import (
    canonical_host_path,
    is_canonical_member_path,
    member_lookup_path,
    normalize_relative_path,
)
from hashmarks.records import EvidenceVisibility

from .policy import ContextPolicy, PolicyDecision

_PRUNE_DIRS = {
    ".git",
    ".hashmarks",
    ".venv",
    "venv",
    "node_modules",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    "dist",
    "build",
    ".next",
    "target",
    ".tox",
    ".nox",
    "coverage",
    ".coverage",
}

_VENV_CONFIG = "pyvenv.cfg"
_VENV_SCRIPT_DIRS = ("bin", "Scripts")
_MAX_NESTED_CHECKOUTS = 4096

# Directory metadata only nominates where to look for additions. It cannot
# establish membership, byte freshness or the absence of an unseen file.
DirectoryStamps = dict[str, list[int]]


@dataclass(slots=True)
class DiscoveryCounts:
    """Aggregate only the visible boundaries encountered by a full discovery."""

    nested: int = 0

    def coverage(self) -> dict[str, object]:
        return {
            "nested_checkout_count": min(self.nested, _MAX_NESTED_CHECKOUTS),
            "nested_checkout_bound_hit": self.nested > _MAX_NESTED_CHECKOUTS,
        }


def _directory_stamp(path: Path) -> list[int] | None:
    try:
        info = path.lstat()
    except (FileNotFoundError, NotADirectoryError):
        return None
    if not stat.S_ISDIR(info.st_mode):
        return None
    return [info.st_dev, info.st_ino, info.st_mtime_ns, info.st_ctime_ns]


def _regular_file_size(path: Path) -> int | None:
    """Observe type and size together without following a leaf symlink."""
    try:
        info = path.lstat()
    except (FileNotFoundError, NotADirectoryError):
        return None
    except OSError:
        # Keep the host's unavailable-path behavior. A following probe
        # alone cannot qualify a file when the link check failed.
        if path.is_symlink() or not path.is_file():
            return None
        raise
    if not stat.S_ISREG(info.st_mode):
        return None
    return info.st_size


@dataclass(frozen=True, slots=True)
class _DirectoryPaths:
    """Only spellings. Admission and filesystem status are never shared."""

    directory: str
    checkout: str
    environment: str


def _marker_paths(path: str) -> _DirectoryPaths:
    return _DirectoryPaths(
        path, os.path.join(path, ".git"), os.path.join(path, _VENV_CONFIG)
    )


_cached_marker_paths = lru_cache(maxsize=256)(_marker_paths)


def _directory_paths(directory: Path) -> _DirectoryPaths:
    path = str(directory)
    if len(path) + len(_VENV_CONFIG) > 1024:
        return _marker_paths(path)
    return _cached_marker_paths(path)


def _marker_exists(path: str) -> bool:
    """Always probe the current marker, even between siblings."""
    try:
        os.stat(path)
    except (FileNotFoundError, NotADirectoryError):
        return False
    except OSError:
        # Preserve the host's Path.exists behaviour for other filesystem errors.
        return Path(path).exists()
    return True


def _separate_tree(paths: _DirectoryPaths) -> bool:
    """Stop before entering a nested checkout or a Python environment."""
    return _marker_exists(paths.checkout) or _python_environment(paths)


def _python_environment(paths: _DirectoryPaths) -> bool:
    if not _marker_exists(paths.environment):
        return False
    config = Path(paths.environment)
    # A config template alone does not establish an environment layout.
    return (
        config.is_file()
        and not config.is_symlink()
        and any(
            entry.is_dir() and not entry.is_symlink()
            for entry in (config.parent / name for name in _VENV_SCRIPT_DIRS)
        )
    )


def _tree_exclusion(path: Path | _DirectoryPaths) -> str | None:
    """Reject links before testing directory markers through this component."""
    try:
        mode = (
            os.lstat(path.directory)
            if isinstance(path, _DirectoryPaths)
            else path.lstat()
        ).st_mode
    except (FileNotFoundError, NotADirectoryError):
        return None
    if stat.S_ISLNK(mode):
        return "symlink-evidence-not-observed"
    if stat.S_ISDIR(mode):
        paths = path if isinstance(path, _DirectoryPaths) else _directory_paths(path)
        if _separate_tree(paths):
            return "repository-evidence-not-admitted"
    return None


_PathType = TypeVar("_PathType", bound=PurePath)


def _directory_chain(workspace: _PathType, parent: str) -> Iterator[_PathType]:
    """Yield each component of a slash-delimited directory below the workspace."""
    # Join whole prefixes like the final member. A later component such as
    # "d:src" joined on its own would reset the drive on Windows.
    end = parent.find("/")
    while end != -1:
        yield workspace / parent[:end]
        end = parent.find("/", end + 1)
    yield workspace / parent


@lru_cache(maxsize=256)
def _cached_ancestors(workspace: str, parent: str) -> tuple[_DirectoryPaths, ...]:
    """Key lexical paths by exact spelling, including case on Windows."""
    return tuple(map(_directory_paths, _directory_chain(Path(workspace), parent)))


@lru_cache(maxsize=4096)
def _cached_member_path(workspace: str, rel: str) -> Path:
    """Share only the lexical leaf. Its filesystem status needs a fresh probe."""
    return Path(workspace) / rel


@dataclass(frozen=True)
class _AdmittedRepositoryFile:
    rel: str
    path: Path
    visibility: EvidenceVisibility
    # One discovery observation. Digest and source readers recheck the file.
    size: int


@dataclass(frozen=True, slots=True)
class _RegularMember:
    """One reconciliation visit, bound to the policy that admitted it."""

    path: Path
    visibility: EvidenceVisibility
    policy: ContextPolicy = field(repr=False)


class RepositoryFiles:
    """Own repository admission, visible traversal and the loaded context policy.

    Dependencies are canonical workspace/control paths, never a CodeMap facade,
    index, database, parser or consumer. This component owns its policy state;
    callers reconcile their derived evidence when refresh_policy reports change.
    """

    def __init__(
        self,
        workspace: str | Path,
        *,
        internal_state_path: str | None = None,
        policy_path: Path | None = None,
    ) -> None:
        self._workspace = canonical_host_path(workspace)
        self._internal_state_path = internal_state_path
        self._policy_path = None
        if policy_path is not None:
            # Bind the parent once while observing the configured policy entry
            # itself on each refresh, including replacement of a live link.
            entry = self._workspace / policy_path
            self._policy_path = canonical_host_path(entry.parent) / entry.name
        self._policy = ContextPolicy.load(self._workspace, self._policy_path)

    @property
    def workspace(self) -> Path:
        return self._workspace

    @property
    def internal_state_path(self) -> str | None:
        return self._internal_state_path

    def decide(self, path: str) -> PolicyDecision:
        return self._policy.decide(path)

    def policy_fingerprint(self) -> str:
        return self._policy.fingerprint()

    def refresh_policy(self) -> bool:
        """Observe the configured policy; report semantic change without indexing."""
        current = ContextPolicy.load(self._workspace, self._policy_path)
        if current.fingerprint() == self._policy.fingerprint():
            return False
        self._policy = current
        return True

    def is_internal(self, rel: str) -> bool:
        return self._is_internal(normalize_relative_path(rel))

    def _is_internal(self, clean: str) -> bool:
        state = self._internal_state_path
        return bool(state and (clean == state or clean.startswith(state + "/")))

    @staticmethod
    def discovery_coverage(
        admitted_count: int, counts: DiscoveryCounts | None = None
    ) -> dict[str, object]:
        """Only full walks can report observed checkout boundaries."""
        return {
            "scope": "discovered-policy-admitted-indexable-members",
            "admitted_member_count": admitted_count,
            **(counts.coverage() if counts is not None else {}),
            "known_pruned_directory_classes": sorted(_PRUNE_DIRS),
            "pruned_member_count": None,
            "unreadable_member_count": None,
            "repository_wide_completeness": "not-claimed",
            "absence_outside_admitted_scope": "not-admissible",
            "basis": "canonical-repository-file-discovery",
        }

    def discovery_prefix(self, path: str | Path) -> str:
        """A changed environment marker can admit or exclude its entire parent."""
        rel = normalize_relative_path(path, allow_root=False)
        parent, _, name = rel.rpartition("/")
        if parent and (
            name == _VENV_CONFIG
            or (
                name in _VENV_SCRIPT_DIRS
                and (self._workspace / parent / _VENV_CONFIG).is_file()
            )
        ):
            return parent
        return rel

    def _directory_ancestors(self, parent: str) -> Iterable[_DirectoryPaths]:
        """Share exact parent spellings across siblings, never their stat results."""
        if not parent:
            return ()
        # Avoid retaining all prefixes of arbitrarily long or deep paths.
        root = str(self._workspace)
        if len(root) + len(parent) > 1024 or parent.count("/") >= 16:
            return map(_directory_paths, _directory_chain(self._workspace, parent))
        return _cached_ancestors(root, parent)

    def _member_path(self, rel: str) -> Path:
        """Use the same workspace spelling for admission and source reads."""
        return self._spelled_path(normalize_relative_path(rel, allow_root=False))

    def _spelled_path(self, member: str) -> Path:
        """Join a checked lookup key or an exact name from the directory walk."""
        root = str(self._workspace)
        if len(root) + len(member) > 1024:
            return self._workspace / member
        return _cached_member_path(root, member)

    def is_admitted(self, rel: str) -> bool:
        return self._admitted_decision(normalize_relative_path(rel)) is not None

    def _path_exclusion(self, rel: str) -> str | None:
        return self._key_exclusion(normalize_relative_path(rel), check_leaf=True)

    def _key_exclusion(
        self,
        key: str,
        *,
        check_leaf: bool,
        parents: Iterable[_DirectoryPaths] | None = None,
    ) -> str | None:
        """Probe a normalized lookup key in order, even when file bytes still match."""
        if self._is_internal(key):
            return "repository-evidence-not-admitted"
        if parents is None:
            if not _PRUNE_DIRS.isdisjoint(key.split("/")):
                return "repository-evidence-not-admitted"
            parents = self._directory_ancestors(key.rpartition("/")[0])
        for parent in parents:
            if reason := _tree_exclusion(parent):
                return reason
        if check_leaf and key:
            return _tree_exclusion(self._spelled_path(key))
        return None

    def _admitted_decision(
        self,
        key: str,
        *,
        check_leaf: bool = True,
        walked_parents: tuple[_DirectoryPaths, ...] | None = None,
    ) -> PolicyDecision | None:
        decision = self.decide(key)
        if not decision.index or self._key_exclusion(
            key, check_leaf=check_leaf, parents=walked_parents
        ):
            return None
        return decision

    def _regular_member(self, key: str, *, max_bytes: int) -> _RegularMember | None:
        """Recheck parents, regular-file size and visibility for one index visit."""
        policy = self._policy
        decision = self._admitted_decision(key, check_leaf=False)
        if decision is None:
            return None
        path = self._spelled_path(key)
        if path.is_symlink() or not path.is_file():
            return None
        # is_file follows links. Confirm the leaf itself is still regular
        # and within budget after that probe, even for an identical target.
        size = _regular_file_size(path)
        if size is None or size > max_bytes:
            return None
        if self._policy is not policy:
            policy = self._policy
            decision = self.decide(key)
            if not decision.index:
                return None
        return _RegularMember(path, decision.evidence_visibility, policy)

    def _policy_changed(self, member: _RegularMember) -> bool:
        """A reloaded policy invalidates any in-flight use of the old decision."""
        return member.policy is not self._policy

    def _require_current_policy(self, member: _RegularMember) -> None:
        if self._policy_changed(member):
            raise RuntimeError("context policy changed during member reconciliation")

    def relative_path(self, path: Path) -> str | None:
        # Walked directories normally have exactly the workspace's component
        # spelling. Avoid building intermediate parents to find that prefix.
        root = self._workspace.parts
        parts = path.parts
        if parts[: len(root)] == root:
            return "/".join(parts[len(root) :])
        # Keep pathlib's host-specific handling of different spellings.
        try:
            value = path.relative_to(self._workspace).as_posix()
        except ValueError:
            return None
        return "" if value == "." else value

    def _walkable_child(
        self, child: Path, key: str, counts: DiscoveryCounts | None
    ) -> bool:
        if child.is_symlink():
            return False
        paths = _directory_paths(child)
        if not _marker_exists(paths.checkout):
            return not _python_environment(paths)
        if counts is not None and all(
            self.decide(path).evidence_visibility is EvidenceVisibility.SOURCE
            for path in (key, key + "/.git")
        ):
            counts.nested += 1
        return False

    def _prune_discovery_dirs(
        self,
        root_path: Path,
        prefix: str,
        dirs: list[str],
        directories: DirectoryStamps | None = None,
        counts: DiscoveryCounts | None = None,
    ) -> None:
        kept: dict[str, Path] = {}
        for name in dirs:
            if name in _PRUNE_DIRS:
                continue
            key = member_lookup_path(prefix + name)
            if key is None or self._is_internal(key):
                continue
            # Use the actual directory spelling, even if the lookup key
            # normalized a literal backslash on a POSIX host.
            child = root_path / name
            if self._walkable_child(child, key, counts):
                kept[name] = child
        dirs[:] = sorted(kept)
        if directories is not None:
            # Sample before os.walk lists this child. A concurrent addition
            # after enumeration must remain visible on the next check.
            directories.update(
                (prefix + name, stamp)
                for name in dirs
                if (stamp := _directory_stamp(kept[name]))
            )

    def _admitted_repository_file(
        self,
        key: str,
        *,
        spelling: str | None = None,
        walked_parents: tuple[_DirectoryPaths, ...] | None = None,
    ) -> _AdmittedRepositoryFile | None:
        # Walked names may differ from the validated lookup key on POSIX.
        rel = key if spelling is None else spelling
        decision = self._admitted_decision(
            key, check_leaf=key != rel, walked_parents=walked_parents
        )
        if decision is None:
            return None
        if key != rel:
            decision = self.decide(rel)
            # A POSIX directory can contain a literal backslash. Its lookup
            # spelling checked a different chain, so recheck the walked parents
            # too, after policy evaluation and before inspecting the leaf.
            parent = rel.rpartition("/")[0]
            if "\\" in parent and any(
                _tree_exclusion(item) for item in self._directory_ancestors(parent)
            ):
                return None
        path = self._spelled_path(rel)
        size = _regular_file_size(path)
        if size is None:
            return None
        return _AdmittedRepositoryFile(
            rel=rel,
            path=path,
            visibility=decision.evidence_visibility,
            size=size,
        )

    def _walked_files(
        self, directory: str, prefix: str, files: list[str]
    ) -> Iterator[_AdmittedRepositoryFile]:
        # Deep and long paths use single-pass iterators. Only bounded tuples
        # can be replayed for every sibling's live component checks.
        shared = None
        if "\\" not in directory and _PRUNE_DIRS.isdisjoint(directory.split("/")):
            parents = self._directory_ancestors(directory)
            if isinstance(parents, tuple):
                shared = parents
        for name in sorted(files):
            rel = prefix + name
            key = member_lookup_path(rel)
            if key is None:
                continue
            # A normalized backslash can introduce extra parents. Route those
            # names and pruned leaves through the full lookup-key check.
            reuse = key == rel and name not in _PRUNE_DIRS
            item = self._admitted_repository_file(
                key, spelling=rel, walked_parents=shared if reuse else None
            )
            if item is not None:
                yield item

    def _iter_admitted_directory_files(
        self,
        root: Path,
        directories: DirectoryStamps | None,
        counts: DiscoveryCounts | None,
    ) -> Iterator[_AdmittedRepositoryFile]:
        if directories is not None:
            directories[""] = _directory_stamp(root) or []
        for current_root, dirs, files in os.walk(
            root,
            topdown=True,
            followlinks=False,
        ):
            root_path = Path(current_root)
            root_rel = self.relative_path(root_path)
            if root_rel is None:
                dirs.clear()
                continue
            prefix = root_rel + "/" if root_rel else ""
            self._prune_discovery_dirs(root_path, prefix, dirs, directories, counts)
            if files:
                yield from self._walked_files(root_rel, prefix, files)

    def iter_files(
        self,
        prefix: str = "",
        *,
        directories: DirectoryStamps | None = None,
        counts: DiscoveryCounts | None = None,
    ) -> Iterator[_AdmittedRepositoryFile]:
        yield from self._iter_files_for_key(
            normalize_relative_path(prefix), directories, counts
        )

    def _iter_files_for_key(
        self,
        key: str,
        directories: DirectoryStamps | None,
        counts: DiscoveryCounts | None = None,
    ) -> Iterator[_AdmittedRepositoryFile]:
        root = self._spelled_path(key) if key else self._workspace
        if key and self._admitted_decision(key) is None:
            return
        if root.is_symlink():
            return
        if root.is_file():
            item = self._admitted_repository_file(key) if key else None
            if item is not None:
                yield item
            return
        if root.is_dir():
            yield from self._iter_admitted_directory_files(root, directories, counts)

    def directory_stamps(self, raw: str | None) -> DirectoryStamps | None:
        """Treat obsolete or malformed hints as requiring canonical discovery."""
        try:
            rows = json.loads(raw or "{}")
        except (ValueError, RecursionError):
            return None
        if not isinstance(rows, dict) or "" not in rows:
            return None
        for rel, stamp in rows.items():
            if rel and (
                not is_canonical_member_path(rel)
                or self._is_internal(rel)
                or rel.rpartition("/")[0] not in rows
                or any(part in _PRUNE_DIRS for part in rel.split("/"))
            ):
                return None
            if (
                not isinstance(stamp, list)
                or len(stamp) != 4
                or any(type(v) is not int for v in stamp)
            ):
                return None
        return rows

    def _directory_entries(self, rel: str) -> tuple[list[str], list[str]]:
        """List one changed directory, without entering its existing children."""
        folders: list[str] = []
        leaves: list[str] = []
        prefix = rel + "/" if rel else ""
        root = self._workspace / rel
        with os.scandir(root) as entries:
            for entry in entries:
                path = prefix + entry.name
                if entry.is_dir(follow_symlinks=False):
                    folders.append(entry.name)
                elif entry.is_file(follow_symlinks=False):
                    leaves.append(path)
        self._prune_discovery_dirs(root, prefix, folders)
        return [prefix + name for name in folders], leaves

    def changed_directory_members(
        self, previous: DirectoryStamps
    ) -> tuple[DirectoryStamps, list[str]]:
        """Probe known directories parent first and descend into new trees."""
        current: DirectoryStamps = {}
        candidates: list[str] = []
        pending = deque(sorted(previous))
        while pending:
            rel = pending.popleft()
            if rel and rel.rpartition("/")[0] not in current:
                continue
            directory = self._workspace / rel
            stamp = _directory_stamp(directory)
            if stamp is None:
                continue
            if previous.get(rel) == stamp:
                current[rel] = stamp
                continue
            if rel and _separate_tree(_directory_paths(directory)):
                continue
            children, leaves = self._directory_entries(rel)
            pending.extend(child for child in children if child not in previous)
            candidates.extend(leaves)
            current[rel] = stamp
        return current, candidates

    def visible_file(
        self,
        relpath: str,
    ) -> _AdmittedRepositoryFile | None:
        rel = member_lookup_path(relpath)
        if rel is None:
            return None
        item = self._admitted_repository_file(rel)
        if item is None or item.visibility is EvidenceVisibility.DENY:
            return None
        return item

    def visible_root_names(self) -> Iterator[str]:
        """Yield direct source-visible file names without descending into subtrees."""
        with os.scandir(self._workspace) as entries:
            for entry in entries:
                if not entry.is_file(
                    follow_symlinks=False
                ) or not is_canonical_member_path(entry.name):
                    continue
                member = self.visible_file(entry.name)
                if (
                    member is not None
                    and member.visibility is EvidenceVisibility.SOURCE
                ):
                    yield member.rel

    def visible_manifests(
        self,
        filename: str,
    ) -> tuple[Path, ...]:
        name = filename.strip()
        if not name or "/" in name or "\\" in name:
            raise ValueError("manifest filename must be a basename")
        return tuple(
            item.path
            for item in self.iter_files()
            if item.path.name == name and item.visibility is not EvidenceVisibility.DENY
        )

    def has_visible_file(self, prefix: str) -> bool:
        try:
            rel = normalize_relative_path(prefix, allow_root=True)
        except ValueError:
            return False
        for item in self._iter_files_for_key(rel, None):
            if item.visibility is not EvidenceVisibility.DENY:
                return True
        return False
