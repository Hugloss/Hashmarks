"""Measure first post-index navigation CPU separately from warm reuse.

This is an opt-in *diagnostic*, not an uninstrumented speed benchmark.
The initial index is synchronized before profiling. Exactly one first
navigation request is profiled before any navigation warm-up, followed by
independently profiled same-source replays. Only Hashmarks-owned function
names, coarse CPU ownership, timings and public-shape hashes are exported.
Repository source, names, source paths and profiling call stacks are not.

Run from a checked-out, pinned Hashmarks source tree:
    PYTHONPATH=. python benchmarks/navigation_profile_cold_cpu.py \\
      --workspace ../classification-engine --scope classification_engine
"""

from __future__ import annotations

import argparse
import cProfile
import json
import statistics
import sys
import tempfile
import time
from collections.abc import Callable
from pathlib import Path

import hashmarks
from benchmarks.navigation_profile_cpu import summarize_profile
from benchmarks.navigation_profile_e2e import (
    _check_request,
    _digest,
    _git_head,
    _two_cpu_affinity,
    _verify_package_owner,
    public_shape,
)
from hashmarks.codemap import CodeMap

_SCHEMA = "hashmarks.navigation-profile-cold-cpu-diagnostics.v1"


def _profile_requests(
    request: Callable[[], object],
    *,
    package_root: Path,
    count: int,
    top: int,
    expected_shape: str | None,
) -> tuple[dict[str, object], str]:
    """Profile only public requests, checking equivalence outside the timer."""
    if count < 1 or not 1 <= top <= 100:
        raise ValueError("count must be positive and top must be 1..100")
    profiler = cProfile.Profile(timer=time.process_time)
    wall_ms: list[float] = []
    cpu_ms: list[float] = []
    for _ in range(count):
        before_wall = time.perf_counter_ns()
        before_cpu = time.process_time_ns()
        profiler.enable()
        try:
            raw = request()
        finally:
            profiler.disable()
        wall_ms.append((time.perf_counter_ns() - before_wall) / 1e6)
        cpu_ms.append((time.process_time_ns() - before_cpu) / 1e6)
        observed = _digest(public_shape(_check_request(raw)))
        if expected_shape is not None and observed != expected_shape:
            raise ValueError("cold/warm navigation public evidence changed")
        expected_shape = observed
    # The loop is nonempty; the returned shape always came from this request.
    assert expected_shape is not None
    return (
        {
            "profiled_median_wall_ms": round(statistics.median(wall_ms), 4),
            "profiled_median_process_cpu_ms": round(statistics.median(cpu_ms), 4),
            "profiled_requests_qualified": count,
            "profile": summarize_profile(
                profiler, package_root=package_root, requests=count, top=top
            ),
        },
        expected_shape,
    )


def run_capture(
    workspace: Path,
    *,
    scope: str,
    limit: int,
    file_limit: int,
    warm_replays: int,
    top: int,
) -> dict[str, object]:
    """One indexed source snapshot, one cold request, then warm replays."""
    if warm_replays < 1 or not 1 <= top <= 100:
        raise ValueError("warm_replays must be positive and top must be 1..100")
    package_file = hashmarks.__file__
    if package_file is None:
        raise RuntimeError("Hashmarks is not imported from a source package")
    package_root = Path(package_file).resolve().parent
    with tempfile.TemporaryDirectory(prefix="hashmarks-nav-cold-cpu-") as directory:
        state = Path(directory)
        with CodeMap(
            workspace,
            state_dir=state / "state",
            artifact_db=state / "artifact.sqlite3",
        ) as cm:

            def request() -> object:
                return cm.structure.navigation_profile(
                    path=scope,
                    limit=limit,
                    overlap=True,
                    overlap_file_limit=file_limit,
                )

            before_wall = time.perf_counter_ns()
            before_cpu = time.process_time_ns()
            cm.index.sync()
            index_wall_ms = round((time.perf_counter_ns() - before_wall) / 1e6, 4)
            index_cpu_ms = round((time.process_time_ns() - before_cpu) / 1e6, 4)
            cold, expected = _profile_requests(
                request,
                package_root=package_root,
                count=1,
                top=top,
                expected_shape=None,
            )
            warm, observed = _profile_requests(
                request,
                package_root=package_root,
                count=warm_replays,
                top=top,
                expected_shape=expected,
            )
            assert expected == observed
    return {
        "public_shape_sha256": expected,
        "preindex_sync_wall_ms": index_wall_ms,
        "preindex_sync_process_cpu_ms": index_cpu_ms,
        "first_postindex_request": cold,
        "warm_replays": warm,
        "qualified": True,
        "limitations": [
            "The first request follows a separately timed initial index sync.",
            "Both request phases include their own cProfile overhead.",
            "Inclusive function roots overlap and cannot be summed.",
            "Profiled times are not paired, uninstrumented speedup evidence.",
            "Repository source and consumer identifiers are never exported.",
        ],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, required=True)
    parser.add_argument("--scope", default="classification_engine")
    parser.add_argument("--limit", type=int, default=5)
    parser.add_argument("--overlap-file-limit", type=int, default=128)
    parser.add_argument("--warm-replays", type=int, default=3)
    parser.add_argument("--top", type=int, default=20)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if not args.workspace.is_dir():
        parser.error("--workspace must be a readable directory")
    if not 1 <= args.limit <= 16 or not 1 <= args.overlap_file_limit <= 4096:
        parser.error("limit must be 1..16 and overlap-file-limit 1..4096")
    if args.warm_replays < 1 or not 1 <= args.top <= 100:
        parser.error("warm-replays must be positive and top must be 1..100")
    _verify_package_owner()
    cores = _two_cpu_affinity()
    package_file = hashmarks.__file__
    assert package_file is not None
    report = {
        "schema": _SCHEMA,
        "qualification": "post-index first/warm public-shape parity, source-safe",
        "python": sys.version.split()[0],
        "cpu_affinity": cores,
        "workspace_commit": _git_head(args.workspace),
        "implementation_commit": _git_head(Path(package_file).resolve().parent.parent),
        "limit": args.limit,
        "overlap_file_limit": args.overlap_file_limit,
        "result": run_capture(
            args.workspace,
            scope=args.scope,
            limit=args.limit,
            file_limit=args.overlap_file_limit,
            warm_replays=args.warm_replays,
            top=args.top,
        ),
    }
    payload = json.dumps(report, indent=2, sort_keys=True) + "\n"
    if args.output is not None:
        args.output.write_text(payload, encoding="utf-8")
    sys.stdout.write(payload)


if __name__ == "__main__":
    main()
