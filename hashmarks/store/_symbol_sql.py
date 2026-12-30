"""Opt-in SQLite adapter timings for one navigation read, without SQL or names."""

from __future__ import annotations

from dataclasses import dataclass, field
from time import perf_counter_ns
from typing import TYPE_CHECKING, Literal

if TYPE_CHECKING:
    import sqlite3
    from collections.abc import Iterable, Iterator

_Kind = Literal[
    "owner_single",
    "owner_batch",
    "global_single",
    "scoped_single",
    "name_batch",
    "path_lookup",
]


@dataclass(slots=True)
class _Cost:
    statements: int = 0
    searches: int = 0
    rows: int = 0
    execute_ns: int = 0
    fetch_ns: int = 0

    def record(self) -> dict[str, int | float]:
        return {
            "statements": self.statements,
            "searches": self.searches,
            "rows": self.rows,
            "execute_seconds": self.execute_ns / 1e9,
            "fetch_seconds": self.fetch_ns / 1e9,
            "seconds": (self.execute_ns + self.fetch_ns) / 1e9,
        }

    def stream(self, cursor: sqlite3.Cursor) -> Iterator[sqlite3.Row]:
        # Preserve early termination on budget bypass. No time spent in the
        # consumer (row conversion, byte accounting, cache insertion) is billed.
        while True:
            start = perf_counter_ns()
            try:
                row = next(cursor, None)
            finally:
                self.fetch_ns += perf_counter_ns() - start
            if row is None:
                return
            self.rows += 1
            yield row


@dataclass(slots=True)
class SymbolSqlCosts:
    _costs: dict[_Kind, _Cost] = field(default_factory=dict)
    single_owner: bool = False
    _in_group: int | None = None
    _groups: int = 0
    _largest: int = 0

    def begin_caller_group(self) -> None:
        """Start the next bounded caller search, without recording its identity."""
        self._in_group = 0

    def record(self) -> dict[str, dict[str, int | float]]:
        result: dict[str, dict[str, int | float]] = {
            key: row.record() for key, row in sorted(self._costs.items())
        }
        if self._groups:
            result["owner_single"].update(
                groups=self._groups, largest_group=self._largest
            )
        return result

    def read(
        self,
        db: sqlite3.Connection,
        sql: str,
        params: dict,
        kind: _Kind,
        searches: int = 1,
    ) -> Iterable[sqlite3.Row]:
        if kind == "owner_single" and self._in_group is not None:
            self._groups += int(self._in_group == 0)
            self._in_group += 1
            self._largest = max(self._largest, self._in_group)
        if kind not in self._costs:
            self._costs[kind] = _Cost()
        cost = self._costs[kind]
        cost.statements += 1
        cost.searches += searches
        start = perf_counter_ns()
        try:
            cursor = db.execute(sql, params)
        finally:
            cost.execute_ns += perf_counter_ns() - start
        if kind in {"name_batch", "owner_batch"}:
            return cost.stream(cursor)
        start = perf_counter_ns()
        try:
            rows = cursor.fetchall()
        finally:
            cost.fetch_ns += perf_counter_ns() - start
        cost.rows += len(rows)
        return rows
