"""Structural-locality packet values and their existing serialization identity."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Literal

from hashmarks import python_ast_cache
from hashmarks.operation_contract import operation_schema
from hashmarks.paths import normalize_relative_path

from .model import SignatureDisclosure
from .parsers import parser_signature
from .providers import source_grammar
from .source_languages import SOURCE_LANGUAGES

if TYPE_CHECKING:
    from .providers import SourceRangeProvider

LOCALITY_SCHEMA = operation_schema("structural_locality")
LOCALITY_DELTA_SCHEMA = operation_schema("structural_locality_delta")
DEFAULT_CALL_LIMIT = 64
DEFAULT_REF_LIMIT = 256
VERIFICATION_MAX_DEPTH = 3


class LocalityNodeFacts(SignatureDisclosure):
    path: str
    qualname: str
    name: str
    kind: str
    lines: list[int]
    navigation_depth: int
    file_digest: str
    forwarding_only: bool | None
    forwarding_provider: str
    exact_callers: list[dict[str, object]]
    exact_caller_count: int
    caller_reference_bound_complete: bool
    unresolved_caller_candidates: list[dict[str, object]]


class LocalityNode(LocalityNodeFacts):
    symbol_id: str
    symbol_source_identity: str
    symbol_evidence_identity: str


@dataclass
class LocalityReadReuse:
    """Disposable for one profile in one synchronized read scope."""

    nodes: dict[tuple[str, str, int, int], LocalityNode] = field(default_factory=dict)
    impacts: dict[str, frozenset[str]] = field(default_factory=dict)
    files: dict[str, dict[str, object]] = field(default_factory=dict)


@dataclass(frozen=True)
class LocalityVerification:
    impact: frozenset[str]
    callers: frozenset[str]

    def paths(self) -> list[str]:
        return sorted(self.impact | self.callers)

    def reasons(self, paths: Sequence[str]) -> list[list[str]]:
        """One reason list per returned path, retaining both independent witnesses."""
        return [
            (["file-impact"] if path in self.impact else [])
            + (["exact-caller"] if path in self.callers else [])
            for path in paths
        ]


def locality_coordinate(value: object) -> int:
    """Coerce an indexed coordinate without supplying a missing position."""
    if not isinstance(value, (int, str, float, bytes, bytearray)):
        raise TypeError("structural source coordinates must be numeric")
    return int(value)


def locality_line_count(
    raw: bytes, *, line_basis: Literal["python-universal", "physical-lf"]
) -> int:
    """Count source lines in the indexed coordinates, excluding a final empty row."""
    breaks = raw.count(b"\n")
    endings = (b"\n",)
    if line_basis == "python-universal":
        breaks += raw.count(b"\r") - raw.count(b"\r\n")
        endings = (b"\n", b"\r")
    return breaks + int(bool(raw) and not raw.endswith(endings))


def locality_span_valid(
    start: object, end: object, *, line_count: int | None = None
) -> bool:
    """Keep raw integral spans within a known bound; None carries no EOF proof."""
    return (
        type(start) is int
        and type(end) is int
        and 1 <= start <= end
        and (line_count is None or end <= line_count)
    )


def locality_identity(payload: Mapping[str, object]) -> str:
    encoded = json.dumps(
        payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")
    return "sha256:" + hashlib.sha256(encoded).hexdigest()


def locality_parser_provenance(provider: SourceRangeProvider) -> dict[str, str]:
    """Bind the finite configured grammar surface, including reverse evidence.

    A target's language does not bound its callers or resolution candidates.
    Conservatively qualify every grammar from the existing source-language owner;
    an unrelated configured parser change also invalidates comparison. Hash the
    signatures so custom provider details and their size do not reach packets.
    """
    grammars = {"text"}
    for suffix in SOURCE_LANGUAGES:
        grammar = source_grammar("member" + suffix)
        if grammar is not None:
            grammars.add(grammar)
    signatures = {
        grammar: parser_signature(grammar, provider) for grammar in sorted(grammars)
    }
    return {
        "python_grammar": python_ast_cache.python_ast_signature(),
        "parser_configuration_identity": locality_identity(signatures),
    }


def locality_measurement_identity(
    bounds: Mapping[str, object], parser_provenance: Mapping[str, str]
) -> str:
    """Qualify existing measurement bounds with their canonical parser owners."""
    return locality_identity({"bounds": bounds, "parser_provenance": parser_provenance})


CallTargetResolver = Callable[
    [Mapping[str, object]],
    tuple[dict[str, object] | None, list[str], bool, bool],
]


def union_line_count(rows: Sequence[Mapping[str, object]]) -> int:
    by_path: dict[str, list[tuple[int, int]]] = {}
    for row in rows:
        lines = row.get("lines")
        if (
            not isinstance(lines, Sequence)
            or isinstance(lines, (str, bytes, bytearray))
            or len(lines) != 2
        ):
            continue
        by_path.setdefault(str(row["path"]), []).append((int(lines[0]), int(lines[1])))
    total = 0
    for spans in by_path.values():
        current_start: int | None = None
        current_end: int | None = None
        for start, end in sorted(spans):
            if current_start is None:
                current_start, current_end = start, end
                continue
            assert current_end is not None
            if start <= current_end + 1:
                current_end = max(current_end, end)
                continue
            total += current_end - current_start + 1
            current_start, current_end = start, end
        if current_start is not None and current_end is not None:
            total += current_end - current_start + 1
    return total


def locality_dimensions(
    ordered_nodes: Sequence[LocalityNode],
    target_node: LocalityNode,
    *,
    unresolved_count: int,
    external_count: int,
    verifier_count: int,
) -> dict[str, int]:
    """Project the same per-target measurements for detail and profile views."""
    return {
        "symbol_count": len(ordered_nodes),
        "file_count": len({str(row["path"]) for row in ordered_nodes}),
        "max_navigation_depth": max(
            (row["navigation_depth"] for row in ordered_nodes), default=0
        ),
        "forwarding_only_symbol_count": sum(
            1 for row in ordered_nodes if row["forwarding_only"] is True
        ),
        "forwarding_unknown_symbol_count": sum(
            1 for row in ordered_nodes if row["forwarding_only"] is None
        ),
        "context_lines": union_line_count(ordered_nodes),
        "verifier_file_count": verifier_count,
        "cross_file_symbol_count": sum(
            1 for row in ordered_nodes if str(row["path"]) != str(target_node["path"])
        ),
        "unresolved_call_count": unresolved_count,
        "external_or_unindexed_call_count": external_count,
        "target_exact_caller_count": target_node["exact_caller_count"],
    }


def locality_target_parts(target: str, *, strict: bool = False) -> tuple[str, str]:
    if "::" not in target:
        raise ValueError("structural locality requires an exact path::qualname target")
    raw_path, qualname = target.split("::", 1)
    path = normalize_relative_path(raw_path.strip(), allow_root=False)
    if strict and (
        raw_path != raw_path.strip()
        or path != path.strip()
        or qualname != qualname.strip()
    ):
        raise ValueError(
            "navigation target components cannot have surrounding whitespace"
        )
    qualname = qualname.strip()
    if not qualname:
        raise ValueError("target path and qualname must be non-empty")
    return path, qualname
