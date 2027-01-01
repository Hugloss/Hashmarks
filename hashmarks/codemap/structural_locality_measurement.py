"""Source-qualified declaration measurements within one structural read."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Literal, cast

from hashmarks.python_ast_cache import observe_parse_origin, parse_python_ast
from hashmarks.records import EvidenceVisibility, qualified_symbol_span

from .source_coordinates import indexed_line_count, indexed_python_line_basis
from .source_member_reuse import source_member_once
from .structural_locality_model import NamedSymbolCandidateEvidence

if TYPE_CHECKING:
    from hashmarks.python_ast_cache import PythonSourceSnapshot

    from .structural_locality import RepositoryStructure
    from .structural_locality_model import LocalityNode

_ForwardingFacts = dict[tuple[int, str], bool | None]


def call_candidates(
    structure: RepositoryStructure,
    path: str,
    target: str,
    short: str,
    limit: int,
    *,
    incoming: bool,
) -> NamedSymbolCandidateEvidence:
    """Only live alias resolution selects the key, even after prefetch."""
    name = (
        structure.imports._python_imported_call_name(path, short)
        if target == short
        else short
    )
    scope = structure.reads.scope
    observe = scope is not None and structure.reads._diagnostics_enabled
    before = structure.store.candidate_read_counts() if observe else None
    probe = structure.store.visible_symbol_candidates(name, limit=limit + 1)
    if scope is not None and before is not None:
        kind = (
            "qualified"
            if target != short
            else "redirected"
            if name != short
            else "bare"
        )
        key = ("incoming_" if incoming else "outgoing_") + kind
        counts = scope.call_candidates.setdefault(
            key, {"single": 0, "prefetched": 0, "reuse": 0}
        )
        after = structure.store.candidate_read_counts()
        for bucket, prior, current in zip(
            ("single", "prefetched", "reuse"), before, after, strict=True
        ):
            counts[bucket] += current - prior
    return NamedSymbolCandidateEvidence(
        rows=[dict(row) for row in probe[:limit]], complete=len(probe) <= limit
    )


def calls_with_candidates(
    structure: RepositoryStructure, edges: list[dict[str, object]], limit: int
) -> list[dict[str, object]]:
    """Nominate raw spellings without observing live imports ahead of their call."""
    names = dict.fromkeys(
        str(edge.get("target") or "").strip().rpartition(".")[2] for edge in edges
    )
    if len(names) > 1:
        with structure.reads.diagnostic_phase("target.candidate_batches"):
            structure.store.preload_visible_names(names, limit)
    return edges


def locality_file_metrics(
    structure: RepositoryStructure,
    path: str,
    *,
    line_basis: Literal["python-universal", "physical-lf"] | None = None,
    python_forwarding: dict[str, _ForwardingFacts | None] | None = None,
    caller_snapshot: PythonSourceSnapshot | None = None,
) -> dict[str, object]:
    meta, raw = source_member_once(
        structure.source, path, max_bytes=structure.index.max_index_bytes
    )
    if raw is None or meta.get("index_state") != "indexed":
        return {"lines": None, "bytes": None, "reason": meta.get("reason", "unindexed")}
    if python_forwarding is not None:
        try:
            with observe_parse_origin("forwarding"):
                tree = parse_python_ast(raw, filename=path, snapshot=caller_snapshot)
        except (SyntaxError, ValueError, RecursionError):
            python_forwarding[path] = None
        else:
            # Keep only values derived from the admitted bytes. The bounded
            # Python AST cache remains free to evict the entire module.
            python_forwarding[path] = structure._python_forwarding_facts(tree)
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
    root_callers_only: bool = False
    reexports: list[tuple[str, str]] | None = None
    caller_sources: Mapping[str, PythonSourceSnapshot] = field(
        default_factory=dict, repr=False
    )
    nodes: dict[tuple[str, str, int, int], LocalityNode] = field(default_factory=dict)
    impacts: dict[str, frozenset[str]] = field(default_factory=dict)
    files: dict[str, dict[str, object]] = field(default_factory=dict)
    python_forwarding: dict[str, _ForwardingFacts | None] = field(default_factory=dict)

    def callers(
        self,
        structure: RepositoryStructure,
        row: Mapping[str, object],
        depth: int,
        ref_limit: int,
    ) -> tuple[list[dict[str, object]], list[str], list[dict[str, object]]]:
        # Only the root contributes caller evidence to a profile. Detail
        # traversals have their own reuse scope and publish every node.
        if self.root_callers_only and depth > 0:
            return [], ["callers-not-scanned"], []
        return structure._locality_callers(
            row, ref_limit=ref_limit, reexports=self.reexports if depth == 0 else None
        )

    def forwarding_only(
        self, path: str, *, start_line: int, name: str
    ) -> tuple[bool | None, str]:
        facts = self.python_forwarding.get(path)
        if facts is None:
            return None, "python-ast-unavailable"
        forwarding = facts.get((start_line, name))
        if forwarding is None:
            return None, "python-symbol-node-ambiguous"
        return forwarding, "python-ast"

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
            python_basis = indexed_python_line_basis(row)
            self.files[path] = locality_file_metrics(
                structure,
                path,
                line_basis=python_basis or "physical-lf",
                caller_snapshot=self.caller_sources.get(path),
                python_forwarding=self.python_forwarding
                if python_basis is not None
                else None,
            )
        line_count = cast("int | None", self.files[path].get("_line_bound"))
        if line_count is not None and span[1] > line_count:
            raise ValueError(f"declaration span exceeds source: {target!r}")
        return span
