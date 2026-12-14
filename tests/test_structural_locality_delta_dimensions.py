"""Malformed endpoint counters cannot qualify a structural comparison."""

from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path

import pytest
from contract_assertions import assert_array, assert_object, assert_records

from hashmarks.cli import main
from hashmarks.codemap import CodeMap
from hashmarks.codemap.providers import TreeSitterRangeProvider
from hashmarks.codemap.structural_locality_delta import structural_locality_delta
from hashmarks.codemap.structural_locality_model import locality_identity
from hashmarks.evidence_presentation import present_repository_evidence
from hashmarks.mcp_surface import HashmarksMcpSurface


def _seal(packet: dict[str, object]) -> None:
    packet["evidence_identity"] = locality_identity(
        {key: value for key, value in packet.items() if key != "evidence_identity"}
    )


@pytest.fixture(scope="module")
def endpoints(
    tmp_path_factory: pytest.TempPathFactory,
) -> tuple[dict[str, object], dict[str, object]]:
    root = tmp_path_factory.mktemp("delta-dimensions")
    member = root / "example.py"
    member.write_text(
        "def helper():\n    value = 1\n    return value\n"
        "def run():\n    return helper()\n"
    )
    with CodeMap(root, range_provider=TreeSitterRangeProvider(None)) as cm:
        before = cm.structure.locality("example.py::run", max_depth=1)
        member.write_text("def helper(): return 1\ndef run(): return helper()\n")
        after = cm.structure.locality("example.py::run", max_depth=1)
    return before, after


def _selected(
    pair: tuple[dict[str, object], dict[str, object]], endpoint: str
) -> tuple[dict[str, object], ...]:
    return pair if endpoint == "both" else (pair[0 if endpoint == "before" else 1],)


def _assert_unqualified(
    pair: tuple[dict[str, object], dict[str, object]],
) -> dict[str, object]:
    delta = structural_locality_delta(*pair)
    assert delta["comparable"] is False
    assert "dimensions" in assert_array(delta["incomparability_reasons"])
    assert delta["native_relationships_comparable"] is False
    assert "structural-endpoints-incomparable" in assert_array(
        delta["native_relationships_incomparability_reasons"]
    )
    return delta


@pytest.mark.parametrize("endpoint", ["before", "after", "both"])
@pytest.mark.parametrize(
    "value",
    [
        pytest.param(True, id="true"),
        pytest.param(False, id="false"),
        pytest.param(2.0, id="integral-float"),
        pytest.param(2.5, id="fractional-float"),
        pytest.param("2", id="numeric-string"),
        pytest.param(-1, id="negative-count"),
        pytest.param(None, id="null"),
        pytest.param([], id="array"),
        pytest.param({}, id="object"),
    ],
)
def test_invalid_counter_cannot_be_resealed_as_comparable(
    endpoints: tuple[dict[str, object], dict[str, object]],
    endpoint: str,
    value: object,
) -> None:
    pair = deepcopy(endpoints)
    for packet in _selected(pair, endpoint):
        assert_object(packet["dimensions"])["context_lines"] = value
        _seal(packet)
    delta = _assert_unqualified(pair)
    assert "context_lines" not in assert_object(delta["dimension_delta"])
    assert assert_object(delta["dimension_delta"])["symbol_count"] == 0


@pytest.mark.parametrize("endpoint", ["before", "after", "both"])
@pytest.mark.parametrize("shape", ["missing", "empty", "null", "array", "text"])
def test_missing_or_unobserved_dimensions_cannot_be_compared(
    endpoints: tuple[dict[str, object], dict[str, object]],
    endpoint: str,
    shape: str,
) -> None:
    pair = deepcopy(endpoints)
    for packet in _selected(pair, endpoint):
        if shape == "missing":
            del packet["dimensions"]
        else:
            packet["dimensions"] = {
                "empty": {},
                "null": None,
                "array": [],
                "text": "dimensions",
            }[shape]
        _seal(packet)
    assert _assert_unqualified(pair)["dimension_delta"] == {}


