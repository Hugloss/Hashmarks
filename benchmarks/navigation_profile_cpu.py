"""Profile warm CodeMap navigation CPU without retaining consumer source.

This opt-in experiment profiles the complete public request, including
index.sync(), source qualification, derived evidence, and projection. It is
not an uninstrumented latency benchmark. The report contains only scalar
statistics and Hashmarks-owned function names; external callsite paths and
consumer symbol names are not exported.

Example:
    PYTHONPATH=. python benchmarks/navigation_profile_cpu.py \
      --workspace ../classification-engine --scope classification_engine
"""

from __future__ import annotations

import argparse
import cProfile
import json
import pstats
import statistics
import sys
import tempfile
import time
from collections import defaultdict
from pathlib import Path
from typing import cast

import hashmarks
from benchmarks.navigation_profile_e2e import (
    _check_request,
    _digest,
    _git_head,
    _two_cpu_affinity,
    _verify_package_owner,
    public_shape,
)
from hashmarks.codemap import CodeMap

_SCHEMA = "hashmarks.navigation-profile-cpu-diagnostics.v1"
_SOURCE_MODULES = frozenset(
    {
        "codemap/repository_source.py",
        "codemap/repository_observation.py",
        "codemap/source_member_reuse.py",
        "codemap/structural_locality_measurement.py",
    }
)
_TARGET_MODULES = frozenset(
    {
        "codemap/navigation_profile.py",
        "codemap/navigation_coverage.py",
        "codemap/structural_locality.py",
        "navigation_target_projection.py",
    }
)
_OVERLAP_MODULES = frozenset(
    {
        "codemap/navigation_overlap.py",
        "codemap/navigation_body_shape.py",
    }
)
_PROJECTION_MODULES = frozenset(
    {
        "codemap/navigation_overlap_projection.py",
        "navigation_overlap_evidence.py",
    }
)
_BINDING_MODULES = frozenset(
    {
        "codemap/python_exports.py",
        "codemap/python_binding_scope.py",
        "codemap/python_bindings.py",
        "codemap/python_call_bindings.py",
    }
)
# Inclusive anchors may overlap: they are *not* additive stage percentages.
_ANCHORS = {
    "index_sync": ("codemap/indexing_lifecycle.py", "sync"),
    "target_measurements": ("codemap/navigation_profile.py", "_target_measurements"),
    "overlap_observation_and_projection": (
        "codemap/navigation_overlap.py",
        "navigation_overlap",
    ),
    "full_navigation_profile": ("codemap/navigation_profile.py", "navigation_profile"),
}


def _owned_module(filename: str, package_root: Path) -> str | None:
    """Accept only code from this installed Hashmarks checkout."""
    path = Path(filename)
    if not path.is_absolute():
        return None
    try:
        relative = path.relative_to(package_root)
        return None if ".." in relative.parts else relative.as_posix()
    except ValueError:
        return None


def _owner_bucket(module: str | None) -> str:
    """Group *exclusive* CPU by file ownership, not by call-stack phase."""
    if module is None:
        owner = "external_stdlib_or_native"
    elif module.startswith("codemap/indexing_") or module == (
        "codemap/repository_index_store.py"
    ):
        owner = "index_lifecycle_and_store"
    elif module in _SOURCE_MODULES:
        owner = "source_qualification"
    elif module in _BINDING_MODULES:
        owner = "python_binding_observation"
    elif module in _TARGET_MODULES:
        owner = "target_evidence"
    elif module in _OVERLAP_MODULES:
        owner = "overlap_derived_evidence"
    elif module in _PROJECTION_MODULES:
        owner = "overlap_projection"
    else:
        owner = "other_hashmarks"
    return owner


