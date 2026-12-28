from __future__ import annotations

from collections import Counter
from collections.abc import Mapping
from typing import TYPE_CHECKING

from ..qualification_units import _qualification_snapshot

if TYPE_CHECKING:
    from pathlib import Path

ECONOMICS_SCHEMA = "hashmarks.qualification-classification-economics.v1"


def _classification_changes(
    rows: list[dict[str, object]],
    previous: Mapping[str, object] | None,
) -> list[str]:
    if previous is None:
        return []
    classifications = previous.get("classifications", [])
    if not isinstance(classifications, list):
        raise ValueError("previous classifications must be an array")
    before = {
        str(row["nodeid"]): str(row["kind"])
        for row in classifications
        if isinstance(row, Mapping)
    }
    after = {str(row["nodeid"]): str(row["kind"]) for row in rows}
    return sorted(
        nodeid
        for nodeid in set(before) | set(after)
        if before.get(nodeid) != after.get(nodeid)
    )


def _distribution(
    units: tuple[dict[str, object], ...],
) -> tuple[dict[str, int], int, list[str]]:
    granularities = Counter(str(unit["preferred_granularity"]) for unit in units)
    members: list[str] = []
    singleton_units = 0
    for unit in units:
        nodeids = unit["nodeids"]
        assert isinstance(nodeids, list)
        members.extend(nodeids)
        singleton_units += int(len(nodeids) == 1)
    return dict(sorted(granularities.items())), singleton_units, members


def qualification_classification_economics(
    root: Path,
    *,
    previous_classification: Mapping[str, object] | None = None,
) -> dict[str, object]:
    """Report repository-intelligence classification economics without executing tests."""
    classification, units = _qualification_snapshot(root)
    rows = classification["classifications"]
    assert isinstance(rows, list)
    counts = Counter(str(row["kind"]) for row in rows)
    granularities, singleton_units, members = _distribution(units)
    changed = _classification_changes(rows, previous_classification)
    total = len(rows)
    correctness = counts["release-correctness"]
    return {
        "schema": ECONOMICS_SCHEMA,
        "repository_identity": classification["repository_identity"],
        "classification_identity": classification["classification_identity"],
        "classification_policy_identity": classification["policy_identity"],
        "total_verification_membership": total,
        "release_correctness_members": correctness,
        "process_sensitive_members": counts["process-sensitive"],
        "empirical_benchmark_members": counts["empirical-benchmark"],
        "owner_unit_count": len(units),
        "singleton_unit_count": singleton_units,
        "preferred_granularity_distribution": granularities,
        "baseline_all_ordinary_correctness_members": total,
        "classified_ordinary_correctness_members": correctness,
        "ordinary_correctness_members_avoided": total - correctness,
        "exact_total_membership_preserved": sorted(members)
        == sorted(row["nodeid"] for row in rows),
        "classification_changes": changed,
        "classification_change_count": len(changed),
        "classification_repository_identity": classification["repository_identity"],
        "previous_classification_repository_identity": (
            previous_classification.get("repository_identity")
            if previous_classification is not None
            else None
        ),
        "authority": "repository-intelligence-economics-only",
        "execution_layout": "external",
    }
