"""Public, detached views of source-qualified navigation target measurements.

The canonical source observer is CodeMap.structure.navigation_profile (or its
CLI/MCP counterpart). This adapter does no repository I/O and cannot establish
that an old or caller-supplied packet remains fresh.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from copy import deepcopy
from dataclasses import dataclass, field

from .codemap.navigation_profile import navigation_selection
from .codemap.structural_locality_model import locality_target_parts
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


def _delivered(rows: list[dict[str, object]], prefix: str) -> tuple[str, ...]:
    targets = []
    for row in rows:
        target = _identity(row, "target")
        _identity(row, "source_identity")
        path, qualname = locality_target_parts(target)
        if target != f"{path}::{qualname}":
            raise ValueError("navigation target is not canonical")
        if prefix and path != prefix and not path.startswith(prefix + "/"):
            raise ValueError("navigation target outside selection")
        targets.append(target)
    if len(set(targets)) != len(targets):
        raise ValueError("duplicate navigation target")
    return tuple(targets)


def _validate_request(
    selection: Mapping[str, object],
    rows: list[dict[str, object]],
    *,
    path: str | None,
    targets: Sequence[str] | None,
    limit: int | None,
) -> None:
    """Compare supplied selectors and check the producer's selection accounting."""
    eligible = selection.get("eligible_count")
    bound = selection.get("limit")
    if type(eligible) is not int or type(bound) is not int:
        raise ValueError("invalid navigation counts")
    if targets is None:
        # A caller may bind only the path or only the limit. Still check the
        # remaining packet fields against the same automatic selection rules.
        path = _identity(selection, "path") if path is None else path
        limit = bound if limit is None else limit
    request = navigation_selection(targets, path, limit)
    delivered = _delivered(rows, request.prefix)
    if request.targets and (request.targets != delivered or eligible != len(delivered)):
        raise ValueError("navigation targets differ from the requested symbols")
    if len(rows) != min(eligible, request.limit):
        raise ValueError("navigation selection differs from the delivered rows")
    for key, expected in request.record(eligible, len(rows)).items():
        if (
            key not in selection
            or type(selection[key]) is not type(expected)
            or selection[key] != expected
        ):
            raise ValueError("navigation selection differs from the request")


def navigation_target_evidence(
    packet: Mapping[str, object],
    *,
    path: str | None = None,
    targets: Sequence[str] | None = None,
    limit: int | None = None,
) -> NavigationTargetEvidence:
    """Project public navigation target facts without re-running CodeMap.

    The returned freshness field is a copy of the original observation; it is
    not a new verification or authority to reuse these facts after source edits.
    When ``path``, ``targets``, or ``limit`` are supplied, the packet's
    selection is additionally bound to that request and its accounting is
    checked against the delivered rows.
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
    rows = [deepcopy(_object(row, "target")) for row in raw_targets]
    selection = deepcopy(_object(packet.get("selection"), "selection"))
    if path is not None or targets is not None or limit is not None:
        _validate_request(selection, rows, path=path, targets=targets, limit=limit)
    return NavigationTargetEvidence(
        targets=tuple(rows),
        summary=deepcopy(_object(packet.get("summary"), "summary")),
        coverage=deepcopy(_object(packet.get("coverage"), "coverage")),
        selection=selection,
        freshness=deepcopy(_object(packet.get("freshness"), "freshness")),
        bounds=deepcopy(_object(packet.get("bounds", {}), "bounds")),
        repository_identity=_identity(packet, "repository_identity"),
        measurement_configuration_identity=_identity(
            packet, "measurement_configuration_identity"
        ),
        evidence_identity=_identity(packet, "evidence_identity"),
        negative_evidence_admissible=False,
    )
