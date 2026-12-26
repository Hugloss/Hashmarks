"""Compact local contents observations backed by RepositoryIdentity."""

from __future__ import annotations

import tempfile
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from .identity import RepositoryIdentity
from .paths import is_canonical_member_path
from .snapshot import InputCounts
from .specs import File


@dataclass(frozen=True, slots=True)
class TreeIdentity:
    """Native digest, hashed membership counts and separate physical counts."""

    kind: Literal["file", "directory"]
    sha256: str
    counts: InputCounts
    materialization_counts: InputCounts
    excluded_paths: tuple[str, ...]
    freshness: str

    @property
    def byte_count(self) -> int:
        """Physical regular-file bytes, including walk-ignored descendants."""
        return self.materialization_counts.regular_file_bytes

    @property
    def entry_count(self) -> int:
        """Physical entries, including walk-ignored descendants."""
        return self.materialization_counts.entry_count


def _exclusions(paths: Iterable[str | Path]) -> tuple[str | Path, ...]:
    if isinstance(paths, (str, bytes, Path)):
        raise ValueError("exclude_paths must be a collection of paths")
    selected = tuple(paths)
    if not all(isinstance(item, (str, Path)) for item in selected):
        raise ValueError("exclusions must be strings or paths")
    return selected


def tree_identity(
    path: str | Path,
    *,
    exclude_paths: Iterable[str | Path] = (),
    verify: bool = False,
) -> TreeIdentity:
    """Observe one regular file revision or directory contents snapshot.

    File names follow the native explicit File input rules. Directory exclusions
    are literal paths relative to the selected root. The root cannot be a
    symlink. Directory members retain native symlink and walk-ignore semantics.
    """
    candidate = Path(path)
    exclusions = _exclusions(exclude_paths)
    if candidate.is_symlink():
        raise ValueError("tree identity requires a non-symlink root")
    single = candidate.is_file()
    if single:
        if exclusions or not is_canonical_member_path(candidate.name):
            raise ValueError("a single file requires an exact name and no exclusions")
    elif not candidate.is_dir():
        raise ValueError("tree identity requires an existing file or directory")

    with tempfile.TemporaryDirectory(prefix="hashmarks-tree-identity-") as directory:
        with RepositoryIdentity(
            candidate.parent if single else candidate,
            mode="local",
            state_dir=Path(directory),
        ) as identity:
            if single:
                inputs = identity.observe_inputs(
                    File(candidate.name), verify=verify, max_members=1
                )
                (member,) = inputs.members
                if member.kind != "file" or member.path != candidate.name:
                    raise ValueError("tree identity requires the selected regular file")
                return TreeIdentity(
                    "file",
                    member.revision,
                    inputs.counts,
                    inputs.counts,
                    inputs.excluded_paths,
                    inputs.freshness,
                )
            observation = identity.observe_directory(
                exclude_paths=exclusions, verify=verify
            )
    inputs = observation.inputs
    return TreeIdentity(
        "directory",
        inputs.snapshot.hash,
        inputs.counts,
        observation.materialization_counts,
        inputs.excluded_paths,
        inputs.freshness,
    )
