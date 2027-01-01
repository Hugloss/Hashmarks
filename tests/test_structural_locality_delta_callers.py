"""Saved target caller rows compare independently of count differences."""

from __future__ import annotations

import asyncio
import json
from copy import deepcopy
from pathlib import Path

import pytest
from contract_assertions import assert_array, assert_object, assert_records

from hashmarks.cli import main
from hashmarks.codemap import CodeMap
from hashmarks.codemap.structural_locality_delta import structural_locality_delta
from hashmarks.codemap.structural_locality_model import locality_identity

_Packet = dict[str, object]
_Cases = dict[str, _Packet]
_TARGET = "core.py::price"


@pytest.fixture(scope="module")
def cases(tmp_path_factory: pytest.TempPathFactory) -> _Cases:
    folder = tmp_path_factory.mktemp("caller-delta")
    repo = folder / "repo"
    repo.mkdir()
    (repo / "core.py").write_text("def price(x): return x\n")
    old, new = repo / "a.py", repo / "b.py"
    source = "from core import price\ndef old(): return price(1)\n"
    with CodeMap(repo, state_dir=folder / "state") as cm:

        def collect(limit: int = 256) -> _Packet:
            return cm.structure.locality(
                _TARGET, max_depth=0, ref_limit_per_symbol=limit
            )

        packets = {"empty": collect()}
        old.write_text(source)
        packets["old"] = collect()
        packets["old_max"] = collect(1024)
        mixed = "from core import price\nimport core\ndef old():\n"
        for key, body in (
            ("mixed", "    core.price(1)\n    price(2)\n"),
            ("swapped", "    price(1)\n    core.price(2)\n"),
        ):
            old.write_text(mixed + body + "price = other\n")
            packets[key] = collect()
        old.write_text(source + "price = other\n")
        packets["uncertain"] = collect()
        old.write_text("\n" + source)
        packets["moved"] = collect()
        old.write_text(
            "from core import price\ndef old():\n    price(1)\n    price(2)\n"
        )
        packets["two"] = collect()
        packets["limited"] = collect(1)
        old.write_text(old.read_text() + "    price(3)\n" * 8)
        packets["clipped"] = collect()
        old.unlink()
        new.write_text(source.replace("old", "new"))
        packets["new"] = collect()
        packets["new_max"] = collect(1024)
        new.write_text(new.read_text().replace("price(1)", "price(2)"))
        packets["argument"] = collect()
    return packets


def _compare(left: _Packet, right: _Packet) -> _Packet:
    return assert_object(structural_locality_delta(left, right)["caller_delta"])


def test_same_count_replacement_and_reversal(cases: _Cases) -> None:
    old, new = cases["old"], cases["new"]
    delta = structural_locality_delta(old, new)
    assert delta["comparable"] is True
    assert set(assert_object(delta["dimension_delta"]).values()) == {0}
    changes = assert_object(delta["caller_delta"])
    assert changes["comparable"] is True
    assert changes["negative_evidence_admissible"] is False
    assert changes["added"] == [{"path": "b.py", "source": "new", "exact_lines": [2]}]
    assert changes["removed"] == [{"path": "a.py", "source": "old", "exact_lines": [2]}]
    reverse = _compare(new, old)
    assert (
        reverse["added"]
        == changes["removed"]
        == _compare(old, cases["empty"])["removed"]
    )
    assert (
        reverse["removed"] == changes["added"] == _compare(cases["empty"], new)["added"]
    )
    assert changes["line_changes"] == changes["binding_changes"] == []


def test_binding_and_line_changes_keep_the_same_observed_group(cases: _Cases) -> None:
    old, uncertain = cases["old"], cases["uncertain"]
    for left, right, before, after in (
        (old, uncertain, {"exact_lines": [2]}, {"unresolved_lines": [2]}),
        (uncertain, old, {"unresolved_lines": [2]}, {"exact_lines": [2]}),
    ):
        result = _compare(left, right)
        assert result["added"] == result["removed"] == result["line_changes"] == []
        assert result["binding_changes"] == [
            {"path": "a.py", "source": "old", "before": before, "after": after}
        ]
    for name, lines in (("moved", [3]), ("two", [3, 4])):
        result = _compare(old, cases[name])
        assert result["added"] == result["removed"] == result["binding_changes"] == []
        assert result["line_changes"] == [
            {
                "path": "a.py",
                "source": "old",
                "before": {"exact_lines": [2]},
                "after": {"exact_lines": lines},
            }
        ]
    disappearance = _compare(uncertain, cases["empty"])
    assert disappearance["removed"] == []
    assert disappearance["unresolved_removed"] == [
        {"path": "a.py", "source": "old", "unresolved_lines": [2]}
    ]


