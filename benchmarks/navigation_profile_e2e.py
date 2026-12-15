"""Benchmark complete CodeMap navigation requests on an existing checkout.

This times real CodeMap.index.sync(), source qualification, target evidence,
Python overlap grouping and projection. The corpus is read by CodeMap only.
No workload data is copied into the report. An initial explicit index sync
is measured separately, so a first *profile* timing is not confused with
first-time indexing. The caller must pass a stable, read-only worktree.

A paired before/after comparison lives in navigation_profile_e2e_pair.py.

Example: python benchmarks/navigation_profile_e2e.py \
    --workspace ../classification-engine --scope classification_engine
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import statistics
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import cast

import hashmarks
from hashmarks.codemap import CodeMap

# Keep this benchmark runnable against #571, before the #572 public adapter.
OVERLAP_EVIDENCE_FAMILIES = (
    "file_names",
    "symbol_names",
    "python_bodies",
    "python_defaults",
    "python_body_shapes",
)


@dataclass(frozen=True, slots=True)
class _Timing:
    wall_ms: float
    cpu_ms: float

    def as_record(self) -> dict[str, float]:
        return {"wall_ms": round(self.wall_ms, 4), "cpu_ms": round(self.cpu_ms, 4)}


def _time_call(operation: Callable[[], object]) -> tuple[object, _Timing]:
    start_wall = time.perf_counter_ns()
    start_cpu = time.process_time_ns()
    value = operation()
    return value, _Timing(
        (time.perf_counter_ns() - start_wall) / 1e6,
        (time.process_time_ns() - start_cpu) / 1e6,
    )


def _record(value: object, field: str) -> Mapping[str, object]:
    if not isinstance(value, Mapping) or not all(isinstance(k, str) for k in value):
        raise ValueError(f"navigation {field} is not a string-keyed object")
    return cast("Mapping[str, object]", value)


def _records(value: object, field: str) -> list[Mapping[str, object]]:
    if not isinstance(value, list):
        raise ValueError(f"navigation {field} is not a list")
    return [_record(item, field) for item in value]


def _digest(value: object) -> str:
    raw = json.dumps(value, sort_keys=True, ensure_ascii=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def public_shape(packet: Mapping[str, object]) -> dict[str, object]:
    """Version-neutral disclosed facts, NOT a proof of complete packet identity.

    Cross-commit evidence identities and cursor HMACs are *expected* to change
    when producer implementation identity changes; no cursor is transported
    across the two installations. Compare actual displayed groups and targets
    without claiming source authority from an old packet.
    """
    overlap = _record(packet.get("overlap"), "overlap")
    groups = {
        family: {
            "observed_groups": (page := _record(overlap.get(family), family)).get(
                "observed_groups"
            ),
            "groups": _records(page.get("groups"), f"{family}.groups"),
            "next_cursor": page.get("next_cursor"),
        }
        for family in OVERLAP_EVIDENCE_FAMILIES
    }
    freshness = _record(packet.get("freshness"), "freshness")
    return {
        "schema": packet.get("schema"),
        "provider": packet.get("provider"),
        "parser_provenance": dict(
            _record(packet.get("parser_provenance"), "parser provenance")
        ),
        "repository_identity": packet.get("repository_identity"),
        "bounds": dict(_record(packet.get("bounds"), "bounds")),
        "coverage": dict(_record(packet.get("coverage"), "coverage")),
        "selection": dict(_record(packet.get("selection"), "selection")),
        "summary": dict(_record(packet.get("summary"), "summary")),
        "targets": [dict(item) for item in _records(packet.get("targets"), "targets")],
        "freshness": {
            "stale": freshness.get("stale"),
            "state": freshness.get("state"),
            "basis": freshness.get("basis"),
        },
        "negative_evidence_admissible": packet.get("negative_evidence_admissible"),
        "execution_effect": packet.get("execution_effect"),
        "overlap": {
            "scope": overlap.get("scope"),
            "scanned_path_range": overlap.get("scanned_path_range"),
            "bounds": dict(_record(overlap.get("bounds"), "bounds")),
            "files_observed": overlap.get("files_observed"),
            "files_skipped": overlap.get("files_skipped"),
            "skip_reasons": dict(_record(overlap.get("skip_reasons"), "skip_reasons")),
            "more_files": overlap.get("more_files"),
            "body_limit_count": overlap.get("body_limit_count"),
            "body_shape_exclusions": dict(
                _record(overlap.get("body_shape_exclusions"), "body_shape_exclusions")
            ),
            "invalid_symbol_span_count": overlap.get("invalid_symbol_span_count"),
            "negative_evidence_admissible": overlap.get("negative_evidence_admissible"),
            "cursor_present": "cursor_prefix" in overlap,
            "families": groups,
        },
    }


def _next_group_cursor(packet: Mapping[str, object]) -> tuple[str | None, str]:
    overlap = _record(packet.get("overlap"), "overlap")
    prefix = overlap.get("cursor_prefix")
    candidates: list[tuple[int, str, str]] = []
    for family in OVERLAP_EVIDENCE_FAMILIES:
        page = _record(overlap.get(family), family)
        suffix = page.get("next_cursor")
        count = page.get("observed_groups")
        if isinstance(suffix, str) and type(count) is int:
            candidates.append((count, family, suffix))
    if not candidates:
        return None, "no-group-continuation"
    if not isinstance(prefix, str):
        raise ValueError("a group continuation lacks its source-bound cursor prefix")
    _count, family, suffix = max(candidates)
    return prefix + suffix, family


def _verify_package_owner() -> None:
    """Refuse measurements against an accidentally imported third version."""
    expected = os.environ.get("HASHMARKS_BENCH_EXPECTED_PACKAGE")
    if expected is not None:
        source_file = hashmarks.__file__
        if (
            source_file is None
            or Path(source_file).resolve().parent != Path(expected).resolve()
        ):
            raise RuntimeError("benchmark imported a different Hashmarks checkout")


def _next_site_cursor(packet: Mapping[str, object]) -> tuple[str | None, str]:
    overlap = _record(packet.get("overlap"), "overlap")
    prefix = overlap.get("cursor_prefix")
    candidates: list[tuple[int, str, str]] = []
    for family in OVERLAP_EVIDENCE_FAMILIES:
        page = _record(overlap.get(family), family)
        for group in _records(page.get("groups"), f"{family}.groups"):
            suffix = group.get("next_sites_cursor")
            count = group.get("site_count")
            if isinstance(suffix, str) and type(count) is int:
                candidates.append((count, family, suffix))
    if not candidates:
        return None, "no-site-continuation"
    if not isinstance(prefix, str):
        raise ValueError("a site continuation lacks its source-bound cursor prefix")
    _count, family, suffix = max(candidates)
    return prefix + suffix, family


def _git_head(repo: Path) -> str:
    result = subprocess.run(
        ["git", "-C", str(repo), "rev-parse", "HEAD"],
        capture_output=True,
        text=True,
        check=False,
    )
    return result.stdout.strip() if result.returncode == 0 else "unavailable"


def _two_cpu_affinity() -> list[int]:
    if not hasattr(os, "sched_getaffinity") or not hasattr(os, "sched_setaffinity"):
        raise RuntimeError("reproducible two-CPU benchmarking requires Linux affinity")
    cpus = sorted(os.sched_getaffinity(0))
    if len(cpus) < 2:
        raise RuntimeError("benchmarking requires at least two permitted CPUs")
    selected = cpus[:2]
    os.sched_setaffinity(0, set(selected))
    return selected


def _check_request(
    packet: object, *, first: Mapping[str, object] | None = None
) -> Mapping[str, object]:
    value = _record(packet, "packet")
    identity = value.get("repository_identity")
    if not isinstance(identity, str) or not identity:
        raise ValueError("navigation benchmark requires a repository identity")
    if first is not None and identity != first.get("repository_identity"):
        raise ValueError("repository source identity drifted during navigation")
    if value.get("negative_evidence_admissible") is not False:
        raise ValueError("navigation unexpectedly claims admissible negative evidence")
    overlap = _record(value.get("overlap"), "overlap")
    if overlap.get("negative_evidence_admissible") is not False:
        raise ValueError("overlap unexpectedly claims admissible negative evidence")
    freshness = _record(value.get("freshness"), "freshness")
    # The canonical stale flag is nullable when external continuity is
    # unavailable. Preserve unknown, but reject explicit stale observations.
    if freshness.get("stale") is True or freshness.get("state") != "current":
        raise ValueError("navigation benchmark requires current source evidence")
    return value


def _median(values: list[float]) -> float | None:
    return round(statistics.median(values), 4) if values else None


def _replay_requests(
    request: Callable[[], object], expected_digest: str, repetitions: int
) -> tuple[float | None, float | None]:
    timings: list[_Timing] = []
    for _ in range(repetitions):
        replay_raw, duration = _time_call(request)
        if _digest(public_shape(_check_request(replay_raw))) != expected_digest:
            raise ValueError("fresh replay changed disclosed navigation facts")
        timings.append(duration)
    return (
        _median([item.wall_ms for item in timings]),
        _median([item.cpu_ms for item in timings]),
    )


def _continue_pages(
    request: Callable[[str], object],
    first: Mapping[str, object],
    page_cap: int,
    selector: Callable[[Mapping[str, object]], tuple[str | None, str]],
    label: str,
) -> dict[str, object]:
    """One bounded pagination loop for group and site cursor measurements."""
    cursor, family = selector(first)
    observations: list[tuple[_Timing, str]] = []
    seen: set[str] = set()
    while cursor is not None and len(observations) < page_cap:
        if cursor in seen:
            raise ValueError("repeated cursor while measuring navigation pagination")
        seen.add(cursor)
        page_raw, elapsed = _time_call(lambda cursor=cursor: request(cursor))
        page = _check_request(page_raw, first=first)
        observations.append((elapsed, _digest(public_shape(page))))
        cursor, next_family = selector(page)
        if cursor is not None and next_family != family:
            raise ValueError("cursor continuation switched overlap family")
    shape_key = (
        "continued_page_shape_sha256"
        if label == "continuation"
        else "site_continued_page_shape_sha256"
    )
    return {
        f"{label}_median_wall_ms": _median(
            [item.wall_ms for item, _digest_value in observations]
        ),
        f"{label}_median_cpu_ms": _median(
            [item.cpu_ms for item, _digest_value in observations]
        ),
        f"{label}_count": len(observations),
        f"{label}_truncated": cursor is not None,
        f"{label}_family": family,
        shape_key: [value for _timing, value in observations],
    }


def _continue_groups(
    request: Callable[[str], object], first: Mapping[str, object], page_cap: int
) -> dict[str, object]:
    return _continue_pages(request, first, page_cap, _next_group_cursor, "continuation")


def _continue_sites(
    request: Callable[[str], object], first: Mapping[str, object], page_cap: int
) -> dict[str, object]:
    return _continue_pages(
        request, first, page_cap, _next_site_cursor, "site_continuation"
    )


def _overlap_counts(packet: Mapping[str, object]) -> dict[str, object]:
    overlap = _record(packet.get("overlap"), "overlap")
    return {
        "observed_groups": {
            name: _record(overlap.get(name), name).get("observed_groups")
            for name in OVERLAP_EVIDENCE_FAMILIES
        },
        "files_observed": overlap.get("files_observed"),
        "files_skipped": overlap.get("files_skipped"),
    }


def _run_requests(
    cm: CodeMap, *, scope: str, limit: int, file_limit: int, replays: int, page_cap: int
) -> dict[str, object]:
    def request(preview: str | None = None, cursor: str | None = None) -> object:
        return cm.structure.navigation_profile(
            path=scope,
            limit=limit,
            overlap=True,
            overlap_file_limit=file_limit,
            overlap_preview=preview,
            overlap_cursor=cursor,
        )

    first_raw, cold = _time_call(request)
    first = _check_request(first_raw)
    first_hash = _digest(public_shape(first))
    replay_wall, replay_cpu = _replay_requests(request, first_hash, replays)
    wide_raw, wide_timing = _time_call(lambda: request(preview="wide"))
    wide_hash = _digest(public_shape(_check_request(wide_raw, first=first)))
    continuation = _continue_groups(
        lambda cursor: request(cursor=cursor), first, page_cap
    )
    site_continuation = _continue_sites(
        lambda cursor: request(cursor=cursor), first, page_cap
    )
    return {
        "initial_request": cold.as_record(),
        "replay_median_wall_ms": replay_wall,
        "replay_median_cpu_ms": replay_cpu,
        "replay_count": replays,
        "wide_request": wide_timing.as_record(),
        "first_packet_shape_sha256": first_hash,
        "wide_packet_shape_sha256": wide_hash,
        **continuation,
        **site_continuation,
        **_overlap_counts(first),
    }


def _linux_peak_rss_kib() -> int | None:
    """Optional Linux process high-water RSS; not a cache-specific measurement."""
    if sys.platform != "linux":
        return None
    try:
        lines = Path("/proc/self/status").read_text(encoding="ascii").splitlines()
    except OSError:
        return None
    for line in lines:
        if line.startswith("VmHWM:"):
            fields = line.split()
            if len(fields) > 1 and fields[1].isdigit():
                return int(fields[1])
    return None


def run_capture(
    workspace: Path,
    *,
    scope: str,
    limit: int,
    file_limit: int,
    replays: int,
    page_cap: int,
) -> dict[str, object]:
    """Measure one clean indexed session. Never mutate the source checkout."""
    with tempfile.TemporaryDirectory(prefix="hashmarks-nav-e2e-") as temp:
        state = Path(temp)
        with CodeMap(
            workspace,
            state_dir=state / "state",
            artifact_db=state / "artifact.sqlite3",
        ) as cm:
            _result, index_time = _time_call(cm.index.sync)
            phases = _run_requests(
                cm,
                scope=scope,
                limit=limit,
                file_limit=file_limit,
                replays=replays,
                page_cap=page_cap,
            )
    return {
        "preindex": index_time.as_record(),
        "peak_process_rss_kib": _linux_peak_rss_kib(),
        **phases,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, required=True)
    parser.add_argument("--scope", default="classification_engine")
    parser.add_argument("--limit", type=int, default=5)
    parser.add_argument("--overlap-file-limit", type=int, default=128)
    parser.add_argument("--replays", type=int, default=4)
    parser.add_argument("--page-cap", type=int, default=16)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if not args.workspace.is_dir():
        parser.error("--workspace must point to a readable repository directory")
    if not 1 <= args.limit <= 16 or not 1 <= args.overlap_file_limit <= 4096:
        parser.error("limit must be 1..16 and overlap-file-limit 1..4096")
    if args.replays < 1 or args.page_cap < 1:
        parser.error("replays and page-cap must be positive")
    _verify_package_owner()
    cores = _two_cpu_affinity()
    report = {
        "schema": "hashmarks.navigation-profile-end-to-end.v1",
        "python": sys.version.split()[0],
        "cpu_affinity": cores,
        "workspace_commit": _git_head(args.workspace),
        "implementation_commit": _git_head(Path.cwd()),
        "scope": args.scope,
        "limit": args.limit,
        "overlap_file_limit": args.overlap_file_limit,
        "replays": args.replays,
        "page_cap": args.page_cap,
        "result": run_capture(
            args.workspace,
            scope=args.scope,
            limit=args.limit,
            file_limit=args.overlap_file_limit,
            replays=args.replays,
            page_cap=args.page_cap,
        ),
        "timing_scope": "CodeMap navigation requests including sync, source qualification and projection; initial explicit preindex measured separately",
    }
    payload = json.dumps(report, indent=2, sort_keys=True) + "\n"
    if args.output is not None:
        args.output.write_text(payload, encoding="utf-8")
    sys.stdout.write(payload)


if __name__ == "__main__":
    main()
