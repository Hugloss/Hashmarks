"""Public reuse of disclosed overlap evidence without another repository read."""

from __future__ import annotations

from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

import pytest
from contract_assertions import assert_object, assert_records, assert_text
from test_navigation_overlap_preview import _settings
from test_structural_locality import _codemap, _write

from hashmarks import (
    OVERLAP_EVIDENCE_FAMILIES,
    NavigationOverlapEvidencePage,
    overlap_evidence_page,
    overlap_evidence_pages,
)


def test_all_families_use_public_api_without_source_observation(tmp_path: Path) -> None:
    _settings(tmp_path)
    with _codemap(tmp_path) as cm:
        packet = cm.structure.navigation_profile(path="src", overlap=True)
        with (
            patch.object(cm.index, "sync", wraps=cm.index.sync) as sync,
            patch.object(cm.source, "member", wraps=cm.source.member) as member,
        ):
            pages = overlap_evidence_pages(packet)
            defaults = overlap_evidence_page(packet, "python_defaults")
        sync.assert_not_called()
        member.assert_not_called()

    assert tuple(page.family for page in pages) == OVERLAP_EVIDENCE_FAMILIES
    assert all(isinstance(page, NavigationOverlapEvidencePage) for page in pages)
    assert defaults.observed_groups == 54
    assert len(defaults.groups) == 8
    assert defaults.repository_identity == packet["repository_identity"]
    assert (
        defaults.measurement_configuration_identity
        == packet["measurement_configuration_identity"]
    )
    assert defaults.evidence_identity == packet["evidence_identity"]
    assert defaults.negative_evidence_admissible is False
    assert defaults.freshness == packet["freshness"]
    assert defaults.next_group_cursor == assert_text(
        assert_object(packet["overlap"])["cursor_prefix"]
    ) + assert_text(
        assert_object(assert_object(packet["overlap"])["python_defaults"])[
            "next_cursor"
        ]
    )


def test_public_evidence_mutation_cannot_poison_packet_or_other_views(
    tmp_path: Path,
) -> None:
    _settings(tmp_path)
    with _codemap(tmp_path) as cm:
        packet = cm.structure.navigation_profile(path="src", overlap=True)
        view = overlap_evidence_page(packet, "python_defaults")
        original_key = view.groups[0]["key"]
        view.groups[0]["key"] = "mutated"
        view.bounds["files"] = -1
        view.freshness["state"] = "mutated"
        records = view.group_records()
        records[0]["key"] = "also-mutated"
        second = overlap_evidence_page(packet, "python_defaults")

    assert second.groups[0]["key"] == original_key
    assert second.bounds["files"] == 256
    assert second.freshness["state"] != "mutated"


def test_public_evidence_returns_full_site_cursor(tmp_path: Path) -> None:
    for n in range(10):
        _write(tmp_path, f"src/settings_{n}.py", "TIMEOUT = 2\n")
    with _codemap(tmp_path) as cm:
        first = cm.structure.navigation_profile(path="src", overlap=True)
        view = overlap_evidence_page(first, "python_defaults")
        assert view.observed_groups == 1
        assert len(view.groups) == 1
        assert view.next_group_cursor is None
        cursor = view.site_cursor(0)
        assert cursor is not None
        assert view.site_cursor(1) is None
        with pytest.raises(ValueError, match="group_index"):
            view.site_cursor(-1)
        continued = cm.structure.navigation_profile(
            path="src", overlap=True, overlap_cursor=cursor
        )
        next_view = overlap_evidence_page(continued, "python_defaults")
        assert len(next_view.groups) == 1
        assert next_view.groups[0]["site_count"] == 10
        assert len(assert_records(next_view.groups[0]["sites"])) == 4


def test_public_adapter_rejects_bad_or_unqualified_packets(tmp_path: Path) -> None:
    _settings(tmp_path)
    with _codemap(tmp_path) as cm:
        packet = cm.structure.navigation_profile(path="src", overlap=True)
    for changed in (
        {"schema": "fabricated"},
        {"overlap": {}},
        {"negative_evidence_admissible": True},
    ):
        bad = deepcopy(packet)
        bad.update(changed)
        with pytest.raises(ValueError):
            overlap_evidence_page(bad, "python_defaults")
    with pytest.raises(ValueError, match="family"):
        overlap_evidence_page(packet, "unknown-family")
    bad = deepcopy(packet)
    overlap = assert_object(bad["overlap"])
    overlap["cursor_prefix"] = None
    with pytest.raises(ValueError, match="missing cursor prefix"):
        overlap_evidence_page(bad, "python_defaults")
