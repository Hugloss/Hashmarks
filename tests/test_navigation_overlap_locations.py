"""Body inspection targets must return to the exact observed declaration."""

from __future__ import annotations

import sys
from dataclasses import dataclass, replace
from pathlib import Path
from textwrap import indent

import pytest
from contract_assertions import (
    assert_integer,
    assert_object,
    assert_records,
    assert_text,
)
from test_structural_locality import _codemap, _write

from hashmarks.codemap import CodeMap
from hashmarks.codemap.model import ParsedArtifact
from hashmarks.codemap.providers import ProviderStatus
from hashmarks.navigation_table import navigation_table

_BODY = "def run(value):\n    answer = value + 1\n    return answer\n"


def _sites(packet: dict[str, object], family: str) -> list[dict[str, object]]:
    overlap = assert_object(packet["overlap"])
    (group,) = assert_records(assert_object(overlap[family])["groups"])
    return assert_records(group["sites"])


@pytest.mark.parametrize("family", ["python_bodies", "python_body_shapes"])
@pytest.mark.parametrize(
    ("header", "lexical"),
    [("", "run"), ("class Worker:\n", "Worker.run"), ("def outer():\n", "outer.run")],
)
def test_repeated_body_target_round_trips_to_the_observed_occurrence(
    tmp_path: Path, header: str, lexical: str, family: str
) -> None:
    repeated = "def run(value): return 17\n" + _BODY
    _write(
        tmp_path, "one.py", header + (indent(repeated, "    ") if header else repeated)
    )
    peer = _BODY if family == "python_bodies" else _BODY.replace("+ 1", "+ 2")
    _write(tmp_path, "two.py", peer)
    with _codemap(tmp_path) as cm:
        packet = cm.structure.navigation_profile(limit=1, overlap=True)
        site, other = _sites(packet, family)
        assert site["qualname"] == lexical
        assert site["line"] == (3 if header else 2)
        assert other["target"] == "two.py::run"
        target = assert_text(site["target"])
        assert target != f"one.py::{lexical}"
        assert target.split("::", 1)[1] in navigation_table(packet)
        row = assert_records(cm.structure.locality(target)["nodes"])[0]
        assert row["symbol_id"] == target
        assert row["path"] == site["path"]
        assert row["lines"] == [site["line"], 5 if header else 4]


@pytest.mark.parametrize(
    "unaddressable",
    [
        " one.py",
        pytest.param(
            "one::extra.py",
            marks=pytest.mark.skipif(
                sys.platform == "win32", reason="Windows reserves colon"
            ),
        ),
    ],
)
def test_lossy_paths_keep_only_the_syntax_location(
    tmp_path: Path, unaddressable: str
) -> None:
    _write(tmp_path, unaddressable, _BODY)
    _write(tmp_path, "one.py", "def run(value): return 17\n")
    _write(tmp_path, "peer.py", _BODY)
    with _codemap(tmp_path) as cm:
        packet = cm.structure.navigation_profile(overlap=True)
    by_path = {row["path"]: row for row in _sites(packet, "python_bodies")}
    assert by_path[unaddressable]["qualname"] == "run"
    assert "target" not in by_path[unaddressable]
    assert "run (syntax only)" in navigation_table(packet)
    assert by_path["peer.py"]["target"] == "peer.py::run"


@dataclass(frozen=True)
class _AlteredDeclarations:
    case: str

    def signature(self, language: str) -> str:
        return f"overlap-location-fixture:{self.case}"

    def status(self) -> ProviderStatus:
        return ProviderStatus("overlap-location-fixture", True)

    def enrich(
        self, artifact: ParsedArtifact, source: str | bytes, language: str
    ) -> ParsedArtifact:
        run, entry = artifact.symbols
        altered = {
            "missing": (),
            "ambiguous": (run, run),
            "different-label": (replace(run, qualname="Other.run"),),
            "wrong-occurrence": (replace(run, qualname="run@L999"),),
            "malformed-occurrence": (replace(run, qualname="run@L1junk"),),
            "extra-occurrence": (replace(run, qualname="run@L1"),),
            "same-line-ordinal": (replace(run, qualname="run@L1-2"),),
            "wrong-line": (replace(run, start_line=2),),
            "wrong-end": (replace(run, end_line=2),),
            "invalid": (replace(run, start_line=0),),
            "past-source": (replace(run, end_line=100),),
        }
        return replace(artifact, symbols=(*altered[self.case], entry))


@pytest.mark.parametrize(
    "case",
    [
        "missing",
        "ambiguous",
        "different-label",
        "wrong-occurrence",
        "malformed-occurrence",
        "extra-occurrence",
        "same-line-ordinal",
        "wrong-line",
        "wrong-end",
        "invalid",
        "past-source",
    ],
)
def test_unqualified_index_claim_keeps_exact_body_without_a_target(
    tmp_path: Path, case: str
) -> None:
    paths = ["one.py", "two.py"]
    for path in paths:
        _write(tmp_path, path, _BODY + "def entry(): return 1\n")
    with CodeMap(
        tmp_path,
        state_dir=tmp_path / ".state",
        artifact_db=tmp_path / ".artifacts.sqlite3",
        range_provider=_AlteredDeclarations(case),
    ) as cm:
        packet = cm.structure.navigation_profile(
            [f"{path}::entry" for path in paths], overlap=True
        )
    assert _sites(packet, "python_bodies") == [
        {"path": path, "line": 1, "name": "run", "qualname": "run"} for path in paths
    ]
    assert assert_object(packet["overlap"])["negative_evidence_admissible"] is False


