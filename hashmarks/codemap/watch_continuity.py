from __future__ import annotations

import json
import math
import os
import time
from dataclasses import dataclass
from typing import TypeGuard

from hashmarks.observation import (
    ChangeSnapshot,
    ObservationState,
    RepositoryObservation,
)

WATCH_CONTINUITY_META = "watcher.observation"
WATCH_CONTINUITY_SCHEMA = "hashmarks.codemap-watch-observation.v2"
_MAX_DIRTY_PATHS = 1000
_MAX_HEARTBEAT_AGE_SECONDS = 2.5


def _plain_int(value: object) -> TypeGuard[int]:
    return isinstance(value, int) and not isinstance(value, bool)


def _number(value: object) -> TypeGuard[int | float]:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _finite_number(value: object) -> float | None:
    if not _number(value):
        return None
    try:
        numeric = float(value)
    except OverflowError:
        return None
    return numeric if math.isfinite(numeric) else None


def _decode_payload(raw: str | None) -> dict[str, object] | None:
    if not raw:
        return None
    try:
        payload = json.loads(raw)
    except (TypeError, ValueError):
        return None
    if not isinstance(payload, dict):
        return None
    if payload.get("schema") != WATCH_CONTINUITY_SCHEMA:
        return None
    return payload


def _parse_lease(
    payload: dict[str, object],
) -> tuple[str, int, int, float, bool, int] | None:
    owner = payload.get("owner")
    fence = payload.get("fence")
    pid = payload.get("pid")
    heartbeat = _finite_number(payload.get("heartbeat_unix"))
    active = payload.get("active")
    generation = payload.get("codemap_generation")
    if not isinstance(owner, str) or not owner:
        return None
    if not _plain_int(fence) or int(fence) < 1:
        return None
    if not _plain_int(pid) or not 0 <= pid <= 2**31 - 1 or heartbeat is None:
        return None
    if not isinstance(active, bool) or not _plain_int(generation):
        return None
    if int(generation) < 0:
        return None
    return owner, int(fence), int(pid), heartbeat, active, int(generation)


def _string_paths(value: object) -> tuple[str, ...] | None:
    if not isinstance(value, list):
        return None
    if not all(isinstance(path, str) for path in value):
        return None
    return tuple(value)


def _observation_fields(
    payload: dict[str, object],
) -> tuple[str, int, tuple[str, ...], bool, int, str | None] | None:
    state = payload.get("state")
    generation = payload.get("generation")
    paths = _string_paths(payload.get("dirty_paths"))
    complete = payload.get("paths_complete")
    count = payload.get("dirty_path_count")
    reason = payload.get("reason")
    if not isinstance(state, str) or not _plain_int(generation):
        return None
    if paths is None or not isinstance(complete, bool) or not _plain_int(count):
        return None
    if reason is not None and not isinstance(reason, str):
        return None
    return state, int(generation), paths, complete, int(count), reason


def _observation_semantics_valid(
    state: ObservationState,
    generation: int,
    paths: tuple[str, ...],
    complete: bool,
    count: int,
) -> bool:
    if generation < 0 or count < len(paths) or len(paths) > _MAX_DIRTY_PATHS:
        return False
    if complete and count != len(paths):
        return False
    if state is ObservationState.CLEAN and (paths or count):
        return False
    return True


def _parse_observation(payload: object) -> RepositoryObservation | None:
    if not isinstance(payload, dict):
        return None
    fields = _observation_fields(payload)
    if fields is None:
        return None
    state_raw, generation, paths, complete, count, reason = fields
    try:
        state = ObservationState(state_raw)
    except ValueError:
        return None
    if not _observation_semantics_valid(state, generation, paths, complete, count):
        return None
    return RepositoryObservation(
        state=state,
        generation=generation,
        dirty_paths=paths,
        paths_complete=complete,
        dirty_path_count=count,
        reason=reason,
    )


