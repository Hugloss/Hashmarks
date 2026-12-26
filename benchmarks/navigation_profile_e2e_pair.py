"""Run randomized two-CPU CodeMap navigation comparisons across Git checkouts.

Usage (run outside both checkouts):
    python /candidate/benchmarks/navigation_profile_e2e_pair.py \
      --baseline /checkouts/hashmarks-pr571 \
      --candidate /checkouts/hashmarks-pr572 \
      --workspace /checkouts/classification-engine \
      --scope classification_engine --rounds 5 --output /tmp/navigation-e2e.json

Each round runs both installed source versions as separate processes with a
new disposable index. Source content is never copied into output. Differences
in disclosed overlap results make performance claims inadmissible. Never
compare evidence identities or reuse cursors across implementation versions.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import random
import statistics
import subprocess
import sys
from collections import Counter
from pathlib import Path
from typing import cast

_SCHEMA = "hashmarks.navigation-profile-paired-end-to-end.v1"
_FIELDS = (
    "scope",
    "limit",
    "overlap_file_limit",
    "replays",
    "page_cap",
    "workspace_commit",
)
_RESULT_FIELDS = (
    "first_packet_shape_sha256",
    "wide_packet_shape_sha256",
    "continued_page_shape_sha256",
    "continuation_count",
    "continuation_truncated",
    "continuation_family",
    "site_continued_page_shape_sha256",
    "site_continuation_count",
    "site_continuation_truncated",
    "site_continuation_family",
    "observed_groups",
    "files_observed",
    "files_skipped",
)
_TIMINGS = {
    "first": ("initial_request",),
    "replay": ("replay_median",),
    "wide": ("wide_request",),
    "continuation": ("continuation_median",),
    "site_continuation": ("site_continuation_median",),
    "preindex": ("preindex",),
}


def _affinity() -> list[int]:
    if not hasattr(os, "sched_getaffinity") or not hasattr(os, "sched_setaffinity"):
        raise RuntimeError("two-CPU affinity requires Linux")
    cores = sorted(os.sched_getaffinity(0))[:2]
    if len(cores) != 2:
        raise RuntimeError("at least two CPUs must be permitted")
    os.sched_setaffinity(0, set(cores))
    return cores


def _clean_ref(path: Path) -> str:
    if not path.is_dir():
        raise ValueError(f"missing checkout: {path}")
    result = subprocess.run(
        ["git", "-C", str(path), "status", "--porcelain", "--untracked-files=normal"],
        capture_output=True,
        text=True,
        check=True,
    )
    if result.stdout.strip():
        raise ValueError(f"dirty tracked worktree is not benchmarkable: {path}")
    result = subprocess.run(
        ["git", "-C", str(path), "rev-parse", "HEAD"],
        capture_output=True,
        text=True,
        check=True,
    )
    return result.stdout.strip()


def _command(args: argparse.Namespace) -> list[str]:
    return [
        sys.executable,
        str(Path(__file__).with_name("navigation_profile_e2e.py").resolve()),
        "--workspace",
        str(args.workspace.resolve()),
        "--scope",
        args.scope,
        "--limit",
        str(args.limit),
        "--overlap-file-limit",
        str(args.overlap_file_limit),
        "--replays",
        str(args.replays),
        "--page-cap",
        str(args.page_cap),
    ]


def _run_checkout(args: argparse.Namespace, checkout: Path) -> dict[str, object]:
    env = dict(os.environ)
    # The script is from #572 but its hashmarks imports must resolve only
    # against the selected checkout, including the #571 baseline.
    env["PYTHONPATH"] = str(checkout.resolve())
    env["HASHMARKS_BENCH_EXPECTED_PACKAGE"] = str(checkout.resolve() / "hashmarks")
    result = subprocess.run(
        _command(args),
        cwd=checkout,
        env=env,
        capture_output=True,
        text=True,
        check=False,
        timeout=1200,
    )
    if result.returncode:
        diagnostic = hashlib.sha256(result.stderr.encode("utf-8")).hexdigest()
        raise RuntimeError(
            f"checkout {checkout.name} failed: exit={result.returncode}, "
            f"stderr_sha256={diagnostic}"
        )
    try:
        report = json.loads(result.stdout)
    except ValueError as exc:
        diagnostic = hashlib.sha256(result.stdout.encode("utf-8")).hexdigest()
        raise RuntimeError(
            f"benchmark returned invalid JSON: stdout_sha256={diagnostic}"
        ) from exc
    if report.get("schema") != "hashmarks.navigation-profile-end-to-end.v1":
        raise ValueError("capture returned unrecognized benchmark schema")
    return cast("dict[str, object]", report)


def _trial_mismatches(
    expected: dict[str, object],
    observed: dict[str, object],
    index: int,
) -> list[str]:
    failures: list[str] = []
    if observed.get("cpu_affinity") != expected.get("cpu_affinity"):
        failures.append(f"trial {index} changed allowed CPU cores")
    if observed.get("python") != expected.get("python"):
        failures.append(f"trial {index} changed Python interpreter version")
    for field in _FIELDS:
        if observed.get(field) != expected.get(field):
            failures.append(f"trial {index} changed {field}")
    baseline = expected.get("result")
    comparison = observed.get("result")
    if not isinstance(baseline, dict) or not isinstance(comparison, dict):
        return [*failures, f"trial {index} lacks comparable results"]
    for field in _RESULT_FIELDS:
        if comparison.get(field) != baseline.get(field):
            failures.append(f"trial {index} changed visible {field}")
    return failures


def _parity(trials: list[dict[str, object]]) -> list[str]:
    if not trials:
        return ["no completed trials"]
    if not isinstance(trials[0].get("result"), dict):
        return ["missing baseline result"]
    failures: list[str] = []
    for index, observed in enumerate(trials[1:], 1):
        failures.extend(_trial_mismatches(trials[0], observed, index))
    return failures


def _shape_outliers(trials: list[dict[str, object]]) -> list[int]:
    """Locate deviations from a strict majority for diagnostics only."""
    keys = [
        json.dumps(
            {field: result.get(field) for field in _RESULT_FIELDS}, sort_keys=True
        )
        if isinstance(result := trial.get("result"), dict)
        else None
        for trial in trials
    ]
    if not keys:
        return []
    common, count = Counter(keys).most_common(1)[0]
    if common is None or 2 * count <= len(keys):
        return []
    return [i for i, key in enumerate(keys) if key != common]


def _peak_rss(trials: list[dict[str, object]]) -> dict[str, float]:
    peak: dict[str, float] = {}
    for label in ("baseline", "candidate"):
        values = [
            value
            for trial in trials
            if trial.get("label") == label
            and isinstance(result := trial.get("result"), dict)
            and type(value := result.get("peak_process_rss_kib")) is int
            and value > 0
        ]
        if values and len(values) == sum(t.get("label") == label for t in trials):
            peak[f"{label}_median_kib"] = statistics.median(values)
    return peak


def _numeric(result: dict[str, object], phase: str, clock: str) -> float | None:
    if phase in {"first", "wide", "preindex"}:
        key = {
            "first": "initial_request",
            "wide": "wide_request",
            "preindex": "preindex",
        }[phase]
        row = result.get(key)
        value = row.get(f"{clock}_ms") if isinstance(row, dict) else None
    else:
        value = result.get(f"{phase}_median_{clock}_ms")
    if isinstance(value, bool):
        return None
    return float(value) if isinstance(value, (int, float)) else None


def _metrics(
    trials: list[dict[str, object]], phase: str, clock: str
) -> dict[str, float] | None:
    grouped: dict[str, list[float]] = {"baseline": [], "candidate": []}
    for trial in trials:
        if not isinstance((result := trial.get("result")), dict):
            continue
        value = _numeric(result, phase, clock)
        label = trial.get("label")
        if value is not None and label in grouped:
            grouped[cast("str", label)].append(value)
    before, after = grouped["baseline"], grouped["candidate"]
    if not before or len(before) != len(after):
        return None
    old, new = statistics.median(before), statistics.median(after)
    if old <= 0 or new <= 0:
        return None
    return {
        "baseline_median_ms": round(old, 4),
        "candidate_median_ms": round(new, 4),
        "observed_speedup": round(old / new, 4),
        "time_reduction_pct": round(100 * (old - new) / old, 2),
    }


def _build_report(
    trials: list[dict[str, object]], cores: list[int], refs: dict[str, str]
) -> dict[str, object]:
    errors = _parity(trials)
    if not errors:
        by_code: dict[str, set[object]] = {"baseline": set(), "candidate": set()}
        for trial in trials:
            by_code[cast("str", trial["label"])].add(trial.get("implementation_commit"))
        if by_code["baseline"] != {refs["baseline"]}:
            errors.append("baseline did not execute the expected checkout commit")
        if by_code["candidate"] != {refs["candidate"]}:
            errors.append("candidate did not execute the expected checkout commit")
    timings = (
        {
            phase: {clock: _metrics(trials, phase, clock) for clock in ("wall", "cpu")}
            for phase in _TIMINGS
        }
        if not errors
        else {}
    )
    return {
        "schema": _SCHEMA,
        "qualified": not errors,
        "qualifier_failures": errors,
        "checkout_commits": refs,
        "cpu_affinity": cores,
        "timings": timings,
        "peak_process_rss_kib": _peak_rss(trials) if not errors else {},
        "shape_outliers": _shape_outliers(trials),
        "runs": trials,
        "limitations": [
            "A first profile is measured after a separate initial index sync.",
            "Both bounded group and site cursor continuations are measured.",
            "Python and OS caches may vary between paired process executions.",
            "No source edit is induced; source drift is covered by regression tests.",
            "Version-neutral shape fingerprints omit implementation and cursor hashes.",
            "Any visible shape mismatch disqualifies the comparison. "
            "Outlier indices are diagnostic only.",
        ],
    }


def _record_report(report: dict[str, object], output: Path | None) -> None:
    data = json.dumps(report, indent=2, sort_keys=True) + "\n"
    if output is not None:
        output.write_text(data, encoding="utf-8")
    sys.stdout.write(data)


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", type=Path, required=True)
    parser.add_argument("--candidate", type=Path, required=True)
    parser.add_argument("--workspace", type=Path, required=True)
    parser.add_argument("--scope", default="classification_engine")
    parser.add_argument("--limit", type=int, default=5)
    parser.add_argument("--overlap-file-limit", type=int, default=128)
    parser.add_argument("--replays", type=int, default=4)
    parser.add_argument("--page-cap", type=int, default=16)
    parser.add_argument("--rounds", type=int, default=5)
    parser.add_argument("--seed", type=int, default=44)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if (
        min(
            args.rounds,
            args.limit,
            args.overlap_file_limit,
            args.replays,
            args.page_cap,
        )
        < 1
    ):
        parser.error("rounds, limit, file-limit, replays and page-cap must be positive")
    return args


def main() -> None:
    args = _parse_args()
    cores = _affinity()
    refs = {
        "baseline": _clean_ref(args.baseline),
        "candidate": _clean_ref(args.candidate),
        "workspace": _clean_ref(args.workspace),
    }
    if refs["baseline"] == refs["candidate"]:
        raise ValueError("baseline and candidate must be distinct commits")
    trials: list[dict[str, object]] = []
    rng = random.Random(args.seed)
    try:
        for round_number in range(args.rounds):
            order = [("baseline", args.baseline), ("candidate", args.candidate)]
            rng.shuffle(order)
            for label, checkout in order:
                observed = _run_checkout(args, checkout)
                trials.append({**observed, "label": label, "round": round_number})
    except (RuntimeError, ValueError, subprocess.TimeoutExpired) as exc:
        report = _build_report(trials, cores, refs)
        report["qualified"] = False
        report["qualifier_failures"] = [
            *cast("list[str]", report["qualifier_failures"]),
            str(exc),
        ]
        report["timings"] = {}
        report["peak_process_rss_kib"] = {}
        _record_report(report, args.output)
        raise SystemExit(1) from exc
    report = _build_report(trials, cores, refs)
    _record_report(report, args.output)
    if not report["qualified"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
