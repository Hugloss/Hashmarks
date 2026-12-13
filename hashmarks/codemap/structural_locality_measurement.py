"""Source-qualified declaration measurements within one structural read."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Literal, cast

from .model import EvidenceVisibility, qualified_symbol_span
from .repository_source import indexed_line_count, indexed_python_line_basis

if TYPE_CHECKING:
    from .structural_locality import RepositoryStructure
    from .structural_locality_model import LocalityNode


def locality_file_metrics(
    structure: RepositoryStructure,
    path: str,
    *,
    line_basis: Literal["python-universal", "physical-lf"] | None = None,
) -> dict[str, object]:
    meta, raw = structure.source.member(
        path, include_bytes=True, max_bytes=structure.index.max_index_bytes
    )
    if raw is None or meta.get("index_state") != "indexed":
        return {"lines": None, "bytes": None, "reason": meta.get("reason", "unindexed")}
    metrics: dict[str, object] = {
        "lines": indexed_line_count(raw, line_basis="python-universal"),
        "bytes": len(raw),
    }
    if line_basis is not None:
        metrics["_line_bound"] = (
            metrics["lines"]
            if line_basis == "python-universal"
            else indexed_line_count(raw, line_basis=line_basis)
        )
    return metrics


@dataclass
class LocalityReadReuse:
    """Disposable for one traversal or profile in one synchronized read scope."""

    require_parsed_source: bool = False
    nodes: dict[tuple[str, str, int, int], LocalityNode] = field(default_factory=dict)
    impacts: dict[str, frozenset[str]] = field(default_factory=dict)
    files: dict[str, dict[str, object]] = field(default_factory=dict)

    def declaration_span(
        self, structure: RepositoryStructure, symbol: Mapping[str, object]
    ) -> tuple[int, int]:
        """Qualify the original indexed values before counting or slicing lines."""
        path = str(symbol["path"])
        target = f"{path}::{symbol['qualname']}"
        if path not in self.files:
            structure.source.ensure_current(path)
        row = structure.reads.file_row(path)
        if self.require_parsed_source:
            if (
                row is not None
                and row["evidence_visibility"] != EvidenceVisibility.SOURCE.value
            ):
                raise PermissionError(
                    f"navigation requires source visibility: {target!r}"
                )
            if row is None or row["parse_error"] is not None:
                raise ValueError(f"navigation requires parsed source: {target!r}")
        span = qualified_symbol_span(symbol["start_line"], symbol["end_line"])
        if span is None:
            raise ValueError(f"expected a valid declaration span: {target!r}")
        if path not in self.files:
            self.files[path] = locality_file_metrics(
                structure,
                path,
                line_basis=indexed_python_line_basis(row) or "physical-lf",
            )
        line_count = cast("int | None", self.files[path].get("_line_bound"))
        if line_count is not None and span[1] > line_count:
            raise ValueError(f"declaration span exceeds source: {target!r}")
        return span
