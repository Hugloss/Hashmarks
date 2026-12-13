"""Comparison must distinguish an empty inventory from missing evidence."""

from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path

import pytest
from contract_assertions import assert_object, assert_records

from hashmarks.cli import main
from hashmarks.codemap import CodeMap
from hashmarks.codemap.structural_locality_delta import structural_locality_delta
from hashmarks.codemap.structural_locality_model import locality_identity

_TEST = "tests/test_owner.py"
_HELPER = "owner.py::helper"
_Packets = tuple[dict[str, object], dict[str, object], dict[str, object]]


@pytest.fixture(scope="module")
def packets(tmp_path_factory: pytest.TempPathFactory) -> _Packets:
    root = tmp_path_factory.mktemp("locality-inventories")
    workspace = root / "repo"
    (workspace / "tests").mkdir(parents=True)
    owner = workspace / "owner.py"
    owner.write_text("def run(): return 1\n")
    test = workspace / _TEST
    test.write_text("from owner import run\ndef test_run(): assert run() == 1\n")
    with CodeMap(
        workspace, state_dir=root / "state", artifact_db=root / "artifacts.sqlite3"
    ) as cm:
        initial = cm.structure.locality("owner.py::run")
        owner.write_text("def helper(): return 1\ndef run(): return helper()\n")
        helper = cm.structure.locality("owner.py::run")
        test.unlink()
        removed = cm.structure.locality("owner.py::run")
    assert initial["verification_paths"] == helper["verification_paths"] == [_TEST]
    assert removed["verification_paths"] == []
    return initial, helper, removed


def _seal(packet: dict[str, object]) -> dict[str, object]:
    packet["evidence_identity"] = locality_identity(
        {key: value for key, value in packet.items() if key != "evidence_identity"}
    )
    return packet


def test_real_additions_removals_and_unchanged_inventories(packets: _Packets) -> None:
    initial, helper, removed = packets
    only_helper = structural_locality_delta(initial, helper)
    assert only_helper["comparable"] is True
    assert (
        only_helper["verification_paths_added"]
        == only_helper["verification_paths_removed"]
        == []
    )
    assert only_helper["introduced_symbol_ids"] == [_HELPER]
    for left, right, direction, count in (
        (helper, removed, "removed", -1),
        (removed, helper, "added", 1),
    ):
        result = structural_locality_delta(left, right)
        assert result["comparable"] is True
        assert result[f"verification_paths_{direction}"] == [_TEST]
        assert assert_object(result["dimension_delta"])["verifier_file_count"] == count


def test_missing_inventories_are_not_known_zero_even_with_zero_counts(
    packets: _Packets,
) -> None:
    _, before, after = deepcopy(packets)
    before["verification_paths"] = []
    assert_object(before["dimensions"])["verifier_file_count"] = 0
    # The retained reason row still witnesses a missing inventory member.
    assert before["verification_path_reasons"]
    del after["verification_paths"]
    result = structural_locality_delta(_seal(before), _seal(after))
    assert result["incomparability_reasons"] == [
        "after-verifier-inventory",
        "before-verifier-inventory",
    ]
    assert (
        result["verification_paths_added"] == result["verification_paths_removed"] == []
    )


def test_legacy_inventory_without_reason_rows_is_still_usable(
    packets: _Packets,
) -> None:
    _, before, after = deepcopy(packets)
    for packet in (before, after):
        del packet["verification_path_reasons"]
        _seal(packet)
    result = structural_locality_delta(before, after)
    assert result["comparable"] is True
    assert result["verification_paths_removed"] == [_TEST]


