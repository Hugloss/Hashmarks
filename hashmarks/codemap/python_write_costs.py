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
    by_query: dict[str, Counter[str]] = field(default_factory=dict)

    def prefix(self, completed: int, *, hit: bool) -> None:
        self.counts["function_prefix_entries"] += completed
        if hit:
            self.counts["function_prefix_hits"] += 1
        else:
            self.counts["function_prefix_resumes"] += 1
            self.counts["function_prefix_resumed_entries"] += completed

    def receiver(self, total: int, selected: int, *, indexed: bool) -> None:
        self.counts["receiver_lookups"] += 1
        self.counts["receiver_index_hits"] += indexed
        self.counts["receiver_statements"] += selected
        self.counts["receiver_skipped"] += total - selected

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

    def query(
        self,
        owner: ast.AST | None,
        name: str,
        before_line: int | None,
        *,
        reused: bool = False,
    ) -> None:
        group = "class" if isinstance(owner, ast.ClassDef) else "module"
        if before_line is not None:
            group += "_before_line"
        if group not in self.by_query:
            self.by_query[group] = Counter(walks=0, repeated=0, reuses=0)
        bucket = self.by_query[group]
        if reused:
            bucket["reuses"] += 1
            self.counts["ordered_reuses"] += 1
            return
        bucket["walks"] += 1
        self.counts["ordered_queries"] += 1
        if owner is None or len(name) > 512:
            self.counts["unclassified_queries"] += 1
            return
        key = (ref(owner), name, before_line)
        if key in self._queries:
            self.counts["repeated_queries"] += 1
            bucket["repeated"] += 1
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
                    "function_fallback_entries",
                    "function_fallback_overflow",
                    "function_early_exits",
                    "function_prefixes",
                    "function_prefix_hits",
                    "function_prefix_resumes",
                    "function_prefix_entries",
                    "function_prefix_resumed_entries",
                    "function_prefix_overflow",
                    "export_order_entries",
                    "export_order_overflow",
                    "fallback_flags",
                    "fallback_flag_overflow",
                    "module_summary_entries",
                    "module_summary_hits",
                    "module_summary_overflow",
                    "function_summaries",
                    "function_summary_hits",
                    "function_summary_overflow",
                    "receiver_lookups",
                    "receiver_index_hits",
                    "receiver_statements",
                    "receiver_skipped",
                    "ordered_reuses",
                    "ordered_queries",
                    "repeated_queries",
                    "unclassified_queries",
                )
            },
            "by_query": {
                group: dict(bucket) for group, bucket in self.by_query.items()
            },
            "repeated_entries": sum(self.repeats.values()),
            "by_first_and_current": dict(sorted(self.repeats.items())),
        }
