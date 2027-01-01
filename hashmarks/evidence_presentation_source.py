"""Presentation of existing source observations and explicit line receipts."""

from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING

from hashmarks.operation_contract import operation_schema

if TYPE_CHECKING:
    from .evidence_presentation import _Projection


def explicit_source_line_packet(packet: Mapping[str, object]) -> bool:
    return packet.get("schema") == operation_schema(
        "source_observation", "anchors"
    ) or (
        packet.get("schema") == operation_schema("source_observation", "member")
        and bool(packet.get("requested_lines"))
    )


def project_source(
    p: _Projection,
    packet: Mapping[str, object],
    ref: tuple[object, ...],
    ctx: Mapping[str, object],
) -> None:
    if packet.get("requested_lines"):
        # Explicit line targets precede separately bounded literal matches.
        p.field(packet, "line_anchors", "source", ref, ctx)
    for key, family in (
        ("occurrences", "source"),
        ("literal_observations", "qualification"),
    ):
        p.field(packet, key, family, ref, ctx)
    if not packet.get("requested_lines"):
        p.field(packet, "line_anchors", "source", ref, ctx)
    for key, family, shape in (
        ("member", "source", "record"),
        ("member_observations", "source", "records"),
        ("shared_member_qualifiers", "qualification", "record"),
        ("source_shape", "evidence_measurement", "record"),
        ("facts", "repository_structure", "records"),
        ("range", "source", "record"),
        ("parser", "qualification", "record"),
    ):
        p.field(packet, key, family, ref, ctx, shape=shape)
