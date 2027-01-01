"""Public exact locators must not be crowded out by fuzzy candidates."""

from __future__ import annotations

from typing import TYPE_CHECKING

from contract_assertions import assert_array, assert_records

from hashmarks.codemap import CodeMap

if TYPE_CHECKING:
    from pathlib import Path

    import pytest


def _fixture(root: Path) -> None:
    (root / "live.py").write_text(
        "def calculate_total(): return 1\n"
        "class Pricing:\n    def total(self): return 1\n"
        "    def total(self): return 2\n"
        "def x(): return 1\n",
        encoding="utf-8",
    )
    (root / "legacy.py").write_text(
        "class Archive:\n    def total(self): return 2\n", encoding="utf-8"
    )
    for number in range(24):
        (root / f"noise_{number:02}.py").write_text(
            f"def calculate_total_extra_{number}(): return {number}\n"
            f"def calculate_missing_hint_{number}(): return {number}\n",
            encoding="utf-8",
        )


def test_exact_packet_observes_only_exact_names_and_keeps_broad_retrieval(
    tmp_path: Path,
) -> None:
    _fixture(tmp_path)
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        exact = cm.search.packet("calculate_total", limit=1)
        assert [row["path"] for row in assert_records(exact["results"])] == ["live.py"]
        assert exact["observed_exact_match_count"] == 1
        assert exact["truncated"] is False
        assert exact["completeness"] == "complete"
        assert exact["negative_evidence"] == "not-applicable"
        assert exact["uniqueness_evidence"] == "not-admissible"
        missing = cm.search.packet("calculate_missing")
        assert missing["results"] == []
        assert missing["freshness"] == "unknown"
        assert missing["negative_evidence"] == "not-admissible"
        assert any(
            hit.path.startswith("noise_") for hit in cm.search.find("calculate_missing")
        )
        broad = cm.search.packet("calculate missing behavior")
        assert any(
            str(row["path"]).startswith("noise_")
            for row in assert_records(broad["results"])
        )


def test_exact_spelling_occurrences_and_bounds_are_not_uniqueness_claims(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _fixture(tmp_path)
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        generation = cm.store.generation()
        monkeypatch.setattr(
            cm.reads, "generation_status", lambda: (generation, generation, False)
        )
        dotted = cm.search.packet("Pricing.total")
        assert [row["qualname"] for row in assert_records(dotted["results"])] == [
            "Pricing.total",
            "Pricing.total@L4",
        ]
        assert dotted["observed_exact_match_count"] == 2
        assert dotted["uniqueness_evidence"] == "not-applicable"
        bounded = cm.search.packet("Pricing.total", limit=1)
        assert bounded["truncated"] is True
        assert bounded["uniqueness_evidence"] == "not-admissible"
        assert "find-result-limit" in assert_array(bounded["omissions"])
        assert bounded["scope_completion_requirements"] == [
            "a result limit covering all observed exact locators"
        ]
        missing = cm.search.packet("Calculate_Total")
        assert missing["results"] == []
        assert missing["negative_evidence"] == "admissible-within-declared-scope"
        assert missing["scope"] == "indexed-visible-symbol-surface"
        literal = cm.search.packet("  x  ")
        assert [row["name"] for row in assert_records(literal["results"])] == ["x"]
        assert literal["observed_exact_match_count"] == 1
