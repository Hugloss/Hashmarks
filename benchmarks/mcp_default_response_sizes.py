"""Measure default MCP tool response sizes on one workspace (measurement only).

Runs each easily-invoked HashmarksMcpSurface tool once at its defaults and
reports JSON byte size and elapsed time. Tools needing input-shape fixtures
are reported as not measured rather than approximated. This is benchmark
infrastructure, not product code.
"""

from __future__ import annotations

import json
import sys
import time
from collections.abc import Callable
from pathlib import Path

from hashmarks.mcp_surface import HashmarksMcpSurface

NOT_MEASURED = (
    "dependency_codemap",
    "repository_declarations",
    "correlate_evidence",
    "evidence_comparison",
    "repository_evidence",
)


def _measure(label: str, call: Callable[[], object]) -> dict[str, object]:
    started = time.perf_counter()
    try:
        value = call()
    except Exception as exc:  # noqa: BLE001 - record, do not abort the table
        return {
            "tool": label,
            "status": "error",
            "error": f"{type(exc).__name__}: {exc}",
            "elapsed_seconds": round(time.perf_counter() - started, 3),
        }
    payload = json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
    return {
        "tool": label,
        "status": "ok",
        "structured_bytes": len(payload),
        "elapsed_seconds": round(time.perf_counter() - started, 3),
    }


def measure(workspace: str = ".") -> dict[str, object]:
    surface = HashmarksMcpSurface(workspace)
    try:
        rows = [
            _measure("repository_context", surface.repository_context),
            _measure("find", lambda: surface.find("git_base_identity")),
            _measure(
                "task_evidence",
                lambda: surface.task_evidence("fix the Git status failure in map sync"),
            ),
            _measure(
                "change_impact",
                lambda: surface.change_impact(
                    "fix overlay reporting", ["hashmarks/codemap/model.py"]
                ),
            ),
            _measure(
                "source_observation",
                lambda: surface.source_observation(
                    ["hashmarks/codemap/git_observation.py"]
                ),
            ),
            # Unscoped findings exceeded 120s on this corpus; measure the
            # scoped form and record the unscoped observation separately.
            _measure(
                "repository_findings(scoped)",
                lambda: surface.repository_findings(
                    ["hashmarks/codemap/git_observation.py"]
                ),
            ),
            _measure(
                "structural_locality",
                lambda: surface.structural_locality(
                    "hashmarks/codemap/git_observation.py::git_overlay_paths"
                ),
            ),
            _measure("navigation_profile", surface.navigation_profile),
            _measure(
                "repository_intelligence_query",
                lambda: surface.repository_intelligence_query(
                    "change-intelligence",
                    "fix overlay reporting",
                    ["hashmarks/codemap/model.py"],
                ),
            ),
        ]
    finally:
        surface.close()
    rows.extend({"tool": name, "status": "not-measured"} for name in NOT_MEASURED)
    return {"schema": "hashmarks.mcp-default-response-sizes.v1", "rows": rows}


def main() -> None:
    sys.stdout.write(
        json.dumps(measure(sys.argv[1] if len(sys.argv) > 1 else "."), indent=1) + "\n"
    )


if __name__ == "__main__":
    main()