def test_argument_observations_are_unavailable_even_when_the_argument_changed(
    cases: _Cases,
) -> None:
    comparison = _compare(cases["new"], cases["argument"])
    assert comparison["comparable"] is True
    assert comparison["argument_structure"] == "unavailable-in-caller-rows"
    assert comparison["line_changes"] == comparison["binding_changes"] == []


@pytest.mark.parametrize("name", ["old", "limited", "clipped"])
def test_non_distinct_or_incomplete_endpoints_withhold_changes(
    cases: _Cases, name: str
) -> None:
    result = _compare(cases["old"], cases[name])
    assert result["comparable"] is False
    assert result["incomparability_reasons"]
    assert "added" not in result and "removed" not in result
    after = assert_object(result["after_coverage"])
    if name == "limited":
        assert after["ref_limit_per_symbol"] == 1
        assert after["caller_reference_bound_complete"] is False
    if name == "clipped":
        assert after["omitted_call_lines"] == 2


def test_cli_replays_saved_packets(
    cases: _Cases, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    before, after = cases["old"], cases["new"]
    left, right = tmp_path / "before.json", tmp_path / "after.json"
    left.write_text(json.dumps(before))
    right.write_text(json.dumps(after))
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
            ]
        )
        == 0
    )
    assert json.loads(capsys.readouterr().out) == structural_locality_delta(
        before, after
    )


@pytest.mark.host_mcp_sdk
def test_native_mcp_replays_same_packets(cases: _Cases, tmp_path: Path) -> None:
    from mcp.types import CallToolResult, TextContent

    from hashmarks.mcp_sdk_server import close_sdk_server
    from hashmarks.mcp_server import build_server

    tool = "evidence_comparison"
    server = build_server(tmp_path, state_dir=tmp_path / "state", tool_names=(tool,))
    before, after = cases["old"], cases["new"]

    async def compare() -> None:
        reply = await server.call_tool(
            tool, {"before": before, "after": after, "result_mode": "structural"}
        )
        assert isinstance(reply, CallToolResult) and not reply.is_error
        body = reply.content[0]
        assert isinstance(body, TextContent)
        assert (
            json.loads(body.text)
            == reply.structured_content
            == structural_locality_delta(before, after)
        )

    try:
        asyncio.run(compare())
    finally:
        close_sdk_server(server)


def _reseal(packet: _Packet, *, node: bool = True) -> _Packet:
    root = assert_records(packet["nodes"])[0]
    if node:
        root["symbol_evidence_identity"] = locality_identity(
            {
                k: v
                for k, v in root.items()
                if k
                not in {
                    "symbol_id",
                    "symbol_source_identity",
                    "symbol_evidence_identity",
                }
            }
        )
    packet["evidence_identity"] = locality_identity(
        {k: v for k, v in packet.items() if k != "evidence_identity"}
    )
    return packet


@pytest.mark.parametrize(
    "field",
    [
        "caller_reference_bound_complete",
        "exact_callers",
        "exact_caller_count",
        "unresolved_caller_candidates",
    ],
)
def test_missing_inventories_even_at_zero_are_unknown(
    cases: _Cases, field: str
) -> None:
    empty = deepcopy(cases["empty"])
    del assert_records(empty["nodes"])[0][field]
    for left, right in ((cases["old"], _reseal(empty)), (empty, cases["old"])):
        delta = structural_locality_delta(left, right)
        assert delta["comparable"] is True
        comparison = assert_object(delta["caller_delta"])
        assert comparison["comparable"] is False
        assert "added" not in comparison and "removed" not in comparison


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("path", "../bad.py"),
        ("line", True),
        ("line", 0),
        ("line", 999),
        ("source", " "),
        ("observed_call_lines", [3, 3]),
        ("observed_call_lines", [True, 4]),
        ("observed_call_line_count", 2.0),
        ("omitted_call_lines", False),
        ("confidence", None),
    ],
)
def test_malformed_caller_rows_do_not_qualify_after_resealing(
    cases: _Cases, field: str, value: object
) -> None:
    packet = deepcopy(cases["two"])
    root = assert_records(packet["nodes"])[0]
    assert_records(root["exact_callers"])[0][field] = value
    changes = _compare(_reseal(packet), cases["new"])
    assert changes["comparable"] is False
    assert "removed" not in changes


