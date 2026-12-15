"""Overlap keeps valid observations without publishing invalid symbol locations."""

from __future__ import annotations

from dataclasses import dataclass, replace
from pathlib import Path

import pytest
from contract_assertions import assert_number, assert_object, assert_records

from hashmarks import CodeMap
from hashmarks.codemap.model import ParsedArtifact
from hashmarks.codemap.providers import ProviderStatus
from hashmarks.navigation_table import navigation_table

_SOURCE = (
    "TIMEOUT = 1\n\n"
    "def load_invoice(limit=1):\n    value = limit\n    return value\n\n"
    "def entry():\n    return 1\n"
)


@dataclass
class SpanProvider:
    span: tuple[int | float, int | float]

    def signature(self, language: str) -> str:
        return f"overlap-span-fixture:{self.span}"

    def status(self) -> ProviderStatus:
        return ProviderStatus("overlap-span-fixture", True)

    def enrich(
        self, artifact: ParsedArtifact, source: str | bytes, language: str
    ) -> ParsedArtifact:
        return replace(
            artifact,
            symbols=tuple(
                replace(row, start_line=self.span[0], end_line=self.span[1])
                if row.name == "load_invoice"
                else row
                for row in artifact.symbols
            ),
        )


def _repository(
    root: Path, provider: SpanProvider, *, count: int
) -> tuple[CodeMap, list[str]]:
    workspace = root / "repo"
    targets = []
    for number in range(count):
        path = f"dir{number}/settings.py"
        target = workspace / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(_SOURCE)
        targets.append(path + "::entry")
    return (
        CodeMap(
            workspace,
            state_dir=root / "state",
            artifact_db=root / "artifacts.sqlite3",
            range_provider=provider,
        ),
        targets,
    )


def _groups(overlap: dict[str, object], family: str) -> list[dict[str, object]]:
    return assert_records(assert_object(overlap[family])["groups"])


@pytest.mark.parametrize("span", [(0, 5), (3, 1), (3.5, 5.5), (3, 99)])
def test_invalid_symbol_spans_do_not_remove_valid_source_observations(
    tmp_path: Path, span: tuple[int | float, int | float]
) -> None:
    repository, targets = _repository(tmp_path, SpanProvider(span), count=2)
    with repository as cm:
        packet = cm.structure.navigation_profile(targets, overlap=True)
    overlap = assert_object(packet["overlap"])
    groups = _groups(overlap, "symbol_names")
    assert [group["shared_terms"] for group in groups] == ["entry"]
    (symbols,) = groups
    assert symbols["shared_terms"] == "entry"
    assert [site["line"] for site in assert_records(symbols["sites"])] == [7, 7]
    assert overlap["invalid_symbol_span_count"] == 2
    assert overlap["files_observed"] == 2
    assert overlap["files_skipped"] == 0
    assert overlap["skip_reasons"] == {}
    table = navigation_table(packet)
    assert "Overlap in 2 files, 0 skipped" in table
    assert "2 indexed symbol locations excluded due to invalid line ranges." in table
    assert len(_groups(overlap, "file_names")) == 1
    (body,) = _groups(overlap, "python_bodies")
    assert [site["line"] for site in assert_records(body["sites"])] == [3, 3]
    assert {group["key"] for group in _groups(overlap, "python_defaults")} == {
        "limit",
        "timeout",
    }
    assert overlap["negative_evidence_admissible"] is False


def test_table_distinguishes_one_excluded_location_from_zero_or_missing(
    tmp_path: Path,
) -> None:
    repository, targets = _repository(tmp_path, SpanProvider((0, 5)), count=1)
    with repository as cm:
        packet = cm.structure.navigation_profile(targets, overlap=True)
    assert (
        "1 indexed symbol location excluded due to an invalid line range."
        in navigation_table(packet)
    )

    overlap = assert_object(packet["overlap"])
    overlap["invalid_symbol_span_count"] = 0
    table = navigation_table(packet)
    assert "indexed symbol location" not in table
    del overlap["invalid_symbol_span_count"]
    assert navigation_table(packet) == table


def test_symbol_site_pages_keep_invalid_span_accounting_and_qualified_locations(
    tmp_path: Path,
) -> None:
    provider = SpanProvider((0, 5))
    repository, targets = _repository(tmp_path, provider, count=6)
    with repository as cm:
        first = cm.structure.navigation_profile(targets, overlap=True)
        overlap = assert_object(first["overlap"])
        groups = _groups(overlap, "symbol_names")
        assert [group["shared_terms"] for group in groups] == ["entry"]
        (group,) = groups
        assert group["shared_terms"] == "entry"
        assert group["site_count"] == 6
        assert len(assert_records(group["sites"])) == 4
        cursor = str(overlap["cursor_prefix"]) + str(group["next_sites_cursor"])
        following = cm.structure.navigation_profile(
            targets, overlap=True, overlap_cursor=cursor
        )
        next_overlap = assert_object(following["overlap"])
        (next_group,) = _groups(next_overlap, "symbol_names")
        assert next_group["shared_terms"] == "entry"
        assert next_group["site_count"] == 6
        sites = assert_records(group["sites"]) + assert_records(next_group["sites"])
        assert [site["path"] for site in sites] == [
            f"dir{number}/settings.py" for number in range(6)
        ]
        assert all(site["name"] == "entry" and site["line"] == 7 for site in sites)
        for packet in (first, following):
            page = assert_object(packet["overlap"])
            assert page["invalid_symbol_span_count"] == 6
            assert page["files_observed"] == 6
            assert page["files_skipped"] == 0
            assert "6 indexed symbol locations excluded" in navigation_table(packet)
        for family in ("file_names", "python_bodies", "python_defaults"):
            assert (
                assert_number(assert_object(next_overlap[family])["observed_groups"])
                > 0
            )
            assert _groups(next_overlap, family) == []

        # A newly qualified provider span changes the observation, not its source.
        provider.span = (3, 5)
        with pytest.raises(ValueError, match="no longer matches"):
            cm.structure.navigation_profile(
                targets, overlap=True, overlap_cursor=cursor
            )
        fresh = assert_object(
            cm.structure.navigation_profile(targets, overlap=True)["overlap"]
        )
        assert fresh["invalid_symbol_span_count"] == 0
        assert {group["shared_terms"] for group in _groups(fresh, "symbol_names")} == {
            "entry",
            "invoice load",
        }
