from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest
from contract_assertions import (
    assert_array,
    assert_integer,
    assert_object,
    assert_records,
    assert_text,
)

from hashmarks.codemap.repository_intelligence_query import repository_query_response
from hashmarks.mcp_contract import mcp_projection_summary
from scripts.agent_evaluation.agent_evidence_format_study import (
    audit_captures,
    emit_trials,
    exported_response_utf8_bytes,
    main,
    trial_identity,
)


def _manifest() -> dict[str, object]:
    packet = {
        "schema": "hashmarks.repository-intelligence-delta.v1",
        "delta_identity": "fixture:delta",
        "semantic": {
            "possible_symbol_moves": [{"name": "move", "from": "a.py", "to": "b.py"}]
        },
    }
    return {
        "cases": [
            {
                "id": "candidate-not-move",
                "prompt": "Was this source move proven?",
                "operation": "repository_intelligence_query",
                "result_mode": "default",
                "packet": repository_query_response("delta", packet),
            }
        ]
    }


def test_production_study_uses_exact_live_query_envelopes_without_oracle_leak() -> None:
    manifest = _manifest()
    assert_records(manifest["cases"])[0]["oracle"] = "not-proven"
    trials = emit_trials(manifest)
    assert trials == emit_trials(manifest)
    assert len(trials) == 4
    assert len({row["prompt"] for row in trials}) == 1
    assert all("oracle" not in json.dumps(row) for row in trials)
    native = assert_object(assert_records(manifest["cases"])[0]["packet"])
    for trial, format in zip(
        trials, ("none", "structured", "compact", "text"), strict=True
    ):
        assert trial["tool_response"] == repository_query_response(
            "delta", assert_object(native["result"]), presentation=format
        )
        assert trial["study_axis"] == "production-response"
    presentation = assert_object(
        assert_object(trials[1]["tool_response"])["presentation"]
    )
    group = assert_records(presentation["groups"])[0]
    finding = assert_records(group["findings"])[0]
    assert finding["assertion"] == "candidate_correspondence"


def test_encoding_only_keeps_identical_facts_and_qualifications() -> None:
    trials = emit_trials(_manifest(), axis="encoding-only")
    assert len(trials) == 3
    assert json.loads(assert_text(trials[0]["tool_response"])) == json.loads(
        assert_text(trials[1]["tool_response"])
    )
    for trial in trials:
        assert "candidate_correspondence" in assert_text(trial["tool_response"])
        assert "fixture:delta" in assert_text(trial["tool_response"])
        assert "projection-only" in assert_text(trial["tool_response"])
        assert "a.py" in assert_text(trial["tool_response"]) and "b.py" in assert_text(
            trial["tool_response"]
        )


def test_export_requires_unique_cases_and_production_operation() -> None:
    with pytest.raises(ValueError, match="unique"):
        emit_trials({"cases": assert_records(_manifest()["cases"]) * 2})
    with pytest.raises(ValueError, match="operation and result_mode"):
        manifest = _manifest()
        assert_records(manifest["cases"])[0].pop("operation")
        emit_trials(manifest)


def test_format_cli_emits_frozen_trials_and_refuses_legacy_grades(
    tmp_path: Path,
) -> None:
    source = tmp_path / "input.json"
    target = tmp_path / "trials.jsonl"
    source.write_text(json.dumps(_manifest()))
    args = ["--input", str(source), "--output", str(target)]
    assert main(["emit", *args]) == 0
    frozen = target.read_bytes()
    assert [json.loads(row) for row in frozen.splitlines()] == emit_trials(_manifest())
    source.write_text('[{"case_id":"candidate-not-move","correct":true}]')
    with pytest.raises(SystemExit) as exc:
        main(["summarize", *args])
    assert exc.value.code == 2
    assert target.read_bytes() == frozen


def test_changed_prompt_binds_new_trials_and_rejects_stale_captures() -> None:
    manifest = _manifest()
    original = emit_trials(manifest)
    assert_records(manifest["cases"])[0]["prompt"] = "Which move is unconfirmed?"
    changed = emit_trials(manifest)
    assert {row["trial_identity"] for row in original}.isdisjoint(
        row["trial_identity"] for row in changed
    )
    with pytest.raises(ValueError, match="trial identity mismatch"):
        audit_captures([_host_capture(original[0])], trials=changed, models=["model-x"])


def _host_capture(
    trial: dict[str, object], *, model: str = "model-x"
) -> dict[str, object]:
    response = trial["tool_response"]
    visible = (
        response
        if isinstance(response, str)
        else json.dumps(response, sort_keys=True, ensure_ascii=False)
    )
    return {
        "case_id": trial["case_id"],
        "model": model,
        "variant": trial["variant"],
        "trial_identity": trial["trial_identity"],
        "model_visible_response": visible,
    }


