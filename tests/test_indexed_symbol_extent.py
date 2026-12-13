"""One declaration cannot outgrow the very member used to qualify it."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pytest
from contract_assertions import assert_object, assert_records
from test_workspace_symbol_coordinate_preservation import SpanProvider

from hashmarks.codemap import ChangeImpactOptions, CodeMap
from hashmarks.codemap.evidence_correlation_replay import validate_correlation_packet

_RAW = b"@decorate\ndef helper(): return 1\n# unrelated\ndef neighbor(): return 2\n"


def _repo(root: Path, span: tuple[int, int] = (2, 100)) -> CodeMap:
    (root / "sample.py").write_bytes(_RAW)
    cm = CodeMap(root, range_provider=SpanProvider(span))
    cm.index.sync()
    return cm


def _resolution(cm: CodeMap, **claims: object) -> dict[str, object]:
    packet = cm.correlation.observe(
        [{"bundle_id": "case", "anchors": [{"anchor_id": "a", **claims}]}],
        include_relationships=False,
    )
    validate_correlation_packet(packet, label="control")
    bundle = assert_records(packet["bundles"])[0]
    return assert_object(assert_records(bundle["anchors"])[0]["resolution"])


@pytest.mark.parametrize(
    "locator",
    [
        {"path": "sample.py", "line": 3},
        {"module": "sample", "line": 3, "symbol": "helper"},
        {"symbol": "sample.py::helper", "line": 3},
        {"symbol": "sample.py::helper"},
        {"symbol": "helper"},
        {"path": "sample.py", "symbol": "helper"},
    ],
)
def test_bad_candidate_does_not_establish_a_location(
    tmp_path: Path, locator: dict[str, object]
) -> None:
    with _repo(tmp_path) as cm:
        with patch.object(cm.source, "member", wraps=cm.source.member) as reads:
            result = _resolution(cm, **locator)
        assert result["state"] == "unresolved"
        assert result["candidate_completeness"] == "unknown"
        assert "symbol" not in result
        assert (
            sum(bool(call.kwargs.get("include_bytes")) for call in reads.call_args_list)
            == 1
        )
        neighbor = _resolution(cm, path="sample.py", line=4)
        assert assert_object(neighbor["symbol"])["name"] == "neighbor"


@pytest.mark.parametrize("span", [(0, 5), (5, 1)])
def test_missing_coordinates_cannot_supply_a_symbol_binding(
    tmp_path: Path, span: tuple[int, int]
) -> None:
    with _repo(tmp_path, span) as cm:
        result = _resolution(cm, symbol="sample.py::helper")
        assert result["state"] == "unresolved"
        assert "symbol" not in result


def test_bad_symbol_cannot_enclose_an_unrelated_literal(tmp_path: Path) -> None:
    with _repo(tmp_path) as cm:
        for packet in (
            cm.source.observe("sample.py", literal="unrelated"),
            cm.source.scoped_occurrences(["sample.py"], "unrelated"),
            cm.source.scoped_literals(["sample.py"], ["unrelated"]),
        ):
            (hit,) = assert_records(packet["occurrences"])
            assert hit["enclosing_symbol"] is None
            assert hit["symbol_basis"] == "unknown"


def test_invalid_declaration_cannot_support_impact_or_decorator_association(
    tmp_path: Path,
) -> None:
    with _repo(tmp_path) as cm:
        impact = cm.changes.task_impact(
            "change helper",
            ["sample.py"],
            options=ChangeImpactOptions(
                changed_line_spans=[
                    {"path": "sample.py", "start_line": line, "end_line": line}
                    for line in (1, 3, 4)
                ]
            ),
        )
    decorator, comment, neighbor = assert_records(
        assert_object(impact["changed_line_evidence"])["observations"]
    )
    associations = assert_object(decorator["decorator_associations"])
    assert associations["associations"] == [] and associations["unresolved_count"] == 1
    assert comment["symbols"] == [] and comment["negative_evidence_admissible"] is False
    assert comment["symbol_coverage"] != "complete-index-range-query"
    assert [s["name"] for s in assert_records(neighbor["symbols"])] == ["neighbor"]


@pytest.mark.parametrize("end", [2, 3])
def test_extent_follows_the_bound_revision_and_coordinate_basis(
    tmp_path: Path, end: int
) -> None:
    path = tmp_path / "sample.py"
    path.write_bytes(b"# header\rdef helper(): return 1\n")
    with CodeMap(tmp_path, range_provider=SpanProvider((2, end))) as cm:
        cm.index.sync()
        answer = _resolution(cm, symbol="sample.py::helper")
        assert answer["state"] == ("resolved-unique" if end == 2 else "unresolved")
        path.write_bytes(b"# header\ndef helper(): return 1\n# end\n")
        cm.index.sync([path.name])
        assert (
            _resolution(cm, symbol="sample.py::helper", line=2)["state"]
            == "resolved-unique"
        )
        path.write_bytes(b"\ndef helper(): return 1")
        cm.index.sync([path.name])
        assert _resolution(cm, path=path.name, line=2)["state"] == (
            "resolved-unique" if end == 2 else "unresolved"
        )
