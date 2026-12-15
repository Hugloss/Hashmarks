"""Public, detached views of source-qualified navigation target measurements.

The canonical source observer is CodeMap.structure.navigation_profile (or its
CLI/MCP counterpart). This adapter does no repository I/O and cannot establish
that an old or caller-supplied packet remains fresh.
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
        raise ValueError(f"navigation packet lacks {key}")
    return value


@dataclass(frozen=True, slots=True)
class NavigationTargetEvidence:
    """A detached selection of existing per-target measurements and provenance."""

    targets: tuple[dict[str, object], ...]
    summary: dict[str, object]
    coverage: dict[str, object]
    selection: dict[str, object]
    freshness: dict[str, object]
    repository_identity: str
    measurement_configuration_identity: str
    evidence_identity: str
    negative_evidence_admissible: bool
    bounds: dict[str, object] = field(default_factory=dict)

    def target(self, selector: str) -> dict[str, object] | None:
        """Return a detached already-observed row, never a new source decision."""
        if not isinstance(selector, str) or not selector:
            raise ValueError("selector must be a non-empty path::qualname")
        return next(
            (deepcopy(row) for row in self.targets if row.get("target") == selector),
            None,
        )

    def target_records(self) -> list[dict[str, object]]:
        """Return copies of all available rows for independent consumer use."""
        return deepcopy(list(self.targets))


def navigation_target_evidence(
    packet: Mapping[str, object],
) -> NavigationTargetEvidence:
    """Project public navigation target facts without re-running CodeMap.

    The returned freshness field is a copy of the original observation; it is
    not a new verification or authority to reuse these facts after source edits.
    """
    if not isinstance(packet, Mapping) or packet.get("schema") != operation_schema(
        "navigation_profile"
    ):
        raise ValueError("expected a public navigation-profile packet")
    if packet.get("negative_evidence_admissible") is not False:
        raise ValueError("target evidence must retain non-negative status")
    raw_targets = packet.get("targets")
    if not isinstance(raw_targets, list):
        raise ValueError("navigation target rows must be a list")
    return NavigationTargetEvidence(
        targets=tuple(deepcopy(_object(row, "target")) for row in raw_targets),
        summary=deepcopy(_object(packet.get("summary"), "summary")),
        coverage=deepcopy(_object(packet.get("coverage"), "coverage")),
        selection=deepcopy(_object(packet.get("selection"), "selection")),
        freshness=deepcopy(_object(packet.get("freshness"), "freshness")),
        bounds=deepcopy(_object(packet.get("bounds", {}), "bounds")),
        repository_identity=_identity(packet, "repository_identity"),
        measurement_configuration_identity=_identity(
            packet, "measurement_configuration_identity"
        ),
        evidence_identity=_identity(packet, "evidence_identity"),
        negative_evidence_admissible=False,
    )