def test_exported_trials_are_reproducibly_bound_without_leaking_oracles() -> None:
    manifest = _manifest()
    assert_records(manifest["cases"])[0]["oracle"] = "never export answer"
    trials = emit_trials(manifest)
    assert all(t["trial_identity"] == trial_identity(t) for t in trials)
    assert len({t["trial_identity"] for t in trials}) == len(trials)
    assert trials == emit_trials(manifest)
    assert all("never export answer" not in json.dumps(t) for t in trials)
    mutated = copy.deepcopy(trials)
    assert_object(assert_object(mutated[0]["tool_response"])["result"])[
        "delta_identity"
    ] = "tampered"
    with pytest.raises(ValueError, match="trial identity mismatch"):
        audit_captures([], trials=mutated, models=["model-x"])


@pytest.mark.parametrize("axis", ["production-response", "encoding-only"])
def test_capture_equivalence_requires_same_frozen_trial_and_actual_content(
    axis: str,
) -> None:
    trials = emit_trials(_manifest(), axis=axis)
    captures = [_host_capture(t) for t in trials]
    qualified = audit_captures(trials=trials, models=["model-x"], captures=captures)
    assert qualified["content_equivalent_captures"] == len(trials)
    assert qualified["observed_captures"] == len(trials)
    assert qualified["host_authenticity_proven"] is False
    assert qualified["content_mismatches"] == []
    assert all(
        assert_text(item["model_visible_sha256"]).startswith("sha256:")
        for item in assert_records(qualified["capture_digests"])
    )

    contaminated = copy.deepcopy(captures)
    contaminated[0]["model_visible_response"] = "wrong payload"
    rejected = audit_captures(trials=trials, models=["model-x"], captures=contaminated)
    assert rejected["content_mismatches"] == [
        {
            "case_id": trials[0]["case_id"],
            "model": "model-x",
            "variant": trials[0]["variant"],
        }
    ]


def test_missing_host_captures_do_not_turn_into_measured_absence() -> None:
    trials = emit_trials(_manifest())
    observed = audit_captures(
        [_host_capture(t) for t in trials[1:]],
        trials=trials,
        models=["model-x", "model-y"],
    )
    assert observed["expected_captures"] == 2 * len(trials)
    assert observed["observed_captures"] == len(trials) - 1
    assert len(assert_array(observed["missing_captures"])) == len(trials) + 1


def test_captures_fail_on_forged_trial_duplicates_and_unexpected_models() -> None:
    trials = emit_trials(_manifest())
    valid = _host_capture(trials[0])
    cases = [
        ([{**valid, "trial_identity": "sha256:forged"}], "identity mismatch"),
        ([valid, valid], "duplicate host capture"),
        ([{**valid, "model": "unknown-model"}], "unexpected host capture"),
        ([{**valid, "model_visible_response": False}], "must be a string"),
        ([{**valid, "model_visible_response": "x" * 1_048_577}], "byte limit"),
    ]
    for captures, message in cases:
        with pytest.raises(ValueError, match=message):
            audit_captures(
                trials=trials,
                models=["model-x"],
                captures=captures,
            )


def test_encoding_capture_checks_exact_text_not_only_equivalent_json() -> None:
    trials = emit_trials(_manifest(), axis="encoding-only")
    captures = [_host_capture(t) for t in trials]
    formatted_json = captures[1]["model_visible_response"]
    captures[1]["model_visible_response"] = json.dumps(
        json.loads(assert_text(formatted_json))
    )
    assert captures[1]["model_visible_response"] != formatted_json
    summary = audit_captures(trials=trials, models=["model-x"], captures=captures)
    assert summary["content_equivalent_captures"] == len(trials) - 1


def _projection(names: tuple[str, ...] = ("find",)) -> dict[str, object]:
    return mcp_projection_summary({"contract_identity": "sha256:" + "a" * 64}, names)


def _projected_trials(axis: str = "production-response") -> list[dict[str, object]]:
    manifest = _manifest()
    manifest["mcp_projection"] = _projection(("find", "task_evidence"))
    return emit_trials(manifest, axis=axis)


def _projected_capture(trial: dict[str, object]) -> dict[str, object]:
    capture = _host_capture(trial)
    projection = assert_object(trial["mcp_projection"])
    return {
        **capture,
        "observed_tools": projection["tools"],
        "observed_contract_identity": projection["source_contract_identity"],
        "observed_projection_identity": projection["projection_identity"],
    }


