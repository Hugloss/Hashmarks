"""Import native JSONL evidence into the historical ungraded bundle format."""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass
from typing import TYPE_CHECKING, Any

from .adapters import adapter

if TYPE_CHECKING:
    from pathlib import Path

BUNDLE_SCHEMA = "hashmarks.agent-experiment-bundle.v1"


def _digest(value: object) -> str:
    raw = json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode()
    return "sha256:" + hashlib.sha256(raw).hexdigest()


@dataclass(frozen=True)
class ExperimentLane:
    name: str
    harness: str
    model: str
    strategy: str
    reasoning_effort: str | None = None

    def __post_init__(self) -> None:
        if self.strategy not in {"native", "hashmarks", "selective-scout"}:
            raise ValueError("unsupported experiment strategy")
        adapter(self.harness)  # fail closed on unsupported harnesses


def load_jsonl(path: Path) -> list[dict[str, Any]]:
    return _parse_jsonl(path.read_bytes())


def _parse_jsonl(raw: bytes) -> list[dict[str, Any]]:
    events = []
    for number, line in enumerate(raw.decode("utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            value = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ValueError(f"invalid JSONL at line {number}: {exc.msg}") from exc
        if not isinstance(value, dict):
            raise ValueError(f"JSONL event at line {number} must be an object")
        events.append(value)
    return events


def import_native_run(
    *,
    lane: ExperimentLane,
    task_id: str,
    session_id: str,
    repository_identity: str | None,
    event_path: Path,
) -> dict[str, Any]:
    raw = event_path.read_bytes()
    native = _parse_jsonl(raw)
    normalized = adapter(lane.harness).normalize_events(
        native,
        session_id=session_id,
        task_id=task_id,
        repository_identity=repository_identity,
    )
    trace = {
        "schema": "hashmarks.agent-event-trace.v1",
        "session_id": session_id,
        "task_id": task_id,
        "repository_identity": repository_identity,
        "actor_model": "external-agent-owns-solution/hashmarks-normalizes-evidence",
        "events": normalized,
    }
    return {
        "schema": BUNDLE_SCHEMA,
        "lane": asdict(lane),
        "native_event_sha256": "sha256:" + hashlib.sha256(raw).hexdigest(),
        "native_event_count": len(native),
        "normalized_event_count": len(normalized),
        "trace": trace,
        "trace_identity": _digest(trace),
    }
