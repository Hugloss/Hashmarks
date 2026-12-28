"""Root manifest names and explicit Python project tables, without tool inference."""

from __future__ import annotations

import tomllib
from heapq import nsmallest
from typing import TYPE_CHECKING

from hashmarks.records import EvidenceVisibility

from .python_uv_manifest_declarations import MAX_MANIFEST_BYTES

if TYPE_CHECKING:
    from .repository_source import RepositorySource

_MAX_REQUIREMENT_FILES = 256
_TOOL_TABLES = ("poetry", "pdm", "rye")


def _project_tables(source: RepositorySource) -> tuple[bool | None, list[str], object]:
    member, raw = source.member(
        "pyproject.toml", include_bytes=True, max_bytes=MAX_MANIFEST_BYTES
    )
    if (
        raw is None
        or member.get("evidence_visibility") != EvidenceVisibility.SOURCE.value
    ):
        return None, [], None
    revision = member["member_revision"]
    try:
        document = tomllib.loads(raw.decode("utf-8"))
    except (ValueError, RecursionError):
        return None, [], revision
    tools = document.get("tool", {})
    if not isinstance(tools, dict) or not isinstance(document.get("project", {}), dict):
        return None, [], revision
    return (
        "project" in document,
        [key for key in _TOOL_TABLES if isinstance(tools.get(key), dict)],
        revision,
    )


def manifest_family(source: RepositorySource) -> dict[str, object]:
    """Observe names at one admitted root and qualify tables from stable bytes."""
    admitted = set()
    for name in source.files.visible_root_names():
        if name in {"uv.lock", "pyproject.toml", "requirements.in"} or (
            name.startswith("requirements") and name.endswith(".txt")
        ):
            admitted.add(name)
    manifests = []
    families = []
    tables: list[str] = []
    project = revision = unparsed = None
    if "uv.lock" in admitted:
        manifests.append("uv.lock")
        families.append("uv")
    if "pyproject.toml" in admitted:
        manifests.append("pyproject.toml")
        project, tables, revision = _project_tables(source)
        unparsed = project is None
        if project:
            families.append("pep621")
        families.extend(tables)
    if "requirements.in" in admitted:
        manifests.append("requirements.in")
        families.append("requirements-in")
    requirements = [name for name in admitted if name.endswith(".txt")]
    if requirements:
        manifests.extend(nsmallest(_MAX_REQUIREMENT_FILES, requirements))
        families.append("requirements-txt")
    return {
        "manifests": manifests,
        "requirements_omitted": max(0, len(requirements) - _MAX_REQUIREMENT_FILES),
        "families": families,
        "pep621_project": project,
        "tool_tables": tables,
        "pyproject_unparsed": unparsed,
        "pyproject_revision": revision,
        "negative_evidence_admissible": False,
    }
