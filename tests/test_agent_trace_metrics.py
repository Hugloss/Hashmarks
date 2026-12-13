from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path

import pytest

from scripts.agent_evaluation import metrics_agent_trace as trace_metrics


def _trace(path: Path, mode: str) -> Path:
    path.write_text(
        json.dumps(
            {
                "schema": trace_metrics.TRACE_SCHEMA,
                "task_id": "task-1",
                "task_revision": "task-v1",
                "repository_identity": "sha256:repo",
                "mode": mode,
                "run_id": f"run-{mode}",
                "model_identity": "model-1",
                "model_config_identity": "sha256:model-config",
                "model_input_tokens_source": "runner",
                "model_input_tokens": 100,
                "success": True,
                "patch_correct": True,
                "events": [
                    {
                        "kind": "file_read",
                        "path": "src/owner.py",
                        "bytes": 10,
                        "estimated_tokens": 3,
                        "started_at_ns": 1,
                        "finished_at_ns": 2,
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    return path


@pytest.mark.parametrize(
    ("mutation", "message"),
    [
        (lambda value: value.update(schema="wrong"), "unsupported agent trace schema"),
        (
            lambda value: value.update(mode="wrong"),
            "mode must be baseline or hashmarks",
        ),
        (lambda value: value.update(task_id=""), "task_id must be a non-empty string"),
        (lambda value: value.update(events={}), "events must be a list"),
        (lambda value: value.update(events=[{"kind": 3}]), "invalid trace event"),
        (
            lambda value: value.update(events=[{"kind": "file_read", "bytes": -1}]),
            "bytes must be a non-negative integer",
        ),
        (
            lambda value: value.update(events=[{"kind": "file_read", "paths": [""]}]),
            "paths must be a list of non-empty strings",
        ),
        (
            lambda value: value.update(
                events=[{"kind": "file_read", "started_at_ns": 2, "finished_at_ns": 1}]
            ),
            "finished_at_ns must be >= started_at_ns",
        ),
        (
            lambda value: value.update(model_input_tokens=True),
            "model_input_tokens must be a non-negative integer",
        ),
    ],
)
def test_trace_rejects_malformed_evidence(
    tmp_path: Path, mutation: Callable[[dict[str, object]], None], message: str
) -> None:
    path = _trace(tmp_path / "trace.json", "baseline")
    value = json.loads(path.read_text())
    mutation(value)
    path.write_text(json.dumps(value))

    with pytest.raises(ValueError, match=message):
        trace_metrics.load_trace(path)


def test_reader_preserves_unqualified_historical_trace(tmp_path: Path) -> None:
    path = _trace(tmp_path / "trace.json", "hashmarks")
    value = json.loads(path.read_text())
    value["events"] = [
        {
            "kind": "file_read",
            "path": "src/owner.py",
            "returned_paths": ["src/owner.py"],
            "evidence_paths": ["src/owner.py"],
            "estimated_tokens": 80,
        }
    ]
    value.pop("model_input_tokens")
    value.pop("success")
    value.pop("patch_correct")
    path.write_text(json.dumps(value))

    assert trace_metrics.load_trace(path) == value
