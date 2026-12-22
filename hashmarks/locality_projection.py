"""Public, detached view of a structural-locality packet.

The canonical source observer is ``CodeMap.structure.locality`` (or its
CLI/MCP counterpart). This adapter does no repository I/O and cannot
establish that an old or caller-supplied packet remains fresh.
"""

from __future__ import annotations

from collections.abc import Mapping
from copy import deepcopy
from dataclasses import dataclass, field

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
    bounds: dict[str, object] = field(default_factory=dict)

    def target_node(self) -> dict[str, object] | None:
        """Return a detached copy of the measured target node, if present."""
        return next(
            (
                deepcopy(node)
                for node in self.nodes
                if node.get("symbol_id") == self.target_symbol_id
            ),
            None,
        )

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
    raw_nodes = packet.get("nodes")
    if not isinstance(raw_nodes, list):
        raise ValueError("locality nodes must be a list")
    raw_edges = packet.get("edges", [])
    if not isinstance(raw_edges, list):
        raise ValueError("locality edges must be a list")
    target = packet.get("target")
    if not isinstance(target, str) or not target:
        raise ValueError("locality packet lacks target")
    return LocalityEvidence(
        target=target,
        target_symbol_id=_identity(packet, "target_symbol_id"),
        nodes=tuple(deepcopy(_object(node, "node")) for node in raw_nodes),
        edges=tuple(deepcopy(_object(edge, "edge")) for edge in raw_edges),
        source_identity=_identity(packet, "source_identity"),
        repository_identity=_identity(packet, "repository_identity"),
        measurement_configuration_identity=_identity(
            packet, "measurement_configuration_identity"
        ),
        evidence_identity=_identity(packet, "evidence_identity"),
        freshness=deepcopy(_object(packet.get("freshness"), "freshness")),
        bounds=deepcopy(_object(packet.get("bounds", {}), "bounds")),
    )