@pytest.mark.parametrize("endpoint", ["before", "after"])
@pytest.mark.parametrize("change", ["missing-count", "additional-count"])
def test_field_set_mismatch_cannot_silently_drop_a_measurement(
    endpoints: tuple[dict[str, object], dict[str, object]],
    endpoint: str,
    change: str,
) -> None:
    pair = deepcopy(endpoints)
    packet = _selected(pair, endpoint)[0]
    dimensions = assert_object(packet["dimensions"])
    if change == "missing-count":
        del dimensions["context_lines"]
    else:
        dimensions["additional_observed_count"] = 2
    _seal(packet)
    delta = _assert_unqualified(pair)
    counts = assert_object(delta["dimension_delta"])
    assert counts["symbol_count"] == 0
    assert "additional_observed_count" not in counts
    if change == "missing-count":
        assert "context_lines" not in counts
    else:
        assert counts["context_lines"] == -3


@pytest.mark.parametrize("endpoint", ["before", "after", "both"])
@pytest.mark.parametrize("key", [1, None, False])
def test_mixed_counter_key_types_fail_qualification_without_sorting_errors(
    endpoints: tuple[dict[str, object], dict[str, object]],
    endpoint: str,
    key: int | None,
) -> None:
    pair = deepcopy(endpoints)
    for packet in _selected(pair, endpoint):
        dimensions: dict[object, object] = {
            name: value for name, value in assert_object(packet["dimensions"]).items()
        }
        dimensions[key] = 2
        packet["dimensions"] = dimensions
        # This is not a JSON object and has no canonical sorted JSON identity.
        # The public Python comparison must reject it without a TypeError.
    delta = _assert_unqualified(pair)
    assert assert_object(delta["dimension_delta"])["context_lines"] == -3
    assert assert_object(delta["dimension_delta"])["symbol_count"] == 0


@pytest.mark.parametrize("endpoint", ["before", "after", "both"])
def test_inventory_qualification_cannot_hide_an_independent_bad_counter(
    endpoints: tuple[dict[str, object], dict[str, object]], endpoint: str
) -> None:
    pair = deepcopy(endpoints)
    for packet in _selected(pair, endpoint):
        assert_object(packet["dimensions"]).update(
            context_lines=True, symbol_count=True
        )
        _seal(packet)
    delta = _assert_unqualified(pair)
    reasons = assert_array(delta["incomparability_reasons"])
    labels = ("before", "after") if endpoint == "both" else (endpoint,)
    assert all(f"{label}-symbol-inventory" in reasons for label in labels)
    counts = assert_object(delta["dimension_delta"])
    assert "symbol_count" not in counts
    assert "context_lines" not in counts
    assert counts["verifier_file_count"] == 0


def test_nonnegative_counts_can_have_negative_deltas(
    endpoints: tuple[dict[str, object], dict[str, object]],
) -> None:
    delta = structural_locality_delta(*endpoints)
    assert delta["comparable"] is True
    assert assert_object(delta["dimension_delta"])["context_lines"] == -3
    assert assert_object(delta["dimension_delta"])["unresolved_call_count"] == 0


def test_matching_additional_count_fields_keep_their_values_and_order_independence(
    endpoints: tuple[dict[str, object], dict[str, object]],
) -> None:
    before, after = deepcopy(endpoints)
    assert_object(before["dimensions"])["additional_observed_count"] = 2
    assert_object(after["dimensions"])["additional_observed_count"] = 0
    after["dimensions"] = dict(
        reversed(list(assert_object(after["dimensions"]).items()))
    )
    _seal(before)
    _seal(after)
    delta = structural_locality_delta(before, after)
    assert delta["comparable"] is True
    assert assert_object(delta["dimension_delta"])["additional_observed_count"] == -2


def test_invalid_dimensions_withdraw_native_relationship_comparability(
    endpoints: tuple[dict[str, object], dict[str, object]],
) -> None:
    before, after = deepcopy(endpoints)
    for packet, kind in ((before, "implementation"), (after, "type_definition")):
        packet["native_semantic_relationships"] = {
            "truncated": False,
            "producer_bindings": ["fixture-source-bound-producer"],
            "relationships": [
                {
                    "producer": "fixture-source-bound-producer",
                    "source_symbol": "Impl",
                    "kind": kind,
                    "target_symbol": "Base",
                    "line": 1,
                }
            ],
        }
        _seal(packet)
    control = structural_locality_delta(before, after)
    assert control["native_relationships_comparable"] is True
    assert control["native_relationships_added"]
    assert control["native_relationships_removed"]
    assert_object(after["dimensions"])["context_lines"] = True
    _seal(after)
    delta = structural_locality_delta(before, after)
    assert delta["comparable"] is False
    assert delta["native_relationships_comparable"] is False
    assert delta["native_relationships_added"] == []
    assert delta["native_relationships_removed"] == []
    assert assert_object(delta["dimension_delta"])["symbol_count"] == 0


