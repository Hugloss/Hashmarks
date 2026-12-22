"""Public reuse of disclosed overlap evidence without another repository read."""

from __future__ import annotations

from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

import pytest
from contract_assertions import assert_array, assert_object, assert_records, assert_text
from test_navigation_overlap_preview import _settings
from test_structural_locality import _codemap, _write

from hashmarks import (
    OVERLAP_EVIDENCE_FAMILIES,
    NavigationOverlapEvidencePage,
    overlap_evidence_page,
    overlap_evidence_pages,
)
from hashmarks.codemap import navigation_overlap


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


def test_detached_pages_retain_partial_sample_and_requested_family(
    tmp_path: Path,
) -> None:
    settings = "".join(f"OPTION_{n} = {n}\n" for n in range(9))
    for n in range(7):
        _write(tmp_path, f"source{n}.py", settings + "def publish(): pass\n")
    with _codemap(tmp_path) as cm:

        def page(cursor: str | None = None) -> dict[str, object]:
            return cm.structure.navigation_profile(
                overlap=True, overlap_file_limit=6, overlap_cursor=cursor
            )

        first = overlap_evidence_page(page(), "python_defaults")
        assert first.continuation is None
        following = overlap_evidence_page(
            page(assert_text(first.next_group_cursor)), first.family
        )
        assert following.continuation == {"family": first.family, "group_offset": 8}
        last = page(assert_text(following.site_cursor(0)))

    expected = {"family": first.family, "group_offset": 8, "site_offset": 4}
    pages = {view.family: view for view in overlap_evidence_pages(last)}
    defaults = pages[first.family]
    symbols = pages["symbol_names"]
    assert len(assert_records(defaults.groups[0]["sites"])) == 2
    assert defaults.site_cursor(0) is None
    assert symbols.observed_groups == 1 and not symbols.groups
    assert all(view.continuation == expected for view in pages.values())
    assert defaults.bounds == first.bounds
    assert defaults.sample == first.sample
    assert defaults.sample == {
        "scope": "scoped-files",
        "files_observed": 6,
        "files_skipped": 0,
        "skip_reasons": {},
        "first_skipped_path": None,
        "scanned_path_range": ["source0.py", "source5.py"],
        "files_eligible": 7,
        "files_unscanned": 1,
        "first_unscanned_path": "source6.py",
        "more_files": True,
        "body_limit_count": 0,
        "body_shape_exclusions": {"trivial": 6},
        "invalid_symbol_span_count": 0,
    }
    assert_object(defaults.continuation)["site_offset"] = 0
    assert_array(defaults.sample["scanned_path_range"]).clear()
    assert_object(defaults.sample["body_shape_exclusions"]).clear()
    assert symbols.continuation == expected
    assert symbols.sample == first.sample
    assert overlap_evidence_page(last, symbols.family) == symbols


def test_sample_preserves_only_disclosed_qualifications(tmp_path: Path) -> None:
    _settings(tmp_path)
    with _codemap(tmp_path) as cm, patch.object(navigation_overlap, "_MAX_BYTES", 0):
        packet = cm.structure.navigation_profile(overlap=True, overlap_file_limit=1)
    overlap = assert_object(packet["overlap"])
    del overlap["invalid_symbol_span_count"]
    overlap["unrelated_metadata"] = "unused"
    view = overlap_evidence_page(packet, "python_defaults")
    assert not view.groups and view.sample["more_files"] is True
    assert view.sample["files_observed"] == 0 and view.sample["files_skipped"] == 1
    assert view.sample["skip_reasons"] == {"source-size-bound": 1}
    assert view.sample["first_skipped_path"] == "src/settings_0.py"
    assert view.negative_evidence_admissible is False
    assert "invalid_symbol_span_count" not in view.sample
    assert "unrelated_metadata" not in view.sample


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
    assert_object(bad["bounds"])["overlap_continuation"] = "invalid"
    with pytest.raises(ValueError, match="overlap continuation"):
        overlap_evidence_page(bad, "python_defaults")
    bad = deepcopy(packet)
    overlap = assert_object(bad["overlap"])
    overlap["cursor_prefix"] = None
    with pytest.raises(ValueError, match="missing cursor prefix"):
        overlap_evidence_page(bad, "python_defaults")