@pytest.mark.parametrize("axis", ["production-response", "encoding-only"])
def test_projection_is_frozen_in_each_format_arm_without_oracle_leak(axis: str) -> None:
    manifest = _manifest()
    assert_records(manifest["cases"])[0]["oracle"] = "private answer"
    manifest["mcp_projection"] = _projection(("find", "task_evidence"))
    trials = emit_trials(manifest, axis=axis)
    assert len(trials) == (4 if axis == "production-response" else 3)
    assert all(row["mcp_projection"] == manifest["mcp_projection"] for row in trials)
    assert all(row["trial_identity"] == trial_identity(row) for row in trials)
    assert all("private answer" not in json.dumps(row) for row in trials)
    assert len({row["trial_identity"] for row in trials}) == len(trials)
    assert all(
        "mcp_projection" not in row["tool_response"]
        for row in trials
        if isinstance(row["tool_response"], dict)
    )
    different = copy.deepcopy(trials[0])
    different["mcp_projection"] = _projection(("task_evidence",))
    assert trial_identity(different) != trials[0]["trial_identity"]


@pytest.mark.parametrize("axis", ["production-response", "encoding-only"])
def test_model_visible_tool_catalog_qualifies_only_matching_projection(
    axis: str,
) -> None:
    trials = _projected_trials(axis)
    captures = [_projected_capture(trial) for trial in trials]
    result = audit_captures(trials=trials, models=["model-x"], captures=captures)
    assert result["projection_equivalent_captures"] == len(trials)
    assert result["projection_catalog_mismatches"] == []
    altered = copy.deepcopy(captures)
    altered[0]["observed_tools"] = ["find", "task_evidence", "structural_locality"]
    rejected = audit_captures(trials=trials, models=["model-x"], captures=altered)
    assert rejected["content_equivalent_captures"] == len(trials)
    assert rejected["content_mismatches"] == []
    assert rejected["projection_equivalent_captures"] == len(trials) - 1
    assert rejected["projection_catalog_mismatches"] == [
        {
            "case_id": trials[0]["case_id"],
            "model": "model-x",
            "variant": trials[0]["variant"],
        }
    ]


def test_missing_or_foreign_host_projection_reports_mismatch() -> None:
    trials = _projected_trials()
    for update in (
        {"observed_tools": None},
        {"observed_contract_identity": "sha256:" + "b" * 64},
        {"observed_projection_identity": "sha256:" + "c" * 64},
        {
            "observed_tools": list(
                reversed(
                    assert_array(assert_object(trials[0]["mcp_projection"])["tools"])
                )
            )
        },
    ):
        captures = [_projected_capture(trial) for trial in trials]
        captures[0].update(update)
        result = audit_captures(trials=trials, models=["model-x"], captures=captures)
        assert result["projection_catalog_mismatches"]
    with pytest.raises(ValueError, match="observed_tools"):
        captures = [_projected_capture(trial) for trial in trials]
        captures[0]["observed_tools"] = "find"
        audit_captures(trials=trials, models=["model-x"], captures=captures)


def test_projection_manifest_rejects_unknown_tools_reordering_and_forgery() -> None:
    invalid = [
        {"tools": []},
        {"tools": ["invented_tool"]},
        {"tools": ["find", "find"]},
        {"tools": ["task_evidence", "find"]},
        {"source_contract_identity": "not-a-sha256"},
        {"projection_identity": "sha256:wrong"},
        {"instructions": "consumer override"},
    ]
    for changes in invalid:
        manifest = _manifest()
        manifest["mcp_projection"] = {
            **_projection(("find", "task_evidence")),
            **changes,
        }
        with pytest.raises(ValueError):
            emit_trials(manifest)
    manifest = _manifest()
    manifest["mcp_projection"] = None
    with pytest.raises(ValueError, match="must be an object"):
        emit_trials(manifest)


def test_mixed_projection_or_changed_trial_identity_rejected_before_capture_audit() -> (
    None
):
    trials = _projected_trials()
    tampered = copy.deepcopy(trials)
    assert_object(tampered[0]["mcp_projection"])["instructions"] = "overridden"
    tampered[0]["trial_identity"] = trial_identity(tampered[0])
    with pytest.raises(ValueError, match="canonical"):
        audit_captures([], trials=tampered, models=["model-x"])
    mixed = copy.deepcopy(trials)
    mixed[0].pop("mcp_projection")
    mixed[0]["trial_identity"] = trial_identity(mixed[0])
    with pytest.raises(ValueError, match="one fixed MCP tool projection"):
        audit_captures([], trials=mixed, models=["model-x"])
    different = copy.deepcopy(trials)
    different[0]["mcp_projection"] = _projection(("find",))
    different[0]["trial_identity"] = trial_identity(different[0])
    with pytest.raises(ValueError, match="one fixed MCP tool projection"):
        audit_captures([], trials=different, models=["model-x"])


