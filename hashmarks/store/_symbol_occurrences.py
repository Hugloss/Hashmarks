"""Ordered visible occurrences for individual searches and bounded owner batches."""

from __future__ import annotations

from functools import lru_cache
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Sequence

    from ._map_store import WorkspaceMapStore


@lru_cache(maxsize=12)
def occurrence_sql(
    scoped: bool, include_short_name: bool, slot: int | None = None
) -> str:
    """Only SQL shapes are cached. Every repository value is a bound parameter."""
    scope = "AND s.path=:path" if scoped else ""
    short_name = "OR s.name=:query" if include_short_name else ""
    query, name, parent, prefix = ":query", ":name", ":parent", ":repeat_prefix"
    if slot is not None:
        # Batches accept only top-level identifiers, so name == qualname.
        query = name = f":q{slot}"
        parent = "NULL"
        prefix = f"({query} || '@L')"
    return f"""SELECT s.*, f.evidence_visibility FROM symbol s
                JOIN file_map f ON f.path=s.path
                WHERE f.evidence_visibility!='deny' {scope}
                  AND (s.qualname={query} {short_name}
                       OR (f.language='python' AND s.name={name} AND
                           (s.parent IS {parent} OR instr(s.qualname,{prefix})=1)))
                ORDER BY CASE WHEN s.qualname={query} THEN 0 ELSE 1 END,
                         s.path,s.start_line,s.qualname LIMIT :bound"""


@lru_cache(maxsize=8)
def _batch_sql(count: int) -> str:
    # Keep LIMIT inside each ordered search. Repeated declarations cannot
    # consume a different owner's two rows, even when that owner has no match.
    return " UNION ALL ".join(
        f"SELECT {i} AS owner_slot, * FROM ({occurrence_sql(True, False, i)})"
        for i in range(count)
    )


def owner_candidates(
    store: WorkspaceMapStore, path: str, owners: Sequence[str]
) -> dict[str, list[dict]]:
    """Use the current snapshot's exact (name, path, 2) probes, including misses."""
    if (
        len(owners) > 8
        or type(path) is not str
        or any(type(q) is not str or not q.isidentifier() for q in owners)
    ):
        raise ValueError("expected at most eight identifier owners at one path")
    inputs = store._reconciliation_inputs
    result: dict[str, list[dict]] = {}
    pending = []
    for owner in dict.fromkeys(owners):
        if inputs is not None and (owner, path, 2) in inputs.probes:
            result[owner] = store.visible_symbol_candidates(owner, path=path, limit=2)
        else:
            pending.append(owner)
    if len(pending) == 1:
        name = pending[0]
        result[name] = store.visible_symbol_candidates(name, path=path, limit=2)
    elif pending:
        result.update(_read_batch(store, path, pending))
    return result


def _read_batch(
    store: WorkspaceMapStore, path: str, names: list[str]
) -> dict[str, list[dict]]:
    params: dict[str, str | int] = {"path": path, "bound": 2}
    params.update({f"q{i}": name for i, name in enumerate(names)})
    store._count_read("visible_symbol_candidate_batches")
    rows: dict[str, list[dict]] = {name: [] for name in names}
    for raw in store._db.execute(_batch_sql(len(names)), params):
        row = dict(raw)
        rows[names[row.pop("owner_slot")]].append(row)
    inputs = store._reconciliation_inputs
    for name, candidates in rows.items():
        store._count_read("visible_symbol_batched_owners")
        if inputs is not None and not inputs.retain_probe((name, path, 2), candidates):
            store._count_read("visible_symbol_candidate_bypass")
    return rows
