"""Shared presentation contexts must recover the same bounded producer evidence."""

import json
from pathlib import Path

import pytest
from contract_assertions import assert_records, assert_text

from hashmarks import CodeMap
from hashmarks.codemap.evidence_profiles import EVIDENCE_PROFILE_SCHEMA
from hashmarks.codemap.repository_delta import REPOSITORY_SNAPSHOT_SCHEMA
from hashmarks.evidence_presentation import (
    _Projection,
    expand_presentation_contexts,
    present_repository_evidence,
)
from hashmarks.evidence_presentation_conformance import validate_evidence_presentation
from hashmarks.operation_contract import operation_schema
from hashmarks.verification_collection import COLLECTION_REPORT_SCHEMA


def _wire(value: object) -> bytes:
    return json.dumps(
        value, ensure_ascii=False, separators=(",", ":"), allow_nan=False
    ).encode()


def _assert_same_projection(
    packet: dict[str, object], expanded: dict[str, object]
) -> None:
    plain = _Projection(5, share_context=False)
    assert plain.project(packet)
    assert _wire(expanded["source_context"]) == _wire(plain.contexts)
    assert _wire(expanded["unprojected_sections"]) == _wire(plain.unprojected)
    groups = assert_records(expanded["groups"])
    assert [group["family"] for group in groups] == [
        family for family, rows in plain.grouped.items() if rows
    ]
    for group in groups:
        family = assert_text(group["family"])
        count = plain.counts[family]
        assert group["count_observed_in_packet"] == count
        assert group["omitted_from_presentation"] == count - len(plain.grouped[family])
        assert _wire(group["findings"]) == _wire(plain.grouped[family])


def test_changed_set_shares_supplied_collection_without_dropping_evidence(
    tmp_path: Path,
) -> None:
    root = tmp_path / "repo"
    path = "tests/test_a.py"
    (root / "tests").mkdir(parents=True)
    (root / path).write_text("def test_a(): pass\n", encoding="utf-8")
    report = {
        "schema": COLLECTION_REPORT_SCHEMA,
        "selection_kind": "native-collected",
        "producer": {"name": "synthetic", "version": "1"},
        "provenance": {"report_id": "one"},
        "scope": {"paths": [path]},
        "status": "succeeded",
        "completeness": "unknown",
        "truncation": "unknown",
        "members": [
            {"path": path, "test_symbol": f"test_a[case-{index:04d}]"}
            for index in range(100)
        ],
        "inputs": [{"path": path, "member_revision": None}],
    }
    with CodeMap(root, state_dir=tmp_path / "state") as repository:
        repository.index.sync()
        packet = repository.verification.changed_set([path], collection_report=report)
    native = _wire(packet)
    compact = _wire(present_repository_evidence(packet, format="compact"))
    expanded = expand_presentation_contexts(json.loads(compact))
    _assert_same_projection(packet, expanded)
    assert _wire(packet) == native
    assert any(group["omitted_from_presentation"] for group in expanded["groups"])
    assert compact.count(_wire(packet["collection"])) == 1
    assert len(compact) < 2 * len(native)
    assert 10 * len(compact) < len(_wire(expanded))
    context = expanded["groups"][0]["findings"][0]["source_context"]
    assert context["collection"]["report"]["completeness"] == "unknown"
    assert context["negative_evidence_admissible"] is False
    context["collection"]["report"]["completeness"] = "mutated"
    root_details = expanded["source_context"][0]["details"]
    assert root_details["collection"]["report"]["completeness"] == "unknown"


def test_nested_producer_overrides_keep_typed_values_and_explicit_nulls() -> None:
    packet: dict[str, object] = {
        "schema": EVIDENCE_PROFILE_SCHEMA,
        "profile": "audit",
        "producer_identity": "sha256:" + "a" * 64,
        "coverage": {"producer": "x" * 64, "observed": [0]},
        "freshness": {"state": "current", "basis": "x" * 64},
        "evidence": {
            "snapshot": {
                "schema": REPOSITORY_SNAPSHOT_SCHEMA,
                "coverage": {"producer": "x" * 64, "observed": [False]},
                "freshness": None,
                "paths": {"sample.py": {"member_state": "unknown"}},
            }
        },
    }
    view = present_repository_evidence(packet)
    payload = _wire(view)
    restored = expand_presentation_contexts(view)
    assert _wire(view) == payload
    _assert_same_projection(packet, restored)
    child = restored["source_context"][1]["details"]
    assert child["coverage"]["observed"][0] is False
    assert child["freshness"] is None
    assert child["producer_identity"] == packet["producer_identity"]
    assert _wire(expand_presentation_contexts(restored)) == _wire(restored)


def test_context_sharing_is_independent_of_json_object_key_order() -> None:
    repository = {"source_identity": "a" * 64, "repository_identity": "b" * 64}
    packet = {
        "schema": EVIDENCE_PROFILE_SCHEMA,
        "profile": "standard",
        "repository": repository,
        "evidence": {
            "repository": dict(reversed(repository.items())),
            "paths": {"sample.py": {"member_state": "unknown"}},
        },
    }
    sorted_packet = json.loads(json.dumps(packet, sort_keys=True))
    for mode in ("compact", "text"):
        assert present_repository_evidence(
            packet, format=mode
        ) == present_repository_evidence(sorted_packet, format=mode)


def test_text_preserves_shared_incomparability_reasons_in_summary() -> None:
    reasons = ["different-provider-or-insufficient-source-qualification"]
    packet = {
        "schema": operation_schema("evidence_comparison", "relationships"),
        "target": "sample.py::Subject",
        "comparable": False,
        "incomparability_reasons": reasons,
    }
    view = present_repository_evidence(packet, format="text")
    assert f"Reasons: {json.dumps(reasons)}" in assert_text(view["text"]).splitlines()


def test_expansion_rejects_non_root_pointers() -> None:
    packet = {
        "schema": operation_schema("find"),
        "producer_identity": "sha256:" + "b" * 64,
        "results": [{"path": "sample.py"}],
    }
    view = present_repository_evidence(packet)
    assert validate_evidence_presentation(packet, view)["valid"] is True
    group = assert_records(view["groups"])[0]
    finding = assert_records(group["findings"])[0]
    assert finding["source_context_ref"] == "/source_context/0/details"
    finding["source_context_ref"] = "/groups/0/findings/0/details"
    with pytest.raises(ValueError):
        expand_presentation_contexts(view)
    with pytest.raises(ValueError, match="differs from native"):
        validate_evidence_presentation(packet, view)
