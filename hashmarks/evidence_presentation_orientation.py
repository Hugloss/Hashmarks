"""Project producer-owned repository orientation and documentation locators."""

from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .evidence_presentation import _Projection


def project_repository_context(
    p: _Projection,
    packet: Mapping[str, object],
    ref: tuple[object, ...],
    ctx: Mapping[str, object],
) -> None:
    for key, family, shape in (
        ("areas", "repository_structure", "records"),
        ("projects", "repository_structure", "records"),
        ("project_edges", "relationship", "records"),
        ("frequent_dependency_targets", "relationship", "records"),
        ("instruction_files", "repository_structure", "values"),
        ("repository_map_candidates", "repository_structure", "values"),
        ("declared_check_candidates", "repository_structure", "records"),
        ("orientation_path_omissions", "qualification", "record"),
        ("documentation_toc", "repository_structure", "record"),
        ("stats", "evidence_measurement", "record"),
    ):
        p.field(packet, key, family, ref, ctx, assertion="observed_fact", shape=shape)
    for key in ("orientation_scope", "frequent_dependency_targets_basis"):
        if key in packet:
            p.add("qualification", key, packet[key], (*ref, key), ctx)
