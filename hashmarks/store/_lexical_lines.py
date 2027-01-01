"""Existing indexed same-line lexical nomination, with optional path scope."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import sqlite3
    from collections.abc import Iterable


def lexical_line_candidates(  # noqa: PLR0913 - explicit SQL selection bounds
    db: sqlite3.Connection,
    tokens: list[str],
    limit: int,
    *,
    source_only: bool,
    paths: Iterable[str] | None,
) -> list[dict]:
    """Return all-token line matches; no source-content or semantic claim."""
    unique = sorted({token.lower() for token in tokens if token})
    if not unique:
        return []
    placeholders = ",".join("?" for _ in unique)
    visibility = "AND f.evidence_visibility='source'" if source_only else ""
    scope = "" if paths is None else "AND l.path IN (SELECT value FROM json_each(?))"
    parameters = [*unique]
    if paths is not None:
        parameters.append(json.dumps(sorted(set(paths))))
    rows = db.execute(
        f"""SELECT l.path,l.line,f.evidence_visibility,COUNT(DISTINCT l.token) matches
        FROM lexical l JOIN file_map f ON f.path=l.path
        WHERE l.token IN ({placeholders}) {visibility} {scope}
        GROUP BY l.path,l.line
        HAVING matches=?
        ORDER BY l.path,l.line
        LIMIT ?""",
        (*parameters, len(unique), limit),
    ).fetchall()
    return [dict(row) for row in rows]
