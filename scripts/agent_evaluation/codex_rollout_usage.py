from __future__ import annotations

import argparse
import json
import logging
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from hashmarks._command_output import log_command_output

logger = logging.getLogger(__name__)

FIELDS = (
    "input_tokens",
    "cached_input_tokens",
    "output_tokens",
    "reasoning_output_tokens",
    "total_tokens",
)


def _unique_record(pairs: list[tuple[str, object]]) -> dict[str, object]:
    record = dict(pairs)
    if len(record) != len(pairs):
        raise ValueError("ambiguous rollout record")
    return record


def _records(path: Path) -> Iterator[dict[str, Any]]:
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            if not line.strip():
                continue
            value = json.loads(line, object_pairs_hook=_unique_record)
            if isinstance(value, dict):
                yield value


def thread_id_from_events(path: Path) -> str | None:
    thread_id = None
    try:
        for event in _records(path):
            if event.get("type") != "thread.started":
                continue
            current = event.get("thread_id")
            if not isinstance(current, str) or not current.strip():
                return None
            if thread_id is not None and current != thread_id:
                return None
            thread_id = current
    except (ValueError, RecursionError):
        return None
    return thread_id


def _walk(v: object) -> Iterator[dict[str, object]]:
    if isinstance(v, dict):
        yield v
        for x in v.values():
            yield from _walk(x)
    elif isinstance(v, list):
        for x in v:
            yield from _walk(x)


def _matches_session(path: Path, header: dict[str, Any], thread_id: str) -> bool:
    if header.get("type") == "session_meta":
        payload = header.get("payload")
        return isinstance(payload, dict) and payload.get("id") == thread_id
    # Some archived token logs lack session metadata. Only their exact
    # historical basename identifies a thread, never a substring or mtime.
    return path.name == f"rollout-{thread_id}.jsonl"


def usage_from_rollout(
    path: Path, *, thread_id: str | None = None
) -> dict[str, int | None] | None:
    best: dict[str, int | None] = dict.fromkeys(FIELDS)
    observed = False
    for event in _records(path):
        if thread_id is not None and (
            not observed or event.get("type") == "session_meta"
        ):
            if not _matches_session(path, event, thread_id):
                return None
        observed = True
        for data in _walk(event):
            for key in FIELDS:
                count = data.get(key)
                previous = best[key]
                if (
                    type(count) is int
                    and count >= 0
                    and (previous is None or count > previous)
                ):
                    best[key] = count
    return best if observed else None


def find_rollout(sessions_root: Path, thread_id: str) -> Path | None:
    match = None
    for path in sessions_root.rglob("*.jsonl"):
        try:
            header = next(_records(path), None)
        except (OSError, ValueError, RecursionError):
            continue
        if header is None or not _matches_session(path, header, thread_id):
            continue
        if match is not None:
            return None
        match = path
    return match


def recover(events: Path, sessions_root: Path) -> dict[str, object]:
    tid = thread_id_from_events(events)
    path = find_rollout(sessions_root, tid) if tid else None
    usage = None
    if path is not None:
        try:
            # Recheck the selected file's identity on the same stream as usage.
            usage = usage_from_rollout(path, thread_id=tid)
        except (OSError, ValueError, RecursionError):
            usage = None
    return {
        "thread_id": tid,
        "rollout": str(path) if usage is not None else None,
        "usage": usage if usage is not None else dict.fromkeys(FIELDS),
        "recovered": usage is not None,
    }


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--events", type=Path, required=True)
    p.add_argument(
        "--sessions-root", type=Path, default=Path.home() / ".codex" / "sessions"
    )
    p.add_argument("--output", type=Path)
    a = p.parse_args()
    v = recover(a.events, a.sessions_root)
    t = json.dumps(v, indent=2, sort_keys=True) + "\n"
    if a.output:
        a.output.parent.mkdir(parents=True, exist_ok=True)
        a.output.write_text(t)
    log_command_output(logger, t, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
