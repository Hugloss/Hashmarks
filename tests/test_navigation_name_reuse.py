"""Bounded within-request lexical evidence reuse; never a source authority."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

from test_structural_locality import _codemap, _write

from hashmarks.codemap import navigation_overlap as overlap


def _mirrored_symbols(root: Path, *, files: int = 4, names: int = 54) -> None:
    source = "".join(
        f"def Plan_Resolver_{number:02d}(value):\n    return value + {number}\n\n"
        for number in range(names)
    )
    for index in range(files):
        _write(root, f"src/mod_{index}.py", source)


def test_same_sample_name_reuse_preserves_full_packet_and_rejects_stale_cursors(
    tmp_path: Path,
) -> None:
    _mirrored_symbols(tmp_path)
    with _codemap(tmp_path) as cm:
        with patch.object(
            overlap, "identifier_terms", wraps=overlap.identifier_terms
        ) as terms:
            optimized = cm.structure.navigation_profile(path="src", overlap=True)
            cached_calls = terms.call_count
        cm.structure._navigation_overlap_snapshot = None
        with (
            patch.object(overlap, "_MAX_RETAINED_NAME_KEYS", 0),
            patch.object(
                overlap, "identifier_terms", wraps=overlap.identifier_terms
            ) as terms,
        ):
            baseline = cm.structure.navigation_profile(path="src", overlap=True)
            uncached_calls = terms.call_count
    assert optimized == baseline
    assert uncached_calls > cached_calls
    assert cached_calls <= 54 + 4
    assert uncached_calls >= 54 * 4


def test_private_cache_is_bounded_and_falls_back_to_pure_normalization() -> None:
    site = overlap.OverlapSite
    facts = overlap._Observations()
    with (
        patch.object(overlap, "_MAX_RETAINED_NAME_KEYS", 1),
        patch.object(
            overlap, "identifier_terms", wraps=overlap.identifier_terms
        ) as counted,
    ):
        facts.name("symbol", site("a.py", 1, "FirstCompoundWord"))
        facts.name("symbol", site("b.py", 2, "SecondCompoundWord"))
        facts.name("symbol", site("c.py", 3, "SecondCompoundWord"))
        facts.name("symbol", site("d.py", 4, "FirstCompoundWord"))
        assert len(facts._name_keys) == 1
        assert counted.call_count == 3
    keys = sorted(key for kind, key in facts.names if kind == "symbol")
    assert keys
    # The repeated name was correctly grouped even after admission stopped.
    assert any(
        {entry.path for entry in sites} == {"b.py", "c.py"}
        for sites in facts.names.values()
    )


def test_empty_and_case_variant_keys_reuse_identical_lexical_evidence() -> None:
    site = overlap.OverlapSite
    variants = ("", "__init__", "PlanResolver", "PlanResolver", "planResolver")
    with patch.object(
        overlap, "identifier_terms", wraps=overlap.identifier_terms
    ) as terms:
        facts = overlap._Observations()
        for index, name in enumerate(variants):
            facts.name("symbol", site(f"source_{index}.py", index + 1, name))
        assert terms.call_count == len(set(variants))
        assert facts._name_keys[""] == ()
    baseline = overlap._Observations()
    with patch.object(overlap, "_MAX_RETAINED_NAME_KEYS", 0):
        for index, name in enumerate(variants):
            baseline.name("symbol", site(f"source_{index}.py", index + 1, name))
    assert facts.names == baseline.names
