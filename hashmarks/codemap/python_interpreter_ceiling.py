"""Diagnose Python parse failures against a declared ``requires-python`` floor.

The canonical Python grammar is the running interpreter's own ``ast`` module,
so a target project declaring a newer minimum than the runtime can produce
parse failures that are grammar-ceiling effects rather than source defects.
This module reports only that relationship: the nearest ancestor project's
declared floor, the running interpreter, and the indexed parse-failure count.
It never attributes a specific file's failure to grammar, never parses
beyond the runtime grammar, and stays silent when the floor is not
established from an indexed, source-visible manifest.
"""

from __future__ import annotations

import sys
import tomllib
from collections.abc import Iterator, Mapping
from typing import TYPE_CHECKING

from packaging.specifiers import SpecifierSet
from packaging.version import Version

from .source_member_reuse import source_member_once

if TYPE_CHECKING:
    from .repository_source import RepositorySource
    from .structural_locality import RepositoryStructure

_MAX_MANIFEST_BYTES = 256 * 1024


class _Unusable:
    """The nearest manifest cannot establish a floor or qualified absence."""


_UNUSABLE = _Unusable()


def _ancestor_manifest_paths(prefix: str) -> Iterator[str]:
    parts = prefix.split("/") if prefix and prefix != "." else []
    for depth in range(len(parts), -1, -1):
        base = "/".join(parts[:depth])
        yield f"{base}/pyproject.toml" if base else "pyproject.toml"


def _declared_minimum(expression: str) -> Version | None:
    """Only project bounded, numeric releases with an attainable lower bound."""
    if len(expression) > 256 or not expression.isascii():
        return None
    try:
        specifiers = SpecifierSet(expression)
        bounds = []
        for specifier in specifiers:
            version = specifier.version
            # Exclude local labels, arbitrary equality and prerelease semantics.
            if not all(part.isdecimal() for part in version.split(".")):
                return None
            parsed = Version(version)
            if len(parsed.release) > 3 or specifier.operator == "===":
                return None
            if specifier.operator in (">=", "==", "~="):
                bounds.append(parsed)
            elif specifier.operator == ">":
                bounds.append(
                    Version(f"{parsed.major}.{parsed.minor}.{parsed.micro + 1}")
                )
        minimum = max(bounds, default=None)
        return minimum if minimum is not None and minimum in specifiers else None
    except ValueError:
        return None


def _read_manifest(
    source: RepositorySource, path: str
) -> tuple[str, Version] | _Unusable | None:
    """Continue to a parent only after Source proves this path absent."""
    meta, raw = source_member_once(source, path, max_bytes=_MAX_MANIFEST_BYTES)
    if meta.get("state") == "known-absent":
        return None
    if (
        raw is None
        or meta.get("state") != "known-present"
        or meta.get("index_state") != "indexed"
        or meta.get("evidence_visibility") != "source"
    ):
        return _UNUSABLE
    try:
        document = tomllib.loads(raw.decode("utf-8"))
    except (ValueError, RecursionError):
        return _UNUSABLE
    project = document.get("project")
    if not isinstance(project, dict):
        return _UNUSABLE
    expression = project.get("requires-python")
    if not isinstance(expression, str) or not expression.strip():
        return _UNUSABLE
    minimum = _declared_minimum(expression)
    return (expression.strip(), minimum) if minimum is not None else _UNUSABLE


def _python_parse_failed(coverage: Mapping[str, object]) -> int:
    languages = coverage.get("languages")
    if not isinstance(languages, list):
        return 0
    for row in languages:
        if (
            isinstance(row, Mapping)
            and row.get("language") == "python"
            and row.get("declaration_basis") == "python-ast"
        ):
            excluded = row.get("excluded")
            if isinstance(excluded, Mapping):
                count = excluded.get("parse-failed")
                return count if type(count) is int else 0
            return 0
    return 0


def python_interpreter_ceiling(
    structure: RepositoryStructure, prefix: str, coverage: Mapping[str, object]
) -> dict[str, object] | None:
    """Report a grammar ceiling only when parse failures and a higher floor agree."""
    parse_failed = _python_parse_failed(coverage)
    if not parse_failed:
        return None
    runtime = Version(".".join(str(part) for part in sys.version_info[:3]))
    for path in _ancestor_manifest_paths(prefix):
        found = _read_manifest(structure.source, path)
        if found is None:
            continue
        if not isinstance(found, tuple):
            return None
        expression, minimum = found
        if minimum <= runtime:
            return None
        return {
            "interpreter": str(runtime),
            "declared_requires_python": expression,
            "declared_minimum": str(minimum),
            "manifest_path": path,
            "parse_failed_files": parse_failed,
        }
    return None
