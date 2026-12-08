"""Recomputing transport identities cannot repair contradictory coordinate evidence."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from contract_assertions import assert_object, assert_records

from hashmarks import CodeMap
from hashmarks.codemap.evidence_correlation_replay import validate_correlation_packet
from hashmarks.codemap.repository_observation import evidence_identity


def _observed(
    tmp_path: Path,
    *,
    source: bytes = b"# header\rdef first(): return 1\ndef second(): return 2\n",
    **claims: object,
) -> dict[str, object]:
    (tmp_path / "m.py").write_bytes(source)
    request = [
        {
            "bundle_id": "input",
            "producer": {},
            "scope": {},
            "completeness": "complete",
            "truncation": "complete",
            "anchors": [{"anchor_id": "frame", **claims}],
        }
    ]
    with CodeMap(tmp_path) as repository:
        repository.index.sync()
        observed = repository.correlation.observe(request, include_relationships=False)
    packet = json.loads(json.dumps(observed))
    validate_correlation_packet(packet, label="control")
    return packet


def _anchor(packet: dict[str, object]) -> dict[str, object]:
    (bundle,) = assert_records(packet["bundles"])
    (anchor,) = assert_records(bundle["anchors"])
    return anchor


def _binding(packet: dict[str, object]) -> dict[str, object]:
    (binding,) = assert_records(
        assert_object(packet["repository_evidence"])["bindings"]
    )
    return binding


def _resign(packet: dict[str, object]) -> None:
    binding = _binding(packet)
    observation = evidence_identity(
        "hashmarks.repository-evidence-binding-observation.v1",
        {
            key: binding[key]
            for key in ("binding_id", "evidence", "dependencies", "relationships")
        },
    )
    binding["binding_observation_identity"] = observation
    assert_object(_anchor(packet)["repository_evidence"])[
        "binding_observation_identity"
    ] = observation
    repository = assert_object(packet["repository_evidence"])
    repository["bindings_identity"] = evidence_identity(
        str(repository["schema"]),
        {key: value for key, value in repository.items() if key != "bindings_identity"},
    )
    packet["correlation_identity"] = evidence_identity(
        str(packet["schema"]),
        {key: value for key, value in packet.items() if key != "correlation_identity"},
    )


@pytest.mark.parametrize("basis", [None, "guessed"])
def test_python_symbol_span_digest_requires_an_observed_line_basis(
    tmp_path: Path, basis: str | None
) -> None:
    packet = _observed(tmp_path, symbol="m.py::first")
    (row,) = assert_records(_binding(packet)["evidence"])
    assert row["line_basis"] == "python-universal"
    if basis is None:
        del row["line_basis"]
    else:
        row["line_basis"] = basis
    _resign(packet)
    with pytest.raises(ValueError, match="Python symbol-line"):
        validate_correlation_packet(packet, label="previous")


@pytest.mark.parametrize("interval", [None, [3], [True, 3], [3, 4], [2, 2]])
def test_python_line_selection_rejects_missing_or_contradictory_interval(
    tmp_path: Path, interval: object
) -> None:
    packet = _observed(tmp_path, path="m.py", line=2)
    (row,) = assert_records(_binding(packet)["evidence"])
    assert row["python_symbol_lines"] == [3, 3]
    assert (
        assert_object(assert_object(_anchor(packet)["resolution"])["symbol"])["name"]
        == "second"
    )
    if interval is None:
        del row["python_symbol_lines"]
    else:
        row["python_symbol_lines"] = interval
    _resign(packet)
    with pytest.raises(ValueError, match="Python (line|symbol-line)"):
        validate_correlation_packet(packet, label="previous")


def test_replayed_line_symbol_conflict_requires_disjoint_symbol(
    tmp_path: Path,
) -> None:
    packet = _observed(tmp_path, path="m.py", line=2, symbol="first")
    resolution = assert_object(_anchor(packet)["resolution"])
    assert resolution["reason"] == "symbol-does-not-contain-claimed-line"
    (candidate,) = assert_records(resolution["candidates"])
    candidate.update(start_line=3, end_line=3)
    _resign(packet)
    with pytest.raises(ValueError, match="mapped Python line"):
        validate_correlation_packet(packet, label="previous")


@pytest.mark.parametrize(
    ("source", "expected_reason"),
    [
        (
            b"# header\rdef first(): return 1\n",
            "physical-line-spans-python-syntax-lines",
        ),
        (b"\xff\n", "claimed-line-not-observed"),
    ],
)
def test_unqualified_python_line_cannot_replay_complete_symbol_coverage(
    tmp_path: Path, source: bytes, expected_reason: str
) -> None:
    packet = _observed(tmp_path, source=source, path="m.py", line=1)
    resolution = assert_object(_anchor(packet)["resolution"])
    assert resolution["reason"] == expected_reason
    assert resolution["candidate_completeness"] == "unknown"
    resolution["candidate_completeness"] = "complete"
    _resign(packet)
    with pytest.raises(ValueError, match="Python line mapping mismatch"):
        validate_correlation_packet(packet, label="previous")


@pytest.mark.parametrize(
    ("claim", "message"),
    [
        ("m.py::first", "differs from its exact ID"),
        ("first", "differs from its claim"),
    ],
)
def test_replayed_claim_must_still_name_the_selected_symbol(
    tmp_path: Path, claim: str, message: str
) -> None:
    packet = _observed(tmp_path, symbol=claim)
    resolution = assert_object(_anchor(packet)["resolution"])
    assert_object(resolution["symbol"]).update(name="second", qualname="second")
    (candidate,) = assert_records(resolution["candidates"])
    candidate.update(name="second", qualname="second")
    _resign(packet)
    with pytest.raises(ValueError, match=message):
        validate_correlation_packet(packet, label="previous")
