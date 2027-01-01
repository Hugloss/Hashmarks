"""Presentation of the native bounded structural locality projections."""

from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .evidence_presentation import _Projection


def project_bounded_locality(
    projection: _Projection,
    packet: Mapping[str, object],
    ref: tuple[object, ...],
    context: Mapping[str, object],
) -> None:
    for key, family in (
        ("definition", "source"),
        ("direct_calls", "relationship"),
        ("exact_callers", "relationship"),
        ("unresolved_caller_candidates", "relationship"),
        ("possible_references", "retrieval_evidence"),
        ("related_tests", "verification"),
    ):
        projection.field(packet, key, family, ref, context, shape="record")


def project_caller_witnesses(
    projection: _Projection,
    packet: Mapping[str, object],
    ref: tuple[object, ...],
    context: Mapping[str, object],
) -> None:
    for key in (
        "exact_callers",
        "unresolved_caller_candidates",
        "possible_call_references",
    ):
        projection.field(packet, key, "relationship", ref, context, shape="records")
    for key in ("string_literal_mentions", "other_name_mentions"):
        projection.field(
            packet, key, "retrieval_evidence", ref, context, shape="records"
        )
    projection.field(
        packet, "member_revisions", "source", ref, context, shape="records"
    )
    projection.field(
        packet, "related_tests", "verification", ref, context, shape="record"
    )
    projection.field(
        packet, "source_member_blocks", "source", ref, context, shape="records"
    )
