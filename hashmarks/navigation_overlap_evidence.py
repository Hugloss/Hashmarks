"""Public, offline projections of already observed navigation-overlap evidence.

These functions do not read a repository, refresh a cursor, or qualify source.
They copy only fields already disclosed by the public navigation-profile packet.
The packet's original freshness, bounds and negative-evidence status remain
attached; a caller-supplied packet is not independently authenticated here.
"""

from __future__ import annotations

from collections.abc import Mapping
from copy import deepcopy
from dataclasses import dataclass, field
from typing import cast

from .operation_contract import operation_schema

OVERLAP_EVIDENCE_FAMILIES = (
    "file_names",
    "symbol_names",
    "python_bodies",
    "python_defaults",
    "python_body_shapes",
)

_SAMPLE_FIELDS = (
    "scope",
    "scanned_path_range",
    "files_observed",
    "files_skipped",
    "skip_reasons",
    "first_skipped_path",
    "files_eligible",
    "files_unscanned",
    "first_unscanned_path",
    "more_files",
    "body_limit_count",
    "body_shape_exclusions",
    "invalid_symbol_span_count",
)


@dataclass(frozen=True, slots=True)
class NavigationOverlapEvidencePage:
    """One typed, detached view of an existing public overlap-family page.

    Group records copy disclosed JSON data and imply no semantic equivalence.
    ``sample`` retains the reported file range, omissions and exclusions.
    ``continuation`` identifies the requested family and offsets for this packet,
    including on sibling pages that show only totals. Neither field establishes
    a complete search or current repository freshness.
    """

    family: str
    groups: tuple[dict[str, object], ...]
    observed_groups: int
    repository_identity: str
    measurement_configuration_identity: str
    evidence_identity: str
    freshness: dict[str, object]
    bounds: dict[str, object]
    negative_evidence_admissible: bool
    next_group_cursor: str | None
    site_cursors: tuple[tuple[int, str], ...]
    sample: dict[str, object] = field(default_factory=dict)
    continuation: dict[str, object] | None = None

    def group_records(self) -> list[dict[str, object]]:
        """Return detached records for consumers that need mutable JSON data."""
        return deepcopy(list(self.groups))

    def site_cursor(self, group_index: int) -> str | None:
        """Return a fully joined cursor for a group with more observed sites."""
        if type(group_index) is not int or group_index < 0:
            raise ValueError("group_index must be a non-negative integer")
        return next(
            (cursor for index, cursor in self.site_cursors if index == group_index),
            None,
        )


def _mapping(value: object, name: str) -> Mapping[str, object]:
    if not isinstance(value, Mapping) or not all(isinstance(key, str) for key in value):
        raise ValueError(f"{name} must be a string-keyed object")
    return value


def _identity(packet: Mapping[str, object], key: str) -> str:
    value = packet.get(key)
    if not isinstance(value, str) or not value:
        raise ValueError(f"navigation packet lacks {key}")
    return value


def _qualified_overlap(
    packet: Mapping[str, object], family: str
) -> tuple[Mapping[str, object], Mapping[str, object]]:
    if not isinstance(packet, Mapping) or packet.get("schema") != (
        operation_schema("navigation_profile")
    ):
        raise ValueError("expected a public navigation-profile.v1 packet")
    if family not in OVERLAP_EVIDENCE_FAMILIES:
        raise ValueError("family must be an admitted overlap evidence family")
    overlap = _mapping(packet.get("overlap"), "overlap")
    if (
        packet.get("negative_evidence_admissible") is not False
        or overlap.get("negative_evidence_admissible") is not False
    ):
        raise ValueError("overlap evidence must retain non-negative status")
    return overlap, _mapping(overlap.get(family), family)


def _group_records(page: Mapping[str, object]) -> tuple[dict[str, object], ...]:
    raw_groups = page.get("groups")
    count = page.get("observed_groups")
    if not isinstance(raw_groups, list) or type(count) is not int:
        raise ValueError("overlap family has invalid group fields")
    if count < 0 or len(raw_groups) > count:
        raise ValueError("overlap family has invalid group bounds")
    return tuple(deepcopy(dict(_mapping(value, "group"))) for value in raw_groups)


def _cursor_prefix(overlap: Mapping[str, object]) -> str | None:
    raw_prefix = overlap.get("cursor_prefix")
    if raw_prefix is not None and not isinstance(raw_prefix, str):
        raise ValueError("invalid cursor prefix")
    return raw_prefix


def _group_cursor(page: Mapping[str, object], prefix: str | None) -> str | None:
    suffix = page.get("next_cursor")
    if suffix is not None and not isinstance(suffix, str):
        raise ValueError("invalid group cursor")
    if isinstance(suffix, str) and prefix is None:
        raise ValueError("missing cursor prefix for group continuation")
    return prefix + suffix if prefix and suffix else None


def _site_cursors(
    groups: tuple[dict[str, object], ...], prefix: str | None
) -> tuple[tuple[int, str], ...]:
    cursors: list[tuple[int, str]] = []
    for index, group in enumerate(groups):
        more_sites = group.get("next_sites_cursor")
        if more_sites is None:
            continue
        if not isinstance(more_sites, str) or prefix is None:
            raise ValueError("invalid site cursor continuation")
        cursors.append((index, prefix + more_sites))
    return tuple(cursors)


def overlap_evidence_page(
    packet: Mapping[str, object], family: str
) -> NavigationOverlapEvidencePage:
    """Read an existing public overlap page without invoking CodeMap.

    Use `CodeMap.structure.navigation_profile(overlap=True)` or its CLI/MCP
    equivalent to *acquire* the source-qualified evidence. This pure adapter
    exposes reusable, stable Python fields for a consumer that already has the
    packet. Reusing an old packet does not establish that it is still current.
    """
    overlap, page = _qualified_overlap(packet, family)
    groups = _group_records(page)
    prefix = _cursor_prefix(overlap)
    bounds = _mapping(packet.get("bounds", {}), "navigation bounds")
    continuation = bounds.get("overlap_continuation")
    return NavigationOverlapEvidencePage(
        family=family,
        groups=groups,
        observed_groups=cast("int", page["observed_groups"]),
        repository_identity=_identity(packet, "repository_identity"),
        measurement_configuration_identity=_identity(
            packet, "measurement_configuration_identity"
        ),
        evidence_identity=_identity(packet, "evidence_identity"),
        freshness=deepcopy(dict(_mapping(packet.get("freshness"), "freshness"))),
        bounds=deepcopy(dict(_mapping(overlap.get("bounds"), "overlap bounds"))),
        negative_evidence_admissible=False,
        next_group_cursor=_group_cursor(page, prefix),
        site_cursors=_site_cursors(groups, prefix),
        sample=deepcopy(
            {key: overlap[key] for key in _SAMPLE_FIELDS if key in overlap}
        ),
        continuation=(
            deepcopy(dict(_mapping(continuation, "overlap continuation")))
            if continuation is not None
            else None
        ),
    )


def overlap_evidence_pages(
    packet: Mapping[str, object],
) -> tuple[NavigationOverlapEvidencePage, ...]:
    """Project all five admitted family pages without a second source scan."""
    return tuple(
        overlap_evidence_page(packet, name) for name in OVERLAP_EVIDENCE_FAMILIES
    )
