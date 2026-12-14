"""Focused display retains direct call outcomes before its three-row cap."""

import json
from pathlib import Path

from contract_assertions import assert_object, assert_records

from hashmarks import CodeMap
from hashmarks.evidence_inspection import call_view


def _show(group: object) -> list[dict[str, object]]:
    data = assert_object(group)
    shared = assert_object(data.get("shared", {}))
    return [{**shared, **row} for row in assert_records(data["shown"])]


def test_call_display_distinguishes_native_outcomes_before_the_row_cap(
    tmp_path: Path,
) -> None:
    root = tmp_path / "source"
    root.mkdir()
    # Competing repository owners make the aliased call unresolved.
    (root / "service.py").write_text("def send(value): return value\n")
    (root / "service").mkdir()
    (root / "service" / "__init__.py").write_text("def send(value): return value\n")
    (root / "worker.py").write_text(
        "from service import send as forward\n"
        "def local(value): return value\n"
        "def run(value):\n"
        "    print(value)\n"
        "    print(value)\n"
        "    print(value)\n"
        "    forward(value)\n"
        "    return local(value)\n"
    )
    with CodeMap(root, state_dir=tmp_path / "index") as cm:
        cm.index.sync()
        packet = cm.structure.locality("worker.py::run", max_depth=1)

    original = json.dumps(packet)
    view = call_view(packet)
    assert json.dumps(packet) == original
    assert call_view(json.loads(original)) == view
    assert view["external_or_unindexed_calls"] == 3
    assert view["unresolved_calls"] == 1
    calls = assert_object(view["calls"])
    assert calls["omitted"] == 2
    rows = _show(calls)
    assert [row["line"] for row in rows] == [4, 7, 8]
    assert rows[0]["resolution"] == "external-or-unindexed"
    assert rows[1]["resolution"] == "unresolved"
    assert rows[0]["resolved_symbol_id"] is rows[1]["resolved_symbol_id"] is None
    assert rows[2]["resolved_symbol_id"] == "worker.py::local"
    edges = assert_records(packet["edges"])
    for row, index in zip(rows, (0, 3, 4), strict=True):
        edge = edges[index]
        assert row["path"] == edge["path"]
        assert row["confidence"] == edge["confidence"]
        assert row["candidate_search"] == {
            key: assert_object(edge["candidate_search"])[key]
            for key in ("completeness", "truncation")
        }


def test_call_display_preserves_an_unindexed_import_without_claiming_a_target(
    tmp_path: Path,
) -> None:
    (tmp_path / "worker.py").write_text(
        "from external import send as forward\ndef run(value): return forward(value)\n"
    )
    with CodeMap(tmp_path) as cm:
        packet = cm.structure.locality("worker.py::run", max_depth=1)
    view = call_view(packet)
    assert view["unresolved_calls"] == 0
    assert view["external_or_unindexed_calls"] == 1
    (row,) = _show(view["calls"])
    assert row["resolution"] == "external-or-unindexed"
    assert row["resolved_symbol_id"] is None


def test_repeated_calls_keep_individual_sites_and_mixed_qualifications(
    tmp_path: Path,
) -> None:
    root = tmp_path / "source"
    root.mkdir()
    (root / "worker.py").write_text(
        "def norm(x): return x\ndef run(): return norm(1) + norm(2) + norm(3)\n"
    )
    with CodeMap(root, state_dir=tmp_path / "index") as cm:
        cm.index.sync()
        packet = cm.structure.locality("worker.py::run", max_depth=1)
    group = assert_object(call_view(packet)["calls"])
    assert group["omitted"] == 0
    assert "candidate_search" in assert_object(group["shared"])
    rows = assert_records(group["shown"])
    assert len(rows) == 3
    assert all(row["resolved_symbol_id"] == "worker.py::norm" for row in rows)
    assert len(json.dumps(group)) < len(json.dumps(_show(group)))
    edge = assert_records(packet["edges"])[-1]
    assert_object(edge["candidate_search"]).update(
        completeness="incomplete", truncation="truncated"
    )
    mixed = assert_object(call_view(packet)["calls"])
    assert "candidate_search" not in assert_object(mixed.get("shared", {}))
    assert (
        assert_object(_show(mixed)[-1]["candidate_search"])["truncation"] == "truncated"
    )