@dataclass(frozen=True, slots=True)
class WatchContinuityRecord:
    owner: str
    fence: int
    pid: int
    heartbeat_unix: float
    active: bool
    codemap_generation: int
    observation: RepositoryObservation

    def to_json(self) -> str:
        payload = {
            "schema": WATCH_CONTINUITY_SCHEMA,
            "owner": self.owner,
            "fence": self.fence,
            "pid": self.pid,
            "heartbeat_unix": self.heartbeat_unix,
            "active": self.active,
            "codemap_generation": self.codemap_generation,
            "observation": {
                "state": self.observation.state.value,
                "generation": self.observation.generation,
                "dirty_paths": list(self.observation.dirty_paths),
                "paths_complete": self.observation.paths_complete,
                "dirty_path_count": self.observation.dirty_path_count,
                "reason": self.observation.reason,
            },
        }
        return json.dumps(payload, sort_keys=True, separators=(",", ":"))

    @classmethod
    def from_json(cls, raw: str | None) -> WatchContinuityRecord | None:
        payload = _decode_payload(raw)
        if payload is None:
            return None
        lease = _parse_lease(payload)
        observation = _parse_observation(payload.get("observation"))
        if lease is None or observation is None:
            return None
        owner, fence, pid, heartbeat, active, generation = lease
        return cls(
            owner=owner,
            fence=fence,
            pid=pid,
            heartbeat_unix=heartbeat,
            active=active,
            codemap_generation=generation,
            observation=observation,
        )

    def lease_live(self, *, now: float | None = None) -> bool:
        if not self.active or self.pid <= 0:
            return False
        current = time.time() if now is None else now
        age = current - self.heartbeat_unix
        if age < 0 or age >= _MAX_HEARTBEAT_AGE_SECONDS:
            return False
        try:
            os.kill(self.pid, 0)
        except ProcessLookupError:
            return False
        except PermissionError:
            return True
        except OSError:
            return False
        return True

    def stale_for(self, generation: int) -> bool | None:
        return self.continuity_for(generation)[0]

    def continuity_for(self, generation: int) -> tuple[bool | None, str | None]:
        """Qualify one lease observation without exposing owner or process details."""
        if not self.lease_live():
            return None, "watcher-lease-unproven" if self.active else "watcher-inactive"
        if self.observation.state is ObservationState.DIRTY:
            return True, None
        if self.observation.state is ObservationState.UNKNOWN:
            return None, "watcher-continuity-interrupted"
        if not self.observation.has_complete_path_set:
            return None, "watcher-observation-incomplete"
        if self.codemap_generation != generation:
            return None, "watcher-generation-uncovered"
        return False, None

    def status_projection(self) -> dict[str, object]:
        observation = self.observation
        return {
            "owner": self.owner,
            "fence": self.fence,
            "pid": self.pid if self.active else None,
            "active": self.active,
            "state": observation.state.value,
            "heartbeat_unix": self.heartbeat_unix,
            "observation_generation": observation.generation,
            "codemap_generation": self.codemap_generation,
            "paths_complete": observation.paths_complete,
            "dirty_path_count": observation.dirty_path_count,
            "reason": observation.reason,
        }


def watch_record_from_snapshot(
    snapshot: ChangeSnapshot,
    *,
    owner: str,
    fence: int,
    heartbeat_unix: float,
    active: bool,
    codemap_generation: int,
) -> WatchContinuityRecord:
    dirty_paths = snapshot.paths[:_MAX_DIRTY_PATHS]
    return WatchContinuityRecord(
        owner=owner,
        fence=fence,
        pid=os.getpid(),
        heartbeat_unix=heartbeat_unix,
        active=active,
        codemap_generation=codemap_generation,
        observation=RepositoryObservation(
            state=snapshot.state,
            generation=snapshot.generation,
            dirty_paths=dirty_paths,
            paths_complete=len(dirty_paths) == len(snapshot.paths),
            dirty_path_count=len(snapshot.paths),
            reason=snapshot.reason,
        ),
    )


def watch_status_projection(
    record: WatchContinuityRecord | None,
) -> dict[str, object]:
    if record is not None:
        return record.status_projection()
    return {
        "owner": None,
        "fence": None,
        "pid": None,
        "active": False,
        "state": None,
        "heartbeat_unix": None,
        "observation_generation": None,
        "codemap_generation": None,
        "paths_complete": None,
        "dirty_path_count": None,
        "reason": None,
    }
