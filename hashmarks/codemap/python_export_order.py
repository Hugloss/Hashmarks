"""Preserve multi-write order when the export set alone cannot supply it."""

from __future__ import annotations

from dataclasses import dataclass, field
from itertools import chain
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterator

    from .python_write_costs import WriteCosts


_MAX_WRITES = 4096
_MAX_CHARACTERS = 64 * 1024


@dataclass(slots=True)
class ExportOrder:
    """One budget across all tracked modules in the caller observation."""

    writes: int = 0
    characters: int = 0

    def collect(
        self,
        names: Iterator[str],
        position: int,
        ordered: dict[int, tuple[str, ...]],
        costs: WriteCosts | None,
    ) -> frozenset[str]:
        # The caller already saw a second occurrence. Bound the temporary
        # prefix too, then finish the normal export set on overflow.
        prefix: list[str] = []
        characters = self.characters
        for name in names:
            characters += len(name)
            if self.writes + len(prefix) >= _MAX_WRITES or characters > _MAX_CHARACTERS:
                if costs is not None:
                    costs.counts["export_order_overflow"] += 1
                return frozenset(chain(prefix, (name,), names))
            prefix.append(name)
        ordered[position] = tuple(prefix)
        self.writes += len(prefix)
        self.characters = characters
        if costs is not None:
            costs.counts["export_order_entries"] += 1
        return frozenset(prefix)