@pytest.mark.parametrize("endpoint", ["before", "after"])
@pytest.mark.parametrize(
    ("paths", "count"),
    [
        (None, 1),
        (_TEST, 1),
        ([], 1),
        ([_TEST, _TEST], 2),
        ([None], 1),
        ([{"path": _TEST}], 1),
        ([""], 1),
        (["../test.py"], 1),
        (["./" + _TEST], 1),
        ([_TEST], 0),
        ([_TEST], -1),
        ([_TEST], True),
        ([_TEST], 1.0),
        ([_TEST], "1"),
        ([_TEST], None),
    ],
)
def test_malformed_verifier_inventory_preserves_independent_symbol_delta(
    packets: _Packets, endpoint: str, paths: object, count: object
) -> None:
    before, after, _ = deepcopy(packets)
    packet = before if endpoint == "before" else after
    packet["verification_paths"] = paths
    # Validate the inventory itself, independently of optional reason rows.
    del packet["verification_path_reasons"]
    assert_object(packet["dimensions"])["verifier_file_count"] = count
    _seal(packet)
    result = structural_locality_delta(before, after)
    assert result["comparable"] is False
    assert result["incomparability_reasons"] == [f"{endpoint}-verifier-inventory"]
    assert (
        result["verification_paths_added"] == result["verification_paths_removed"] == []
    )
    assert "verifier_file_count" not in assert_object(result["dimension_delta"])
    assert result["introduced_symbol_ids"] == [_HELPER]
    assert assert_object(result["dimension_delta"])["symbol_count"] == 1


@pytest.mark.parametrize("endpoint", ["before", "after"])
@pytest.mark.parametrize(
    "issue", ["missing", "duplicate", "not-text", "count", "float"]
)
def test_malformed_symbol_inventory_preserves_independent_verifier_delta(
    packets: _Packets, endpoint: str, issue: str
) -> None:
    _, before, after = deepcopy(packets)
    packet = before if endpoint == "before" else after
    nodes = assert_records(packet["nodes"])
    if issue == "missing":
        del nodes[1]["symbol_id"]
    elif issue == "duplicate":
        nodes[1]["symbol_id"] = nodes[0]["symbol_id"]
    elif issue == "not-text":
        nodes[1]["symbol_id"] = True
    else:
        assert_object(packet["dimensions"])["symbol_count"] = (
            2.0 if issue == "float" else 1
        )
    _seal(packet)
    result = structural_locality_delta(before, after)
    assert result["comparable"] is False
    assert result["incomparability_reasons"] == [f"{endpoint}-symbol-inventory"]
    assert result["introduced_symbol_ids"] == result["removed_symbol_ids"] == []
    assert "symbol_count" not in assert_object(result["dimension_delta"])
    assert result["verification_paths_removed"] == [_TEST]
    assert assert_object(result["dimension_delta"])["verifier_file_count"] == -1


@pytest.mark.parametrize(
    "omitted", ["verification_paths", "verifier_file_count", "symbol_id"]
)
def test_cli_cannot_promote_omitted_inventory_to_observed_change(
    packets: _Packets, tmp_path: Path, capsys: pytest.CaptureFixture[str], omitted: str
) -> None:
    before, after, _ = deepcopy(packets)
    if omitted == "symbol_id":
        del assert_records(after["nodes"])[1]["symbol_id"]
    elif omitted == "verification_paths":
        del after["verification_paths"]
    else:
        del assert_object(after["dimensions"])["verifier_file_count"]
    left = tmp_path / "before.json"
    right = tmp_path / "after.json"
    left.write_text(json.dumps(before))
    right.write_text(json.dumps(_seal(after)))
    assert (
        main(
            [
                "--workspace",
                str(tmp_path),
                "structural-locality-delta",
                "--before",
                str(left),
                "--after",
                str(right),
                "--presentation",
                "structured",
            ]
        )
        == 0
    )
    response = json.loads(capsys.readouterr().out)
    assert response["result"]["comparable"] is False
    assert response["result"]["verification_paths_removed"] == []
    findings = [
        item
        for group in response["presentation"]["groups"]
        for item in group["findings"]
    ]
    assert any(item["kind"] == "structural_endpoints_incomparable" for item in findings)
    assert all(item["assertion"] != "observed_change" for item in findings)
