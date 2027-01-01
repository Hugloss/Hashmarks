from __future__ import annotations

FRESHNESS_STATES = frozenset({"current", "stale", "unknown"})
CONTINUITY_EVIDENCE_NEEDED = (
    "complete generation-bound identity or live watcher observation"
)


def freshness_state(stale: bool | None) -> str:
    """Return the canonical serialized repository freshness state."""
    if stale is True:
        return "stale"
    if stale is False:
        return "current"
    return "unknown"
