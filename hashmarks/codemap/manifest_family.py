"""Observe which dependency-manifest families a project root declares.

This is repository evidence only: which manifests exist and which
``[tool.*]`` tables a ``pyproject.toml`` carries. It never classifies
readiness, conversion safety, or migration policy; consumers own those
decisions. Reads are bounded and a malformed ``pyproject.toml`` is
reported as unparsed rather than raising.
"""

from __future__ import annotations

import tomllib
from pathlib import Path

_MAX_MANIFEST_BYTES = 256 * 1024
_TOOL_FAMILIES = {"poetry": "poetry", "pdm": "pdm", "rye": "rye"}


def _read_bounded(path: Path) -> bytes | None:
    try:
        if path.stat().st_size > _MAX_MANIFEST_BYTES:
            return None
        return path.read_bytes()
    except OSError:
        return None


def _pyproject_families(
    base: Path,
) -> tuple[list[str], list[str], list[str], bool, bool]:
    """Return (manifests, families, tool_tables, pep621, unparsed) for pyproject."""
    pyproject = base / "pyproject.toml"
    if not pyproject.is_file():
        return [], [], [], False, False
    raw = _read_bounded(pyproject)
    if raw is None:
        return ["pyproject.toml"], [], [], False, True
    try:
        document = tomllib.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, tomllib.TOMLDecodeError):
        return ["pyproject.toml"], [], [], False, True
    families: list[str] = []
    tool_tables: list[str] = []
    pep621 = isinstance(document.get("project"), dict)
    if pep621:
        families.append("pep621")
    tool = document.get("tool")
    if isinstance(tool, dict):
        for name, family in _TOOL_FAMILIES.items():
            if isinstance(tool.get(name), dict):
                tool_tables.append(name)
                families.append(family)
    return ["pyproject.toml"], families, tool_tables, pep621, False


def _requirements_families(base: Path) -> tuple[list[str], list[str]]:
    """Return (manifests, families) for requirements.in / requirements*.txt."""
    manifests: list[str] = []
    families: list[str] = []
    if (base / "requirements.in").is_file():
        manifests.append("requirements.in")
        families.append("pip-tools")
    requirement_files = sorted(
        path.name
        for path in base.glob("requirements*.txt")
        if path.is_file() and path.name != "requirements.in"
    )
    if requirement_files:
        manifests.extend(requirement_files)
        families.append("pip-requirements")
    return manifests, families


def observe_manifest_family(root: str | Path) -> dict[str, object]:
    """Report the dependency-manifest families declared at one project root.

    ``families`` lists, in fixed order: ``uv`` (``uv.lock``), ``pep621``
    (a ``[project]`` table), ``poetry``/``pdm``/``rye`` (``[tool.*]``
    tables), ``pip-tools`` (``requirements.in``), and
    ``pip-requirements`` (``requirements*.txt``). ``manifests`` lists the
    observed manifest paths relative to ``root``. A present but
    unparseable ``pyproject.toml`` sets ``pyproject_unparsed`` instead of
    guessing at its tables.
    """
    base = Path(root)
    manifests: list[str] = []
    families: list[str] = []
    if (base / "uv.lock").is_file():
        manifests.append("uv.lock")
        families.append("uv")
    project_manifests, project_families, tool_tables, pep621, unparsed = (
        _pyproject_families(base)
    )
    manifests.extend(project_manifests)
    families.extend(project_families)
    requirement_manifests, requirement_families = _requirements_families(base)
    manifests.extend(requirement_manifests)
    families.extend(requirement_families)
    return {
        "manifests": manifests,
        "families": families,
        "pep621_project": pep621,
        "tool_tables": tool_tables,
        "pyproject_unparsed": unparsed,
    }
