"""Bounded proximity evidence for an indexed, source-visible text member."""

from __future__ import annotations

from heapq import nsmallest
from pathlib import PurePosixPath
from typing import TYPE_CHECKING

from hashmarks.paths import is_canonical_member_path
from hashmarks.records import EvidenceVisibility

from .repository_domains import RepositoryDomain, classify_repository_path, is_test_path

if TYPE_CHECKING:
    from .structural_locality import RepositoryStructure

_MAX_DEPTH = 2
_MAX_NOMINATIONS = 32


def _distance(
    path: PurePosixPath, directories: tuple[PurePosixPath, ...]
) -> int | None:
    for depth, directory in enumerate(directories):
        if path.parent == directory or path.is_relative_to(directory / "tests"):
            return depth
    return None


def _nearby_tests(
    structure: RepositoryStructure, owner: PurePosixPath
) -> list[dict[str, object]]:
    directories = tuple(owner.parents[: _MAX_DEPTH + 1])
    prefix = directories[-1].as_posix() if directories[-1].parts else ""
    matches = []
    for candidate in structure.store.python_test_candidates(prefix):
        path = PurePosixPath(candidate)
        if not (
            is_canonical_member_path(candidate)
            and path.name.startswith("test_")
            and is_test_path(candidate)
        ):
            continue
        depth = _distance(path, directories)
        if depth is not None:
            matches.append((depth, candidate))
    preview = nsmallest(_MAX_NOMINATIONS, matches)
    return [
        {
            "path": candidate,
            "basis": "co-located-test",
            "qualification": "proximity-only",
            "directory_depth": depth,
            "omitted_count": len(matches) - len(preview),
            "negative_evidence_admissible": False,
        }
        for depth, candidate in preview
    ]


def nominate_noncode_verifiers(
    structure: RepositoryStructure, path: str
) -> list[dict[str, object]]:
    """Preview nearby Python test paths. No result proves coverage or absence."""
    if not isinstance(path, str) or not is_canonical_member_path(path):
        raise ValueError("noncode path must be a canonical repository member")
    publication = structure.index.sync(include_base_snapshot=False)
    with structure.reads.session(expected_generation=publication.generation):
        row = structure.reads.file_row(path)
        if (
            publication.skipped
            or row is None
            or row["language"] != "text"
            or row["evidence_visibility"] != EvidenceVisibility.SOURCE.value
            or RepositoryDomain.SCRIPT in classify_repository_path(path)
        ):
            return []
        return _nearby_tests(structure, PurePosixPath(path))
