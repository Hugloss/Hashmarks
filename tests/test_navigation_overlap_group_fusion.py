"""Exact public-packet and occurrence-iteration proofs for grouped overlap."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import TypeVar
from unittest.mock import patch

from test_navigation_overlap_preview import _settings
from test_structural_locality import _codemap, _write

from hashmarks.codemap import navigation_overlap as overlap

_T = TypeVar("_T")


class _CountedOccurrences(list[_T]):
    passes: int = 0

    def __iter__(self) -> Iterator[_T]:
        self.passes += 1
        return super().__iter__()


def _reference_defaults(facts: overlap._Observations) -> list[overlap.OverlapGroup]:
    groups = []
    for key, occurrences in sorted(facts.defaults.items()):
        sites = [site for site, _ in occurrences]
        if len({site.path for site in sites}) < 2:
            continue
        literals = {value for _, value in occurrences}
        state = "matching-literals" if len(literals) == 1 else "different-literals"
        groups.append(
            overlap._group(
                sites,
                key=key,
                syntax="expression-present" if None in literals else state,
            )
        )
    return groups


def _reference_shapes(facts: overlap._Observations) -> list[overlap.OverlapGroup]:
    groups = []
    for (mode, _), occurrences in facts.shapes.items():
        sites = [site for site, _ in occurrences]
        observations = [observation for _, observation in occurrences]
        if len({site.path for site in sites}) < 2:
            continue
        if len({item.exact for item in observations}) == 1:
            continue
        groups.append(
            overlap._group(
                sites,
                syntax=mode,
                identifier_spellings=(
                    "matching"
                    if len({item.identifiers for item in observations}) == 1
                    else "different"
                ),
                literal_values=(
                    "matching"
                    if len({item.literals for item in observations}) == 1
                    else "different"
                ),
                semantic_equivalence="not-established",
            )
        )
    return groups


def test_fused_groups_preserve_complete_public_evidence_packet(tmp_path: Path) -> None:
    _settings(tmp_path, files=2, groups=54)
    _write(
        tmp_path,
        "src/left.py",
        "def process(value):\n    result = value + 1\n    return result * 2\n"
        "def keep(rows):\n    items = [x for x in rows if x > 1]\n    return items\n",
    )
    _write(
        tmp_path,
        "src/right.py",
        "def process(item):\n    answer = item + 3\n    return answer * 2\n"
        "def keep(rows):\n    items = [x for x in rows if x > 3]\n    return items\n",
    )
    with _codemap(tmp_path) as cm:
        optimized = cm.structure.navigation_profile(path="src", overlap=True)
        cm.structure._navigation_overlap_snapshot = None
        with (
            patch.object(overlap, "_defaults", _reference_defaults),
            patch.object(overlap, "_shapes", _reference_shapes),
        ):
            baseline = cm.structure.navigation_profile(path="src", overlap=True)
    assert optimized == baseline


def test_occurrence_lists_are_not_rescanned_for_defaults() -> None:
    facts = overlap._Observations()
    site = overlap.OverlapSite
    entries: _CountedOccurrences[
        tuple[overlap.OverlapSite, tuple[type, object] | None]
    ] = _CountedOccurrences(
        [
            (site("b.py", 2, "threshold"), (int, 1)),
            (site("a.py", 1, "threshold"), (int, 2)),
            (site("a.py", 3, "threshold"), (int, 1)),
        ]
    )
    facts.defaults["threshold"] = entries
    result = overlap._defaults(facts)
    assert entries.passes == 1
    assert len(result) == 1
    assert result[0].facts["syntax"] == "different-literals"


def test_shape_group_only_rescans_when_cross_file_exact_bodies_differ() -> None:
    facts = overlap._Observations()
    site = overlap.OverlapSite
    syntax = overlap.BodySyntaxObservation
    distinct = _CountedOccurrences(
        [
            (
                site("a.py", 3, "run"),
                syntax(
                    "observed",
                    30,
                    "observed",
                    exact=b"1",
                    shape=b"s",
                    identifiers=b"a",
                    literals=b"l",
                ),
            ),
            (
                site("b.py", 7, "run"),
                syntax(
                    "observed",
                    30,
                    "observed",
                    exact=b"2",
                    shape=b"s",
                    identifiers=b"b",
                    literals=b"l",
                ),
            ),
        ]
    )
    same = _CountedOccurrences(
        [
            (
                site("a.py", 10, "run"),
                syntax(
                    "observed",
                    30,
                    "observed",
                    exact=b"3",
                    shape=b"t",
                    identifiers=b"a",
                    literals=b"l",
                ),
            ),
            (
                site("b.py", 11, "run"),
                syntax(
                    "observed",
                    30,
                    "observed",
                    exact=b"3",
                    shape=b"t",
                    identifiers=b"a",
                    literals=b"l",
                ),
            ),
        ]
    )
    facts.shapes["identifier-and-literal-normalized", b"distinct"] = distinct
    facts.shapes["identifier-and-literal-normalized", b"same"] = same
    groups = overlap._shapes(facts)
    assert distinct.passes == 2
    assert same.passes == 1
    assert len(groups) == 1
    assert groups[0].facts["identifier_spellings"] == "different"
    assert groups[0].facts["literal_values"] == "matching"
