"""Public, detached views of source-qualified navigation target measurements.

The canonical source observer is CodeMap.structure.navigation_profile (or its
CLI/MCP counterpart). This adapter does no repository I/O and cannot establish
that an old or caller-supplied packet remains fresh.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from copy import deepcopy
from dataclasses import dataclass, field

from .operation_contract import operation_schema
from .paths import normalize_relative_path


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


def _is_canonical(value: str, *, allow_root: bool) -> bool:
    try:
        normalized = normalize_relative_path(value, allow_root=allow_root)
    except ValueError:
        return False
    return normalized == value or (value == "." and normalized == "")


def _target_path(target: object) -> str:
    if not isinstance(target, str):
        raise ValueError("navigation targets require exact path::qualname locators")
    path, separator, qualname = target.partition("::")
    if not separator or not qualname or "\x00" in qualname:
        raise ValueError("navigation targets require exact path::qualname locators")
    if (
        path != path.strip()
        or qualname != qualname.strip()
        or not _is_canonical(path, allow_root=False)
    ):
        raise ValueError("navigation targets require exact path::qualname locators")
    return path


def _counts(selection: Mapping[str, object]) -> tuple[int, int, int]:
    eligible, selected, omitted = (
        selection.get("eligible_count"),
        selection.get("selected_count"),
        selection.get("omitted_count"),
    )
    if (
        type(eligible) is not int
        or type(selected) is not int
        or type(omitted) is not int
    ):
        raise ValueError("navigation selection accounting is missing or malformed")
    return eligible, selected, omitted


def _validate_explicit(
    selection: Mapping[str, object],
    rows: list[dict[str, object]],
    targets: Sequence[str],
) -> None:
    delivered = [row.get("target") for row in rows]
    if selection.get("basis") != "explicit" or delivered != list(targets):
        raise ValueError("navigation targets differ from the requested symbols")
    eligible, selected, omitted = _counts(selection)
    if (
        eligible != len(targets)
        or selected != len(rows)
        or omitted != eligible - selected
    ):
        raise ValueError("navigation selection accounting differs from the request")


def _validate_path_scope(
    selection: Mapping[str, object], rows: list[dict[str, object]], path: str
) -> None:
    if not _is_canonical(path, allow_root=True):
        raise ValueError("navigation path must be a contained canonical path")
    if selection.get("basis") != "longest-indexed-callables" or selection.get(
        "path"
    ) != (path or "."):
        raise ValueError("navigation selection differs from the requested scope")
    for row in rows:
        target_path = _target_path(row.get("target"))
        if (
            path != "."
            and target_path != path
            and not target_path.startswith(path + "/")
        ):
            raise ValueError("navigation target differs from the requested scope")


def _validate_limit(
    selection: Mapping[str, object], rows: list[dict[str, object]], limit: int
) -> None:
    eligible, selected, _ = _counts(selection)
    if type(limit) is not int or selection.get("limit") != limit or len(rows) > limit:
        raise ValueError("navigation selection differs from the requested limit")
    if selected != min(limit, eligible):
        raise ValueError("navigation selection accounting differs from the request")


def _validate_rows(rows: list[dict[str, object]]) -> None:
    for row in rows:
        if (
            not isinstance(row.get("source_identity"), str)
            or not row["source_identity"]
        ):
            raise ValueError("navigation target is missing its source binding")
    delivered = [row.get("target") for row in rows]
    if len(set(delivered)) != len(delivered):
        raise ValueError("navigation targets must be distinct")


def _validate_accounting(
    selection: Mapping[str, object], rows: list[dict[str, object]]
) -> None:
    eligible, selected, omitted = _counts(selection)
    if eligible < len(rows) or selected != len(rows) or omitted != eligible - selected:
        raise ValueError(
            "navigation selection accounting differs from the delivered targets"
        )


def _validate_request(
    packet: Mapping[str, object],
    rows: list[dict[str, object]],
    *,
    path: str | None,
    targets: Sequence[str] | None,
    limit: int | None,
) -> None:
    """Bind a packet to the request that supposedly produced it.

    Validation applies per supplied parameter: explicit targets require an
    exact, ordered delivery with matching selection accounting; a path
    requires the automatic basis and prefix containment; a limit requires
    the selection to match it. Nothing here re-runs CodeMap or strengthens
    freshness.
    """
    if targets is not None and (path is not None or limit is not None):
        raise ValueError(
            "exact navigation targets cannot be combined with path or limit"
        )
    selection = packet.get("selection")
    if not isinstance(selection, Mapping):
        raise ValueError("navigation selection is missing")
    _validate_rows(rows)
    if targets is not None:
        _validate_explicit(selection, rows, targets)
        return
    if path is not None:
        _validate_path_scope(selection, rows, path)
    _validate_accounting(selection, rows)
    if limit is not None:
        _validate_limit(selection, rows, limit)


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
    if path is not None or targets is not None or limit is not None:
        _validate_request(packet, rows, path=path, targets=targets, limit=limit)
    return NavigationTargetEvidence(
        targets=tuple(rows),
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