def test_legacy_trial_without_projection_keeps_unqualified_catalog_authority() -> None:
    trials = emit_trials(_manifest())
    result = audit_captures(
        trials=trials,
        models=["model-x"],
        captures=[_host_capture(trial) for trial in trials],
    )
    assert result["projection_equivalent_captures"] is None
    assert result["projection_catalog_mismatches"] == []
    assert all(
        item["projection_equivalent"] is None
        for item in assert_records(result["capture_digests"])
    )


def test_exported_sizes_and_captured_model_bytes_are_distinct_authorities() -> None:
    trials = emit_trials(_manifest())
    for trial in trials:
        expected = exported_response_utf8_bytes(trial["tool_response"])
        assert trial["exported_response_utf8_bytes"] == expected
        assert expected > 0

    captures = []
    for trial in trials:
        visible = json.dumps(
            trial["tool_response"], sort_keys=True, ensure_ascii=False, indent=2
        )
        captures.append(
            {
                "case_id": trial["case_id"],
                "model": "model-x",
                "variant": trial["variant"],
                "trial_identity": trial["trial_identity"],
                "model_visible_response": visible,
            }
        )
    report = audit_captures(trials=trials, models=["model-x"], captures=captures)
    rows = assert_records(report["capture_digests"])
    assert len(rows) == len(trials)
    for trial, captured, row in zip(trials, captures, rows, strict=True):
        assert row["model_visible_utf8_bytes"] == len(
            assert_text(captured["model_visible_response"]).encode("utf-8")
        )
        assert (
            row["exported_response_utf8_bytes"] == trial["exported_response_utf8_bytes"]
        )
        assert row["content_equivalent"] is True
    assert report["authority"] == ("consumer-supplied-capture-content-only")


def test_forged_exported_byte_measurement_rejected() -> None:
    trials = emit_trials(_manifest())
    corrupted = copy.deepcopy(trials)
    corrupted[0]["exported_response_utf8_bytes"] = (
        assert_integer(corrupted[0]["exported_response_utf8_bytes"]) + 1
    )
    with pytest.raises(ValueError, match="byte size mismatch"):
        audit_captures([], trials=corrupted, models=["model-x"])


@pytest.mark.parametrize("invalid", [None, True, False, 1.0, -1, "12"])
def test_supplied_byte_counts_are_checked_even_when_null(invalid: object) -> None:
    trials = emit_trials(_manifest())
    trials[0]["exported_response_utf8_bytes"] = invalid
    with pytest.raises(ValueError, match="byte size mismatch"):
        audit_captures([], trials=trials, models=["model-x"])


def test_legacy_omitted_byte_count_remains_accepted() -> None:
    trials = emit_trials(_manifest())
    for trial in trials:
        trial.pop("exported_response_utf8_bytes")
    assert audit_captures([], trials=trials, models=["model-x"])[
        "expected_captures"
    ] == len(trials)


@pytest.mark.parametrize(
    ("response", "expected"),
    [
        ("räkna😀\n", b"r\xc3\xa4kna\xf0\x9f\x98\x80\n"),
        ({"message": "räkna😀"}, b'{"message":"r\xc3\xa4kna\xf0\x9f\x98\x80"}'),
        ({"message": 'line\n"quote"'}, b'{"message":"line\\n\\"quote\\""}'),
    ],
)
def test_exported_size_matches_literal_utf8_bytes(
    response: object, expected: bytes
) -> None:
    assert exported_response_utf8_bytes(response) == len(expected)


@pytest.mark.parametrize(
    "replacement",
    ['"supported": 1', '"supported": false, "supported": true'],
)
def test_capture_rejects_type_drift_and_duplicate_nested_keys(
    replacement: str,
) -> None:
    trials = emit_trials(_manifest())
    capture = _host_capture(trials[1])
    visible = assert_text(capture["model_visible_response"])
    assert '"supported": true' in visible
    capture["model_visible_response"] = visible.replace(
        '"supported": true', replacement
    )
    audit = audit_captures([capture], trials=trials, models=["model-x"])
    assert audit["content_equivalent_captures"] == 0
    assert assert_records(audit["capture_digests"])[0]["content_equivalent"] is False
