"""Measure completed lexical work without retaining syntax or supplying bindings."""

from __future__ import annotations

import ast
from collections import Counter
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from typing import Literal
from weakref import ReferenceType, ref

_MAX_ENTRIES = 32_768
_MAX_QUERIES = 4096
_Producer = Literal["visitor", "fallback", "export", "function"]
_Node = ReferenceType[ast.AST]
_Entry = tuple[_Node, _Node, bool, bool]


@dataclass(slots=True)
class WriteCosts:
    """Compare direct entries before name selection and ordered queries after it."""

    _entries: dict[_Entry, _Producer] = field(default_factory=dict, repr=False)
    _queries: set[tuple[_Node, str, int | None]] = field(
        default_factory=set, repr=False
    )
    counts: Counter[str] = field(default_factory=Counter)
    repeats: Counter[str] = field(default_factory=Counter)

    def entry(
        self,
        owner: ast.AST | None,
        statement: ast.AST,
        producer: _Producer,
        rules: tuple[bool, bool],
        names: Iterable[str],
    ) -> Iterator[str]:
        # A positive local lookup may stop mid-statement. Never finish that
        # generator for the sake of diagnostics or count its prefix as complete.
        self.counts["started"] += 1
        writes = 0
        for name in names:
            writes += 1
            yield name
        self.counts[producer] += 1
        if owner is None:
            self.counts["unclassified"] += 1
            return
        key = (ref(owner), ref(statement), *rules)
        previous = self._entries.get(key)
        if previous is not None:
            self.repeats[f"{previous}_to_{producer}"] += 1
            self.counts["repeated_writes"] += writes
        elif len(self._entries) < _MAX_ENTRIES:
            self._entries[key] = producer
        else:
            self.counts["unclassified"] += 1

    def query(self, owner: ast.AST | None, name: str, before_line: int | None) -> None:
        self.counts["ordered_queries"] += 1
        if owner is None or len(name) > 512:
            self.counts["unclassified_queries"] += 1
            return
        key = (ref(owner), name, before_line)
        if key in self._queries:
            self.counts["repeated_queries"] += 1
        elif len(self._queries) < _MAX_QUERIES:
            self._queries.add(key)
        else:
            self.counts["unclassified_queries"] += 1

    def clear_keys(self) -> None:
        self._entries.clear()
        self._queries.clear()

    def record(self) -> dict[str, object]:
        return {
            **{
                name: self.counts[name]
                for name in (
                    "started",
                    "visitor",
                    "fallback",
                    "export",
                    "function",
                    "unclassified",
                    "repeated_writes",
                    "ordered_queries",
                    "repeated_queries",
                    "unclassified_queries",
                )
            },
            "repeated_entries": sum(self.repeats.values()),
            "by_first_and_current": dict(sorted(self.repeats.items())),
        }