def summarize_profile(
    profiler: cProfile.Profile, *, package_root: Path, requests: int, top: int
) -> dict[str, object]:
    """Summarize process-CPU accounting without emitting external file paths."""
    if requests < 1 or not 1 <= top <= 100:
        raise ValueError("requests must be positive and top must be 1..100")
    buckets: dict[str, float] = defaultdict(float)
    anchors: dict[str, dict[str, float | int]] = {}
    hot: list[dict[str, object]] = []
    # pstats.Stats exposes the runtime map, but typeshed omits its attribute.
    rows = cast(
        "dict[tuple[str, int, str], tuple[int, int, float, float, object]]",
        vars(pstats.Stats(profiler))["stats"],
    )
    for (filename, _line, function), (
        _primitive,
        calls,
        own,
        cumulative,
        _callers,
    ) in rows.items():
        module = _owned_module(filename, package_root)
        buckets[_owner_bucket(module)] += own
        if module is None:
            continue
        for anchor, (owner, name) in _ANCHORS.items():
            if module == owner and function == name:
                record = anchors.setdefault(
                    anchor, {"calls": 0, "inclusive_cpu_ms_per_request": 0.0}
                )
                record["calls"] += calls
                record["inclusive_cpu_ms_per_request"] += cumulative * 1000 / requests
        hot.append(
            {
                "module": "hashmarks/" + module,
                "function": function,
                "calls": calls,
                "exclusive_cpu_ms_per_request": round(own * 1000 / requests, 4),
            }
        )
    hot.sort(
        key=lambda row: (
            -cast("float", row["exclusive_cpu_ms_per_request"]),
            cast("str", row["module"]),
            cast("str", row["function"]),
        )
    )
    for record in anchors.values():
        record["inclusive_cpu_ms_per_request"] = round(
            float(record["inclusive_cpu_ms_per_request"]), 4
        )
    return {
        "clock": "process_time",
        "instrumentation": "cProfile (includes profiler overhead)",
        "requests": requests,
        "exclusive_cpu_by_code_owner_ms_per_request": {
            name: round(value * 1000 / requests, 4)
            for name, value in sorted(buckets.items())
        },
        "inclusive_root_calls": anchors,
        "top_hashmarks_functions": hot[:top],
        "accounting_warning": (
            "Exclusive buckets assign CPU to the executing module, not an "
            "end-to-end stage. Inclusive roots overlap and must not be summed. "
            "Profiled timings are not uninstrumented speedup evidence."
        ),
    }


def run_capture(  # noqa: PLR0914 - complete request and profiling controls
    workspace: Path, *, scope: str, limit: int, file_limit: int, requests: int, top: int
) -> dict[str, object]:
    """Use one disposable index; only CodeMap opens consumer source files."""
    package_file = hashmarks.__file__
    if package_file is None:
        raise RuntimeError("Hashmarks is not imported from a source package")
    package_root = Path(package_file).resolve().parent
    with tempfile.TemporaryDirectory(prefix="hashmarks-nav-cpu-") as directory:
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

            cm.index.sync()
            first = _check_request(request())
            expected_shape = _digest(public_shape(first))
            profiler = cProfile.Profile(timer=time.process_time)
            wall_ms: list[float] = []
            cpu_ms: list[float] = []
            for _ in range(requests):
                before_wall = time.perf_counter_ns()
                before_cpu = time.process_time_ns()
                profiler.enable()
                try:
                    raw = request()
                finally:
                    profiler.disable()
                wall_ms.append((time.perf_counter_ns() - before_wall) / 1e6)
                cpu_ms.append((time.process_time_ns() - before_cpu) / 1e6)
                observed = _check_request(raw)
                if _digest(public_shape(observed)) != expected_shape:
                    raise ValueError(
                        "CPU-profiled replay changed public navigation facts"
                    )
            profile = summarize_profile(
                profiler, package_root=package_root, requests=requests, top=top
            )
    return {
        "public_shape_sha256": expected_shape,
        "profiled_median_wall_ms": round(statistics.median(wall_ms), 4),
        "profiled_median_process_cpu_ms": round(statistics.median(cpu_ms), 4),
        "profile": profile,
        "profiled_requests_qualified": requests,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, required=True)
    parser.add_argument("--scope", default="classification_engine")
    parser.add_argument("--limit", type=int, default=5)
    parser.add_argument("--overlap-file-limit", type=int, default=128)
    parser.add_argument("--requests", type=int, default=3)
    parser.add_argument("--top", type=int, default=20)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if not args.workspace.is_dir():
        parser.error("--workspace must be a readable directory")
    if not 1 <= args.limit <= 16 or not 1 <= args.overlap_file_limit <= 4096:
        parser.error("limit must be 1..16 and overlap-file-limit 1..4096")
    if args.requests < 1 or not 1 <= args.top <= 100:
        parser.error("requests must be positive and top must be 1..100")
    _verify_package_owner()
    cores = _two_cpu_affinity()
    package_file = hashmarks.__file__
    assert package_file is not None
    report = {
        "schema": _SCHEMA,
        "qualification": "warm same-source public-shape parity only",
        "python": sys.version.split()[0],
        "cpu_affinity": cores,
        "workspace_commit": _git_head(args.workspace),
        "implementation_commit": _git_head(Path(package_file).resolve().parent.parent),
        "scope": args.scope,
        "limit": args.limit,
        "overlap_file_limit": args.overlap_file_limit,
        "result": run_capture(
            args.workspace,
            scope=args.scope,
            limit=args.limit,
            file_limit=args.overlap_file_limit,
            requests=args.requests,
            top=args.top,
        ),
    }
    payload = json.dumps(report, indent=2, sort_keys=True) + "\n"
    if args.output is not None:
        args.output.write_text(payload, encoding="utf-8")
    sys.stdout.write(payload)


if __name__ == "__main__":
    main()
