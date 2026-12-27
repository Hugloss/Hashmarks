"""Ordered function writes for one live caller input, before scope construction."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING
from weakref import ReferenceType, ref

if TYPE_CHECKING:
    import ast
    from collections.abc import Iterator

    from hashmarks.python_ast_cache import PythonAstSnapshot

    from .python_exports import PythonExportBindings
    from .python_write_costs import WriteCosts

    _Function = ast.FunctionDef | ast.AsyncFunctionDef
    _Row = tuple[
        ReferenceType[_Function], int, ReferenceType[ast.stmt], tuple[str, ...]
    ]


_MAX_ENTRIES = 256
_MAX_WRITES = 1024
_MAX_CHARACTERS = 32 * 1024


@dataclass(slots=True)
class FunctionFallbacks:
    """Hold only fully exhausted direct statements, including empty results."""

    snapshot: ReferenceType[PythonAstSnapshot]
    index: ReferenceType[PythonExportBindings]
    rows: list[_Row] = field(default_factory=list)
    writes: int = 0
    characters: int = 0

    def observe(
        self,
        function: _Function,
        position: int,
        names: Iterator[str],
        costs: WriteCosts | None,
    ) -> Iterator[str]:
        if len(self.rows) >= _MAX_ENTRIES:
            if costs is not None:
                costs.counts["function_fallback_overflow"] += 1
            return names
        return self._collect(function, position, names, costs)

    def _collect(
        self,
        function: _Function,
        position: int,
        names: Iterator[str],
        costs: WriteCosts | None,
    ) -> Iterator[str]:
        statement = function.body[position]
        ordered: list[str] = []
        characters = self.characters
        for name in names:
            # The consumer can stop here. Never drain or publish the prefix.
            yield name
            characters += len(name)
            if (
                self.writes + len(ordered) >= _MAX_WRITES
                or characters > _MAX_CHARACTERS
            ):
                if costs is not None:
                    costs.counts["function_fallback_overflow"] += 1
                yield from names
                return
            ordered.append(name)
        self.rows.append((ref(function), position, ref(statement), tuple(ordered)))
        self.writes += len(ordered)
        self.characters = characters
        if costs is not None:
            costs.counts["function_fallback_entries"] += 1
