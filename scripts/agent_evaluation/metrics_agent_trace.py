"""Read historical v2 navigation traces without qualifying agent outcomes."""

from __future__ import annotations

import json
from pathlib import Path
from typing import NotRequired, TypedDict, TypeGuard

TRACE_SCHEMA = "hashmarks.agent-trace.v2"


class TraceEvent(TypedDict):
    kind: str
    path: NotRequired[str]
    paths: NotRequired[list[str]]
    returned_paths: NotRequired[list[str]]
    evidence_paths: NotRequired[list[str]]
    bytes: NotRequired[int]
    estimated_tokens: NotRequired[int]
    model_input_tokens: NotRequired[int]
    started_at_ns: NotRequired[int]
    finished_at_ns: NotRequired[int]
    query: NotRequired[object]
    fallback: NotRequired[object]


class TraceDocument(TypedDict):
    schema: str
    mode: str
    task_id: str
    events: list[TraceEvent]
    model_input_tokens: NotRequired[int | None]
    success: NotRequired[bool]
    patch_correct: NotRequired[bool]
    run_id: NotRequired[object]
    repository_identity: NotRequired[object]
    task_revision: NotRequired[object]
    model_identity: NotRequired[object]
    model_config_identity: NotRequired[object]
    model_input_tokens_source: NotRequired[object]


def _validate_trace_event(event: object, path: Path) -> TypeGuard[TraceEvent]:
    if not isinstance(event, dict) or not isinstance(event.get("kind"), str):
        raise ValueError(f"invalid trace event: {path}")
    for field in (
        "bytes",
        "estimated_tokens",
        "model_input_tokens",
        "started_at_ns",
        "finished_at_ns",
    ):
        if field in event and (
            not isinstance(event[field], int)
            or isinstance(event[field], bool)
            or event[field] < 0
        ):
            raise ValueError(f"{field} must be a non-negative integer: {path}")
    for field in ("paths", "returned_paths", "evidence_paths"):
        if field in event and (
            not isinstance(event[field], list)
            or any(
                not isinstance(item, str) or not item.strip() for item in event[field]
            )
        ):
            raise ValueError(f"{field} must be a list of non-empty strings: {path}")
    if "path" in event and (
        not isinstance(event["path"], str) or not event["path"].strip()
    ):
        raise ValueError(f"path must be a non-empty string: {path}")
    if (
        "started_at_ns" in event
        and "finished_at_ns" in event
        and event["finished_at_ns"] < event["started_at_ns"]
    ):
        raise ValueError(f"finished_at_ns must be >= started_at_ns: {path}")
    return True


def _validate_exact_model_tokens(value: object, path: Path) -> None:
    if value is not None and (
        not isinstance(value, int) or isinstance(value, bool) or value < 0
    ):
        raise ValueError(f"model_input_tokens must be a non-negative integer: {path}")


def _validate_trace_document(value: object, path: Path) -> TypeGuard[TraceDocument]:
    if not isinstance(value, dict) or value.get("schema") != TRACE_SCHEMA:
        raise ValueError(f"unsupported agent trace schema: {path}")
    if value.get("mode") not in {"baseline", "hashmarks"}:
        raise ValueError(f"trace mode must be baseline or hashmarks: {path}")
    task_id = value.get("task_id")
    if not isinstance(task_id, str) or not task_id.strip():
        raise ValueError(f"trace task_id must be a non-empty string: {path}")
    for field in ("success", "patch_correct"):
        if field in value and not isinstance(value[field], bool):
            raise ValueError(f"trace {field} must be a boolean when present: {path}")
    events = value.get("events")
    if not isinstance(events, list):
        raise ValueError(f"trace events must be a list: {path}")
    if not all(_validate_trace_event(event, path) for event in events):
        raise ValueError(f"invalid trace event: {path}")
    _validate_exact_model_tokens(value.get("model_input_tokens"), path)
    return True


def load_trace(path: Path) -> TraceDocument:
    value: object = json.loads(path.read_text(encoding="utf-8"))
    if not _validate_trace_document(value, path):
        raise ValueError(f"invalid agent trace: {path}")
    return value


if __name__ == "__main__":
    raise SystemExit("Trace comparison has retired. Use EvalShot for new evaluations.")
