"""Verification nomination for changed non-code paths by co-location.

Code paths get impact-based nomination from call and reverse-reference
evidence. Templates, generated files, and documents have no call graph,
so this observer nominates indexed ``test_*.py`` files in the changed
path's own directory or up to two parent directories. Nominations are
proximity only: they never claim impact, ownership, or sufficiency.
"""

from __future__ import annotations

from pathlib import PurePosixPath
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .structural_locality import RepositoryStructure

_MAX_DEPTH = 2


def _probe(
    structure: RepositoryStructure,
    directory: PurePosixPath,
    depth: int,
    seen: set[str],
    nominated: list[dict[str, object]],
    *,
    recursive: bool = False,
) -> None:
    for candidate in structure.store.navigation_files(str(directory), limit=32):
        candidate_path = PurePosixPath(candidate)
        inside = (
            candidate_path.is_relative_to(directory)
            if recursive
            else candidate_path.parent == directory
        )
        if (
            not inside
            or not candidate_path.name.startswith("test_")
            or not candidate_path.name.endswith(".py")
            or candidate in seen
        ):
            continue
        seen.add(candidate)
        nominated.append(
            {
                "path": candidate,
                "basis": "co-located-test",
                "qualification": "proximity-only",
                "directory_depth": depth,
            }
        )


def nominate_noncode_verifiers(
    structure: RepositoryStructure, path: str
) -> list[dict[str, object]]:
    """Nominate co-located test files for a changed non-code path.

    Each ancestor directory (up to two levels) is probed directly and
    through its ``tests/`` subdirectory, since ``docs/`` and ``tests/``
    are usually siblings rather than parent and child.
    """
    if not path or path.endswith(".py"):
        return []
    structure.index.sync()
    directory = PurePosixPath(path).parent
    nominated: list[dict[str, object]] = []
    seen: set[str] = set()
    for depth in range(_MAX_DEPTH + 1):
        _probe(structure, directory, depth, seen, nominated)
        _probe(structure, directory / "tests", depth, seen, nominated, recursive=True)
        if str(directory) in {".", ""}:
            break
        directory = directory.parent
    return nominated
