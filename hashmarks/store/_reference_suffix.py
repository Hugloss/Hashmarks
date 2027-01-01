"""Existing reverse-reference owner: exact or dotted qualified-spelling prefix."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import sqlite3


def suffix_reference_rows(
    db: sqlite3.Connection,
    short: str,
    suffix: str,
    limit: int,
    *,
    scope: str,
) -> list[dict]:
    if scope not in ("suffix", "exact", "relative"):
        raise ValueError("unsupported reference suffix scope")
    exact_only = scope == "exact"
    relative_only = scope == "relative"
    # Use a literal dotted component boundary before LIMIT. LIKE can
    # consume unrelated names (including underscores as wildcards).
    predicate = (
        "e.target=?"
        if exact_only
        else "(e.target=? OR substr(e.target, -(length(?)+1)) = '.' || ?)"
    )
    parameters = (short, suffix) if exact_only else (short, suffix, suffix, suffix)
    if relative_only:
        predicate += " AND substr(e.target,1,1)='.'"
    rows = db.execute(
        f"""SELECT e.*,f.evidence_visibility
        FROM edge e JOIN file_map f ON f.path=e.path
        WHERE e.target_short=? AND {predicate}
        ORDER BY e.path,e.line LIMIT ?""",
        (*parameters, limit),
    ).fetchall()
    return [dict(row) for row in rows]
