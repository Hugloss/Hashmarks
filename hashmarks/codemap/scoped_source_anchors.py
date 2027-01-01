"""Bounded explicit line-anchor projection over canonical member observations."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import TYPE_CHECKING, cast

from hashmarks.freshness import freshness_state
from hashmarks.operation_contract import operation_schema, validate_operation_response
from hashmarks.paths import normalize_relative_path

from .repository_observation import evidence_identity

if TYPE_CHECKING:
    from .repository_source import RepositorySource

MAX_SCOPED_ANCHORS = 8
_MAX_MEMBER_BYTES = 1_048_576
_MAX_TOTAL_BYTES = 4_194_304


def validated_scoped_anchors(requested: object) -> dict[str, list[int]]:
    """One explicit, normalized path per group and at most eight distinct lines."""
    if (
        not isinstance(requested, Mapping)
        or not 1 <= len(requested) <= MAX_SCOPED_ANCHORS
    ):
        raise ValueError("anchors must map 1 to 8 explicit members to positive lines")
    normalized: dict[str, list[int]] = {}
    total = 0
    for raw_path, lines in requested.items():
        if not isinstance(raw_path, str):
            raise ValueError("anchor paths must be strings")
        path = normalize_relative_path(raw_path, allow_root=False)
        if path in normalized:
            raise ValueError("anchor member paths must be distinct")
        if (
            not isinstance(lines, (list, tuple))
            or not 1 <= len(lines) <= MAX_SCOPED_ANCHORS
            or any(type(line) is not int or line < 1 for line in lines)
            or len(set(lines)) != len(lines)
        ):
            raise ValueError("anchor lines must be distinct positive integers")
        normalized[path] = sorted(lines)
        total += len(lines)
    if total > MAX_SCOPED_ANCHORS:
        raise ValueError("at most 8 explicit lines may be requested across members")
    return dict(sorted(normalized.items()))


def _member_anchors(
    packet: Mapping[str, object], requested: list[int]
) -> dict[str, object]:
    """The enclosing member supplies path/revision for observed line rows."""
    member = cast("dict[str, object]", packet["member"])
    anchors = cast("list[dict[str, object]]", packet["line_anchors"])
    return {
        "member": member,
        "requested_lines": requested,
        "availability": packet["availability"],
        "line_coverage": packet["line_coverage"],
        "line_anchors": [
            {
                key: value
                for key, value in row.items()
                if key not in {"path", "member_revision"}
            }
            for row in anchors
        ],
        "freshness": packet["freshness"],
        "generation": packet["generation"],
        "identity_generation": packet["identity_generation"],
        **({"reason": packet["reason"]} if packet.get("reason") else {}),
        **(
            {"member_observation_identity": packet["observation_identity"]}
            if packet.get("observation_identity")
            else {}
        ),
    }


def _unavailable_anchors(path: str, requested: list[int]) -> dict[str, object]:
    return {
        "member": {
            "path": path,
            "state": "unknown",
            "reason": "scope-byte-budget-exhausted",
        },
        "requested_lines": requested,
        "availability": "unavailable",
        "line_coverage": "unknown",
        "line_anchors": [],
        "freshness": "unknown",
    }


class ScopedSourceAnchorsMixin:
    """Compose existing source observations; no new source/cache/identity owner."""

    def scoped_anchors(
        self,
        requested: Mapping[str, Sequence[int]],
        *,
        max_total_bytes: int = _MAX_TOTAL_BYTES,
        max_member_bytes: int = _MAX_MEMBER_BYTES,
    ) -> dict[str, object]:
        if TYPE_CHECKING:
            self = cast("RepositorySource", self)
        selected = validated_scoped_anchors(requested)
        if (
            type(max_total_bytes) is not int
            or type(max_member_bytes) is not int
            or not 1 <= max_total_bytes <= 8_388_608
            or not 1 <= max_member_bytes <= 8_388_608
        ):
            raise ValueError("source anchor byte bounds are outside supported limits")
        start_generation = self.store.generation()
        consumed = 0
        groups: list[dict[str, object]] = []
        for path, lines in selected.items():
            remaining = max_total_bytes - consumed
            if remaining < 1:
                groups.append(_unavailable_anchors(path, lines))
                continue
            packet = self.observe(
                path,
                lines=lines,
                anchor_context_lines=1,
                max_bytes=min(remaining, max_member_bytes),
            )
            shape = packet.get("source_shape")
            if isinstance(shape, Mapping):
                consumed += cast("int", shape["bytes"])
            groups.append(_member_anchors(packet, lines))
        generation, identity_generation, stale = self.reads.generation_status()
        coherent = generation == start_generation and all(
            group.get("generation") == start_generation
            and group.get("identity_generation") == identity_generation
            for group in groups
            if "generation" in group
        )
        return _scoped_anchor_result(
            groups,
            status=(generation, identity_generation, stale),
            coherent=coherent,
            consumed=consumed,
            limits={
                "requested_lines": MAX_SCOPED_ANCHORS,
                "anchor_context_lines": 1,
                "max_total_bytes": max_total_bytes,
                "max_member_bytes": max_member_bytes,
            },
        )


def _share_member_qualifiers(
    groups: list[dict[str, object]],
) -> dict[str, object]:
    """Factor only identical, present qualifiers; never strengthen a member."""
    if len(groups) < 2:
        return {}
    fields = (
        "availability",
        "line_coverage",
        "freshness",
        "generation",
        "identity_generation",
    )
    common = {
        field: groups[0][field]
        for field in fields
        if field in groups[0]
        and all(field in group and group[field] == groups[0][field] for group in groups)
    }
    for group in groups:
        for field in common:
            del group[field]
    return common


def _scoped_anchor_result(
    groups: list[dict[str, object]],
    *,
    status: tuple[int, int | None, bool | None],
    coherent: bool,
    consumed: int,
    limits: dict[str, int],
) -> dict[str, object]:
    source_complete = coherent and all(
        group["availability"] == "observed" for group in groups
    )
    lines_complete = source_complete and all(
        group["line_coverage"] == "complete" for group in groups
    )
    generation, identity_generation, stale = status
    states = {group["freshness"] for group in groups} | {freshness_state(stale)}
    freshness = (
        "stale"
        if not coherent or "stale" in states
        else ("current" if source_complete and states == {"current"} else "unknown")
    )
    common = _share_member_qualifiers(groups)
    result: dict[str, object] = {
        "schema": operation_schema("source_observation", "anchors"),
        "observation_scope": "explicit-member-and-physical-line-set-only",
        "generation": generation,
        "identity_generation": identity_generation,
        "freshness": freshness,
        "source_coverage": "complete" if source_complete else "unknown",
        "line_coverage": "complete" if lines_complete else "unknown",
        "member_observations": groups,
        **({"shared_member_qualifiers": common} if common else {}),
        "observed_source_bytes": consumed,
        "limits": limits,
        "anchor_binding": "observed rows inherit path and revision from containing member",
        "omitted_member_packet_fields": [
            "source_shape",
            "content",
            "literal_occurrence_fields",
        ],
        "negative_evidence": "not-admissible",
        "authority": "repository-evidence-only",
        "execution_effect": "none",
    }
    result["observation_identity"] = evidence_identity(
        operation_schema("source_observation", "anchors"), result
    )
    return validate_operation_response("source_observation", result, mode="anchors")
