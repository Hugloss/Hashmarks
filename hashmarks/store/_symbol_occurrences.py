"""Ordered visible occurrences for individual searches and bounded owner batches."""

from __future__ import annotations

from functools import lru_cache
from itertools import islice
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterable, Sequence

    from ._map_store import WorkspaceMapStore
    from ._queries import _ReconciliationInputs


def plain_probe(query: str, path: str | None, limit: int) -> bool:
    # Preserve the SQL path for nonstandard inputs (e.g. 1.0 hashes like 1).
    return (
        type(query) is str
        and (path is None or type(path) is str)
        and type(limit) is int
        and 1 <= limit <= 1024
    )


def symbol_text_bytes(rows: list[dict]) -> int:
    return sum(
        len(value.encode("utf-8"))
        for row in rows
        for value in row.values()
        if isinstance(value, str)
    )


def read_occurrences(
    store: WorkspaceMapStore,
    query: str,
    path: str | None,
    limit: int,
    include_short_name: bool,
) -> list[dict]:
    if limit < 1:
        raise ValueError("limit must be >= 1")
    parent, _, name = query.rpartition(".")
    sql = occurrence_sql(path is not None, include_short_name)
    params = {
        "query": query,
        "path": path,
        "name": name,
        "parent": parent or None,
        "repeat_prefix": query + "@L",
        "bound": min(limit, 1024),
    }
    costs = store._symbol_sql.get()
    if costs is None:
        rows = store._db.execute(sql, params).fetchall()
    elif path is None:
        rows = costs.read(store._db, sql, params, "global_single")
    elif include_short_name:
        rows = costs.read(store._db, sql, params, "path_lookup")
    else:
        rows = costs.read(
            store._db,
            sql,
            params,
            "owner_single" if costs.single_owner else "scoped_single",
        )
    return [dict(row) for row in rows]


@lru_cache(maxsize=20)
def occurrence_sql(
    scoped: bool, include_short_name: bool, slot: int | None = None
) -> str:
    """Only SQL shapes are cached. Every repository value is a bound parameter."""
    scope = "AND s.path=:path" if scoped else ""
    query, name, parent, prefix = ":query", ":name", ":parent", ":repeat_prefix"
    if slot is not None:
        # Batches accept only top-level identifiers, so name == qualname.
        query = name = f":q{slot}"
        parent = "NULL"
        prefix = f"({query} || '@L')"
    short_name = f"OR s.name={query}" if include_short_name else ""
    # For unqualified batch names the short-name match already includes
    # every repeated Python spelling. Scoped owners still need that branch.
    repeated = (
        ""
        if include_short_name and slot is not None
        else f"""OR (f.language='python' AND s.name={name} AND
                           (s.parent IS {parent} OR instr(s.qualname,{prefix})=1))"""
    )
    return f"""SELECT s.*, f.evidence_visibility FROM symbol s
                JOIN file_map f ON f.path=s.path
                WHERE f.evidence_visibility!='deny' {scope}
                  AND (s.qualname={query} {short_name} {repeated})
                ORDER BY CASE WHEN s.qualname={query} THEN 0 ELSE 1 END,
                         s.path,s.start_line,s.qualname LIMIT :bound"""


@lru_cache(maxsize=16)
def _batch_sql(count: int, *, scoped: bool = True) -> str:
    # Each ordered search keeps its own lookahead, including empty results.
    return " UNION ALL ".join(
        f"SELECT {i} AS owner_slot, * FROM ({occurrence_sql(scoped, not scoped, i)})"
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
        store._count_read("visible_symbol_single_owner")
        name = pending[0]
        result[name] = _single_owner(store, path, name)
    elif pending:
        result.update(_read_batch(store, path, pending))
    return result


def _single_owner(store: WorkspaceMapStore, path: str, name: str) -> list[dict]:
    costs = store._symbol_sql.get()
    if costs is None:
        return store.visible_symbol_candidates(name, path=path, limit=2)
    previous = costs.single_owner
    costs.single_owner = True
    try:
        return store.visible_symbol_candidates(name, path=path, limit=2)
    finally:
        costs.single_owner = previous


def _read_batch(
    store: WorkspaceMapStore, path: str, names: list[str]
) -> dict[str, list[dict]]:
    params: dict[str, str | int] = {"path": path, "bound": 2}
    params.update({f"q{i}": name for i, name in enumerate(names)})
    store._count_read("visible_symbol_candidate_batches")
    rows: dict[str, list[dict]] = {name: [] for name in names}
    sql = _batch_sql(len(names))
    costs = store._symbol_sql.get()
    cursor = (
        store._db.execute(sql, params)
        if costs is None
        else costs.read(store._db, sql, params, "owner_batch", len(names))
    )
    for raw in cursor:
        row = dict(raw)
        rows[names[row.pop("owner_slot")]].append(row)
    inputs = store._reconciliation_inputs
    for name, candidates in rows.items():
        store._count_read("visible_symbol_batched_owners")
        if inputs is not None and not inputs.retain_probe((name, path, 2), candidates):
            store._count_read("visible_symbol_candidate_bypass")
    return rows


def preload_names(
    store: WorkspaceMapStore,
    inputs: _ReconciliationInputs,
    names: Iterable[str],
    limit: int,
    budget: tuple[int, int, int],
) -> None:
    """Load exact short-name prefixes only within this reconciliation snapshot."""
    if type(limit) is not int or not 1 <= limit <= 65:
        raise ValueError("candidate batch limit must be between 1 and 65")
    searches, rows, size = budget
    pending = iter(
        dict.fromkeys(
            q
            for q in islice(names, 1024)
            if type(q) is str
            and q.isidentifier()
            and (q, None, limit) not in inputs.probes
        )
    )
    while inputs.rows < rows and inputs.text_bytes < size:
        count = min(8, searches - len(inputs.probes))
        if count < 2 or len(batch := list(islice(pending, count))) < 2:
            return
        if not _preload_batch(
            store, inputs, batch, limit, rows - inputs.rows, size - inputs.text_bytes
        ):
            return


def _preload_batch(
    store: WorkspaceMapStore,
    inputs: _ReconciliationInputs,
    names: list[str],
    limit: int,
    rows_left: int,
    bytes_left: int,
) -> bool:
    # Stage a bounded set. Never publish a partial prefix if the next
    # row would exceed the snapshot budget or iteration is interrupted.
    params: dict[str, str | int] = {"bound": limit}
    params.update({f"q{i}": name for i, name in enumerate(names)})
    weight = sum(len(name.encode()) for name in names)
    if weight > bytes_left:
        return False
    staged: list[list[dict]] = [[] for _ in names]
    count = 0
    store._count_read("visible_symbol_name_batches")
    for _ in names:
        store._count_read("visible_symbol_batched_names")
    sql = _batch_sql(len(names), scoped=False)
    costs = store._symbol_sql.get()
    cursor = (
        store._db.execute(sql, params)
        if costs is None
        else costs.read(store._db, sql, params, "name_batch", len(names))
    )
    for raw in cursor:
        row = dict(raw)
        slot = row.pop("owner_slot")
        weight += symbol_text_bytes([row])
        count += 1
        if count > rows_left or weight > bytes_left:
            store._count_read("visible_symbol_batch_bypass")
            return False
        staged[slot].append(row)
    # No caller has seen the staged rows. Transfer them directly and
    # copy only when a consumer requests its own mutable result.
    inputs.accept_preload(
        {(name, None, limit): staged[i] for i, name in enumerate(names)}, count, weight
    )
    return True
