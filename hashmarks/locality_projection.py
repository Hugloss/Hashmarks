"""Public, detached view of a structural-locality packet.

The canonical source observer is ``CodeMap.structure.locality`` (or its
CLI/MCP counterpart). This adapter does no repository I/O and cannot
establish that an old or caller-supplied packet remains fresh.
"""

from __future__ import annotations

from collections.abc import Mapping
from copy import deepcopy
from dataclasses import dataclass

from .codemap.structural_locality_model import locality_target_parts
from .operation_contract import operation_schema


def _object(value: object, label: str) -> dict[str, object]:
    if not isinstance(value, Mapping) or not all(isinstance(k, str) for k in value):
        raise ValueError(f"{label} must be a string-keyed object")
    return dict(value)


def _identity(packet: Mapping[str, object], key: str) -> str:
    value = packet.get(key)
    if not isinstance(value, str) or not value:
        raise ValueError(f"locality packet lacks {key}")
    return value


@dataclass(frozen=True, slots=True)
class LocalityEvidence:
    """A detached structural-locality measurement and its provenance."""

    target: str
    target_symbol_id: str
    nodes: tuple[dict[str, object], ...]
    edges: tuple[dict[str, object], ...]
    source_identity: str
    repository_identity: str
    measurement_configuration_identity: str
    evidence_identity: str
    freshness: dict[str, object]
    bounds: dict[str, object]
    unresolved_calls: tuple[dict[str, object], ...]
    external_or_unindexed_calls: tuple[dict[str, object], ...]

    def target_node(self) -> dict[str, object] | None:
        """Return a detached copy of the measured target node, if present."""
        return self.node(self.target_symbol_id)

    def node(self, symbol_id: str) -> dict[str, object] | None:
        """Return a detached copy of one already-observed node, if present."""
        if not isinstance(symbol_id, str) or not symbol_id:
            raise ValueError("symbol_id must be a non-empty string")
        return next(
            (
                deepcopy(node)
                for node in self.nodes
                if node.get("symbol_id") == symbol_id
            ),
            None,
        )

    def node_records(self) -> list[dict[str, object]]:
        """Return copies of all available nodes for independent consumer use."""
        return deepcopy(list(self.nodes))


def _records(packet: Mapping[str, object], key: str) -> tuple[dict[str, object], ...]:
    rows = packet.get(key)
    if not isinstance(rows, list):
        raise ValueError(f"locality {key} must be a list")
    return tuple(deepcopy(_object(row, key)) for row in rows)


def _validate_nodes(view: LocalityEvidence) -> None:
    if "::".join(locality_target_parts(view.target)) != view.target_symbol_id:
        raise ValueError("locality target differs from its symbol")
    identifiers = set()
    for node in view.nodes:
        identifier = _identity(node, "symbol_id")
        if (
            identifier in identifiers
            or identifier != f"{_identity(node, 'path')}::{_identity(node, 'qualname')}"
        ):
            raise ValueError("inconsistent locality node identity")
        identifiers.add(identifier)
    root = view.target_node()
    if root is None or root.get("symbol_source_identity") != view.source_identity:
        raise ValueError("locality target lacks its source binding")


def locality_evidence(packet: Mapping[str, object]) -> LocalityEvidence:
    """Project public locality facts without re-running CodeMap.

    The returned freshness field is a copy of the original observation; it
    is not a new verification or authority to reuse these facts after
    source edits.
    """
    if not isinstance(packet, Mapping) or packet.get("schema") != operation_schema(
        "structural_locality"
    ):
        raise ValueError("expected a public structural-locality packet")
    view = LocalityEvidence(
        target=_identity(packet, "target"),
        target_symbol_id=_identity(packet, "target_symbol_id"),
        nodes=_records(packet, "nodes"),
        edges=_records(packet, "edges"),
        unresolved_calls=_records(packet, "unresolved_calls"),
        external_or_unindexed_calls=_records(packet, "external_or_unindexed_calls"),
        source_identity=_identity(packet, "source_identity"),
        repository_identity=_identity(packet, "repository_identity"),
        measurement_configuration_identity=_identity(
            packet, "measurement_configuration_identity"
        ),
        evidence_identity=_identity(packet, "evidence_identity"),
        freshness=deepcopy(_object(packet.get("freshness"), "freshness")),
        bounds=deepcopy(_object(packet.get("bounds"), "bounds")),
    )
    _validate_nodes(view)
    return view
