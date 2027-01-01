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