@dataclass(frozen=True)
class _ConflictingOccurrences(_AlteredDeclarations):
    def enrich(
        self, artifact: ParsedArtifact, source: str | bytes, language: str
    ) -> ParsedArtifact:
        first, later, *rest = artifact.symbols
        swapped = (
            replace(first, qualname=later.qualname),
            replace(later, qualname=first.qualname),
        )
        kept = swapped[1:] if self.case == "drop-first" else swapped
        return replace(artifact, symbols=(*kept, *rest))


@pytest.mark.parametrize("case", ["swap", "drop-first"])
@pytest.mark.parametrize("family", ["python_bodies", "python_body_shapes"])
def test_sibling_occurrence_keys_cannot_redirect_overlap_to_another_body(
    tmp_path: Path, case: str, family: str
) -> None:
    paths = ["left.py", "right.py"]
    for i, path in enumerate(paths):
        scale = i if family == "python_body_shapes" else 0
        _write(
            tmp_path,
            path,
            f"def run():\n    a = first({scale})\n    return a\n"
            f"def run():\n    b = second({scale})\n    return b\n"
            "def first(n): return n\ndef second(n): return n\n",
        )
    with CodeMap(
        tmp_path,
        state_dir=tmp_path / ".state",
        artifact_db=tmp_path / ".artifacts.sqlite3",
        range_provider=_ConflictingOccurrences(case),
    ) as cm:
        packet = cm.structure.navigation_profile(
            [f"{path}::first" for path in paths], overlap=True
        )
    groups = assert_records(
        assert_object(assert_object(packet["overlap"])[family])["groups"]
    )
    assert len(groups) == 2
    sites = [site for group in groups for site in assert_records(group["sites"])]
    assert sorted(assert_integer(site["line"]) for site in sites) == [1, 1, 4, 4]
    assert all(site["qualname"] == "run" and "target" not in site for site in sites)
    assert navigation_table(packet).count("run (syntax only)") >= 4


@pytest.mark.parametrize(
    ("prefix", "repeated"),
    [
        ("if flag:\n    def run(): pass\n", True),
        ("class run: pass\n", True),
        ("if flag:\n    run = 1\n", True),
        ("other = run = None\n", True),
        ("run = None; run = 1\n", True),
        ("a, *run = values\n", True),
        ("run: int = 0\n", True),
        ("run: int\n", False),
        ("def outer():\n    run = 1\n", False),
        pytest.param(
            "type run = int\n",
            True,
            marks=pytest.mark.skipif(
                sys.version_info < (3, 12), reason="Requires native type aliases"
            ),
        ),
    ],
)
def test_first_source_occurrence_precedes_breadth_first_observation(
    tmp_path: Path, prefix: str, repeated: bool
) -> None:
    _write(tmp_path, "one.py", prefix + _BODY)
    _write(tmp_path, "two.py", _BODY)
    with _codemap(tmp_path) as cm:
        packet = cm.structure.navigation_profile(overlap=True)
        first, peer = _sites(packet, "python_bodies")
        line = prefix.count("\n") + 1
        expected = "one.py::run" + (f"@L{line}" if repeated else "")
        assert first["target"] == expected
        assert peer["target"] == "two.py::run"
        detail = cm.structure.locality(expected, max_depth=1, refresh=False)
        assert assert_records(detail["nodes"])[0]["lines"] == [line, line + 2]


def test_continued_site_keeps_the_indexed_occurrence_beyond_target_and_site_limits(
    tmp_path: Path,
) -> None:
    for number in range(4):
        _write(tmp_path, f"source{number}.py", _BODY)
    _write(tmp_path, "source4.py", "def run(value): return 17\n" + _BODY)
    with _codemap(tmp_path) as cm:
        first = cm.structure.navigation_profile(limit=1, overlap=True)
        overlap = assert_object(first["overlap"])
        family = assert_object(overlap["python_bodies"])
        (group,) = assert_records(family["groups"])
        cursor = assert_text(overlap["cursor_prefix"]) + assert_text(
            group["next_sites_cursor"]
        )
        second = cm.structure.navigation_profile(
            limit=1, overlap=True, overlap_cursor=cursor
        )
        (site,) = _sites(second, "python_bodies")
        assert (site["path"], site["qualname"], site["line"]) == (
            "source4.py",
            "run",
            2,
        )
        follow = cm.structure.navigation_profile([assert_text(site["target"])])
        assert assert_records(follow["targets"])[0]["lines"] == [2, 4]
