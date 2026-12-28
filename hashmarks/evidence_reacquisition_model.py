"""Shared reacquisition descriptor rules below context and integrity checks.

These rules canonicalize evidence scopes, dependency selectors and
relationship observations. They prove descriptor shape only; equal
descriptors alone never establish current freshness.
"""

from __future__ import annotations

from .paths import normalize_relative_path


def _reacquisition_scopes(rows: object) -> list[dict[str, object]]:
    if not isinstance(rows, list) or len(rows) > 256:
        raise ValueError("invalid bounded evidence scopes")
    scopes: list[dict[str, object]] = []
    for row in rows:
        if not isinstance(row, dict) or row.get("scope") not in (
            "member",
            "lines",
            "python-symbol-lines",
        ):
            raise ValueError("invalid evidence scope")
        path = row.get("path")
        if (
            not isinstance(path, str)
            or normalize_relative_path(path, allow_root=False) != path
        ):
            raise ValueError("invalid reacquisition path")
        scope: dict[str, object] = {"scope": row["scope"], "path": path}
        if row["scope"] != "member":
            start, end = row.get("start_line"), row.get("end_line")
            if (
                type(start) is not int
                or type(end) is not int
                or start < 1
                or end < start
            ):
                raise ValueError("invalid reacquisition span")
            if row["scope"] == "python-symbol-lines" and end >= 1 << 63:
                raise ValueError("invalid reacquisition span")
            scope.update(start_line=start, end_line=end)
        scopes.append(scope)
    return scopes


def _reacquisition_dependencies(rows: object) -> list[str]:
    if not isinstance(rows, list) or len(rows) > 512:
        raise ValueError("invalid evidence dependencies")
    paths = []
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("invalid declared dependency")
        path = row.get("path")
        if (
            not isinstance(path, str)
            or normalize_relative_path(path, allow_root=False) != path
        ):
            raise ValueError("invalid declared dependency path")
        paths.append(path)
    return sorted(set(paths))


def _reacquisition_relationships(row: object) -> tuple[bool, int]:
    if not isinstance(row, dict) or row.get("state") not in (
        "observed",
        "not-requested",
    ):
        raise ValueError("invalid relationship observation state")
    bounds = row.get("bounds")
    if not isinstance(bounds, dict):
        raise ValueError("missing relationship observation bounds")
    limit = bounds.get("limit_per_path")
    if type(limit) is not int or not 1 <= limit <= 1000:
        raise ValueError("invalid relationship observation bound")
    return row["state"] == "observed", limit