def test_unqualified_binding_or_tampered_node_is_not_a_removal(cases: _Cases) -> None:
    packet = deepcopy(cases["uncertain"])
    root = assert_records(packet["nodes"])[0]
    candidate = assert_records(root["unresolved_caller_candidates"])[0]
    assert_object(candidate["candidate_search"])["truncation"] = "truncated"
    result = _compare(cases["old"], _reseal(packet))
    assert result["incomparability_reasons"] == ["after-caller-candidate-coverage"]
    root["unresolved_caller_candidates"] = []
    result = _compare(cases["old"], _reseal(packet, node=False))
    assert result["incomparability_reasons"] == ["after-caller-node-identity"]
    assert "removed" not in result


def test_dimensions_staleness_and_coverage_remain_independent(cases: _Cases) -> None:
    packet = deepcopy(cases["old"])
    assert_object(packet["dimensions"])["target_exact_caller_count"] = 0
    assert _compare(_reseal(packet), cases["new"])["incomparability_reasons"] == [
        "before-caller-count"
    ]
    stale = deepcopy(cases["old"])
    assert_object(stale["freshness"])["state"] = "stale"
    result = structural_locality_delta(_reseal(stale), cases["new"])
    assert "before-freshness" in assert_array(result["incomparability_reasons"])
    assert "removed" not in assert_object(result["caller_delta"])
    limited = _compare(cases["old"], cases["limited"])
    assert "reference-limit" in assert_array(
        assert_object(limited["after_coverage"])["caller_reference_incomplete_reasons"]
    )


def test_mixed_groups_can_switch_binding_at_shared_lines(cases: _Cases) -> None:
    result = _compare(cases["mixed"], cases["swapped"])
    assert result["added"] == result["removed"] == result["line_changes"] == []
    (change,) = assert_records(result["binding_changes"])
    assert change["before"] == {"exact_lines": [4], "unresolved_lines": [5]}
    assert change["after"] == {"exact_lines": [5], "unresolved_lines": [4]}


@pytest.mark.parametrize("copied_identity", [False, True])
def test_complete_inventories_require_the_same_actual_limit(
    cases: _Cases, copied_identity: bool
) -> None:
    before, after = deepcopy((cases["old"], cases["new_max"]))
    if copied_identity:
        after["measurement_configuration_identity"] = before[
            "measurement_configuration_identity"
        ]
    comparison = _compare(_reseal(before), _reseal(after))
    assert comparison["comparable"] is False
    assert "caller-reference-limit-changed" in assert_array(
        comparison["incomparability_reasons"]
    )
    for side in ("before", "after"):
        assert (
            assert_object(comparison[f"{side}_coverage"])[
                "caller_reference_bound_complete"
            ]
            is True
        )
    assert "added" not in comparison and "removed" not in comparison


def test_reference_limit_accepts_maximum_but_never_out_of_range(cases: _Cases) -> None:
    before, after = deepcopy((cases["old_max"], cases["new_max"]))
    assert _compare(before, after)["comparable"] is True
    for packet in (before, after):
        bounds = assert_object(packet["bounds"])
        bounds["ref_limit_per_symbol"] = 1025
        packet["measurement_configuration_identity"] = locality_identity(
            {"bounds": bounds, "parser_provenance": packet["parser_provenance"]}
        )
        _reseal(packet)
    result = structural_locality_delta(before, after)
    assert result["comparable"] is True
    assert assert_object(result["caller_delta"])["comparable"] is False
