"""Native contents identity for one file or directory tree.

A thin convenience over the identity owners: files use ``hash_file`` and
directories use a local ``RepositoryIdentity`` observation in a disposable
state directory. The result reports only the snapshot hash and physical
materialization counts; admission, exclusion policy, cancellation, and
symlink handling belong to the caller.
"""

from __future__ import annotations

import tempfile
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from .digest import hash_file
from .identity import RepositoryIdentity


@dataclass(frozen=True, slots=True)
class TreeIdentity:
    """Snapshot hash and physical materialization counts for one path."""

    sha256: str
    byte_count: int
    entry_count: int


def tree_identity(
    path: str | Path,
    *,
    exclude_paths: Iterable[str | Path] = (),
    verify: bool = False,
) -> TreeIdentity:
    """Observe the canonical contents identity of one file or directory.

    Directory observations are local-only and use a disposable state
    directory, so no persistent index is created. Each requested child
    directory needs its own observation: a directory member revision is a
    different native identity and cannot replace it.
    """
    candidate = Path(path)
    if candidate.is_file():
        digest = hash_file(candidate)
        return TreeIdentity(sha256=digest.hash, byte_count=digest.size, entry_count=1)
    if not candidate.is_dir():
        raise ValueError(
            f"tree identity requires an existing file or directory: {path!r}"
        )
    exclusions = tuple(str(item) for item in exclude_paths)
    with tempfile.TemporaryDirectory(prefix="hashmarks-tree-identity-") as directory:
        with RepositoryIdentity(
            candidate,
            mode="local",
            state_dir=Path(directory),
            local_observer="reconcile",
        ) as identity:
            observation = identity.observe_directory(
                exclude_paths=exclusions, verify=verify
            )
    return TreeIdentity(
        sha256=observation.inputs.snapshot.hash,
        byte_count=observation.materialization_counts.regular_file_bytes,
        entry_count=observation.materialization_counts.entry_count,
    )