@pytest.mark.parametrize("value", [True, 2.0, -1, None])
def test_cli_retains_dimension_incomparability(
    endpoints: tuple[dict[str, object], dict[str, object]],
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    value: object,
) -> None:
    before, after = deepcopy(endpoints)
    assert_object(after["dimensions"])["context_lines"] = value
    _seal(after)
    paths = [tmp_path / "before.json", tmp_path / "after.json"]
    for path, packet in zip(paths, (before, after), strict=True):
        path.write_text(json.dumps(packet))
    assert (
        main(
            [
                "--workspace",
                str(tmp_path),
                "structural-locality-delta",
                "--before",
                str(paths[0]),
                "--after",
                str(paths[1]),
            ]
        )
        == 0
    )
    delta = json.loads(capsys.readouterr().out)
    assert delta["comparable"] is False
    assert "dimensions" in delta["incomparability_reasons"]
    assert "context_lines" not in delta["dimension_delta"]
    assert delta["dimension_delta"]["symbol_count"] == 0


@pytest.mark.parametrize("format", ["structured", "compact", "text"])
def test_mcp_keeps_valid_diagnostics_without_projecting_an_observed_change(
    endpoints: tuple[dict[str, object], dict[str, object]],
    tmp_path: Path,
    format: str,
) -> None:
    before, after = deepcopy(endpoints)
    assert_object(after["dimensions"])["context_lines"] = True
    _seal(after)
    surface = HashmarksMcpSurface(str(tmp_path), state_dir=str(tmp_path / "state"))
    try:
        delta = surface.evidence_comparison(before, after)
    finally:
        surface.close()
    assert delta["comparable"] is False
    assert "dimensions" in assert_array(delta["incomparability_reasons"])
    counts = assert_object(delta["dimension_delta"])
    assert "context_lines" not in counts
    assert counts["symbol_count"] == 0
    projection = present_repository_evidence(delta, format=format)
    findings = [
        row
        for group in assert_records(projection["groups"])
        for row in assert_records(group["findings"])
    ]
    assert any(row["kind"] == "structural_endpoints_incomparable" for row in findings)
    assert all(row["assertion"] != "observed_change" for row in findings)


@pytest.mark.parametrize(
    ("field", "value", "reason"),
    [
        ("provider_implementation_identity", None, "provider-implementation"),
        ("provider_implementation_identity", "sha256:bad", "provider-implementation"),
        ("provider_version", "", "provider-version"),
        ("target", None, "target"),
        ("repository_identity", None, "after-repository-identity"),
    ],
)
def test_matching_omissions_cannot_prove_comparison_authority(
    endpoints: tuple[dict[str, object], dict[str, object]],
    field: str,
    value: object,
    reason: str,
) -> None:
    before, after = deepcopy(endpoints)
    for packet in (after,) if field == "repository_identity" else (before, after):
        if value is None:
            del packet[field]
        else:
            packet[field] = value
        _seal(packet)
    delta = structural_locality_delta(before, after)
    assert delta["comparable"] is False
    assert reason in assert_array(delta["incomparability_reasons"])


@pytest.mark.parametrize("stale", [True, 0, "false"])
def test_current_label_cannot_override_contradictory_freshness(
    endpoints: tuple[dict[str, object], dict[str, object]],
    stale: object,
) -> None:
    before, after = deepcopy(endpoints)
    assert_object(after["freshness"])["stale"] = stale
    _seal(after)
    delta = structural_locality_delta(before, after)
    assert delta["comparable"] is False
    assert "after-freshness" in assert_array(delta["incomparability_reasons"])


def test_invalid_bounds_keys_cannot_crash_comparison(
    endpoints: tuple[dict[str, object], dict[str, object]],
) -> None:
    before, after = deepcopy(endpoints)
    after["bounds"] = {**assert_object(after["bounds"]), 1: True}
    delta = structural_locality_delta(before, after)
    assert delta["comparable"] is False
    assert "after-parser-provenance-unqualified" in assert_array(
        delta["incomparability_reasons"]
    )
