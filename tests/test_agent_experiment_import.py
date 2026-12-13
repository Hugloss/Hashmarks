import hashlib
import json
from pathlib import Path

import pytest

from scripts.agent_evaluation.experiment import (
    ExperimentLane,
    import_native_run,
    load_jsonl,
)


def test_lane_fails_closed_on_unknown_harness() -> None:
    with pytest.raises(ValueError, match="unsupported harness adapter"):
        ExperimentLane("x", "magic-shell-agent", "m", "native")


def test_import_codex_native_jsonl_is_deterministic(tmp_path: Path) -> None:
    p = tmp_path / "events.jsonl"
    p.write_text(
        "\n".join(
            [
                json.dumps({"type": "thread.started", "thread_id": "abc"}),
                json.dumps(
                    {
                        "type": "turn.completed",
                        "usage": {
                            "input_tokens": 10,
                            "output_tokens": 2,
                            "total_tokens": 12,
                        },
                    }
                ),
            ]
        )
        + "\n"
    )
    lane = ExperimentLane("cheap-native", "codex-jsonl", "cheap", "native", "low")
    a = import_native_run(
        lane=lane,
        task_id="t1",
        session_id="s1",
        repository_identity="repo",
        event_path=p,
    )
    b = import_native_run(
        lane=lane,
        task_id="t1",
        session_id="s1",
        repository_identity="repo",
        event_path=p,
    )
    assert a == b
    assert a["native_event_count"] == 2 and a["normalized_event_count"] == 2
    assert a["trace"]["events"][-1]["input_tokens"] == 10
    assert a["trace_identity"].startswith("sha256:")


def test_invalid_jsonl_fails_with_line_number(tmp_path: Path) -> None:
    p = tmp_path / "bad.jsonl"
    p.write_text("{}\nnot-json\n")
    with pytest.raises(ValueError, match="line 2"):
        load_jsonl(p)


def test_import_preserves_distinct_lane_evidence_without_grading(
    tmp_path: Path,
) -> None:
    for name, kind, tokens in (
        ("native", "final_result", 100),
        ("hashmarks", "failure_evidence", 1),
    ):
        path = tmp_path / f"{name}.jsonl"
        raw = (
            json.dumps({"event_type": kind, "input_tokens": tokens}).encode() + b"\r\n"
        )
        path.write_bytes(raw)
        bundle = import_native_run(
            lane=ExperimentLane(name, "generic-jsonl", "model", name),
            task_id="same-task",
            session_id=name,
            repository_identity="repo",
            event_path=path,
        )
        assert bundle["schema"] == "hashmarks.agent-experiment-bundle.v1"
        assert (
            bundle["native_event_sha256"] == "sha256:" + hashlib.sha256(raw).hexdigest()
        )
        assert bundle["lane"]["name"] == name
        (event,) = bundle["trace"]["events"]
        assert event["event_type"] == kind
        assert event["input_tokens"] == tokens
        assert "verified_solution" not in json.dumps(bundle)
