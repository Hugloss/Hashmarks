"""Small orientation projections over existing source and declaration owners."""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Mapping
from typing import TYPE_CHECKING

from hashmarks.records import EvidenceVisibility

from .documentation_toc import documentation_toc
from .make_shell_declarations import MAX_MAKE_SHELL_BYTES, declared_make_target_names
from .npm_manifest_declarations import MAX_NPM_BYTES, declared_npm_script_names

if TYPE_CHECKING:
    from .repository_source import RepositorySource

_PATH_LIMIT = 8
_CHECK_LIMIT = 8
_CHECK_NAMES = frozenset(
    {"check", "test", "tests", "lint", "verify", "format", "typecheck", "preflight"}
)
_MAP_NAMES = frozenset(
    {
        "codemap.md",
        "code-map.md",
        "code_map.md",
        "repository-map.md",
        "repository_map.md",
        "repo-map.md",
        "repo_map.md",
    }
)


def _path_candidates(
    source: RepositorySource, rows: Iterable[Mapping[str, object]]
) -> list[str]:
    paths: list[str] = []
    for row in rows:
        path = str(row["path"])
        decision = source.files.decide(path)
        if (
            row.get("evidence_visibility") != EvidenceVisibility.DENY.value
            and decision.index
            and decision.evidence_visibility is not EvidenceVisibility.DENY
        ):
            paths.append(path)
    return paths


def _check_names(names: tuple[str, ...]) -> list[str]:
    # Names are only a navigation cue, not proof of verification behavior.
    candidates = [
        name
        for name in names
        if len(name) <= 128
        and _CHECK_NAMES.intersection(re.split(r"[-_:./]", name.lower()))
    ]
    return sorted(
        set(candidates), key=lambda name: (name.lower() not in _CHECK_NAMES, name)
    )


def _check_declarations(
    source: RepositorySource,
    path: str,
    kind: str,
    max_bytes: int,
    parser: Callable[[bytes], tuple[str, ...]],
) -> dict[str, object]:
    observation, raw = source.member(path, include_bytes=True, max_bytes=max_bytes)
    result: dict[str, object] = {"path": path, "kind": kind}
    if raw is None:
        return {**result, "state": "unavailable", "reason": observation.get("reason")}
    try:
        names = _check_names(parser(raw))
    except (ValueError, UnicodeError):
        return {**result, "state": "unsupported-source"}
    return {
        **result,
        "state": "observed-syntax",
        "names": names[:_CHECK_LIMIT],
        "omitted": max(0, len(names) - _CHECK_LIMIT),
        "member_revision": observation["member_revision"],
    }


def repository_documentation_toc(
    source: RepositorySource, query: str | list[str]
) -> dict[str, object]:
    paths = source.store.paths()
    maps = [path for path in paths if path.rsplit("/", 1)[-1].lower() in _MAP_NAMES]
    return documentation_toc(source, paths, maps, query)


def repository_orientation(source: RepositorySource) -> dict[str, object]:
    """Return bounded paths and root check-named declarations, not execution advice."""
    candidates = [
        path
        for path in source.store.paths()
        if path in {"Makefile", "package.json"}
        or path.rsplit("/", 1)[-1].lower() in _MAP_NAMES
    ]
    paths = _path_candidates(source, source.reads.file_rows(candidates).values())
    instructions = _path_candidates(
        source,
        (
            row
            for row in source.store.repository_instruction_file_rows()
            if str(row["path"]).rsplit("/", 1)[-1]
            in {"AGENTS.md", "AGENTS.override.md"}
        ),
    )
    maps = [path for path in paths if path.rsplit("/", 1)[-1].lower() in _MAP_NAMES]
    checks = [
        _check_declarations(source, path, kind, bound, parser)
        for path, kind, bound, parser in (
            (
                "Makefile",
                "make-target",
                MAX_MAKE_SHELL_BYTES,
                declared_make_target_names,
            ),
            ("package.json", "npm-script", MAX_NPM_BYTES, declared_npm_script_names),
        )
        if path in paths
    ]
    return {
        "instruction_files": instructions[:_PATH_LIMIT],
        "repository_map_candidates": maps[:_PATH_LIMIT],
        "orientation_path_omissions": {
            "instruction_files": max(0, len(instructions) - _PATH_LIMIT),
            "repository_map_candidates": max(0, len(maps) - _PATH_LIMIT),
        },
        "declared_check_candidates": checks,
        "orientation_scope": "indexed paths; map basenames and check-named root Makefile/package.json syntax only; no execution or completeness claim",
    }
