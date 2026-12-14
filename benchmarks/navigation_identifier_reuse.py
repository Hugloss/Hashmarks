"""Two-CPU paired microbenchmark of repeated overlap identifier spelling.

This is *not* an end-to-end CodeMap benchmark. It exercises only the
_Observations.name producer with fixed synthetic sites, using the original
source-name normalization as a comparison. It does not time source reads,
indexing, AST parsing, group pagination or request synchronization.

Run from repository root with an installed Hashmarks environment:
    python benchmarks/navigation_identifier_reuse.py
"""

from __future__ import annotations

import gc
import json
import os
import random
import statistics
import sys
import time
from itertools import combinations

from hashmarks.codemap import navigation_overlap as overlap

_UNIQUE_NAMES = 54
_REPETITIONS = (1, 2, 4, 8, 32)
_PAIRED_ROUNDS = 25
_ITERATIONS_PER_ROUND = 50
_RANDOM_SEED = 44


def _baseline(sites: list[overlap.OverlapSite]) -> dict[tuple[str, str], list[overlap.OverlapSite]]:
    facts = overlap._Observations()
    for site in sites:
        name = site.name
        terms = sorted(set(overlap.identifier_terms(name)) - {name.lower()})
        if len(terms) >= 2:
            for pair in combinations(terms[:6], 2):
                facts.names["symbol", " ".join(pair)].append(site)
        elif len(name) >= 5 and not name.startswith("__"):
            facts.names["symbol", name.lower()].append(site)
    return facts.names


def _optimized(
    sites: list[overlap.OverlapSite],
) -> dict[tuple[str, str], list[overlap.OverlapSite]]:
    facts = overlap._Observations()
    for site in sites:
        facts.name("symbol", site)
    return facts.names


def _restrict_two_cores() -> list[int]:
    if not hasattr(os, "sched_getaffinity") or not hasattr(os, "sched_setaffinity"):
        raise RuntimeError("Two-CPU benchmark requires Linux process affinity")
    available = sorted(os.sched_getaffinity(0))
    if len(available) < 2:
        raise RuntimeError("At least two available CPUs are required")
    cores = available[:2]
    os.sched_setaffinity(0, set(cores))
    return cores


def _paired(sites: list[overlap.OverlapSite]) -> dict[str, float]:
    assert _baseline(sites) == _optimized(sites)
    rng = random.Random(_RANDOM_SEED)
    recorded: dict[str, list[float]] = {"baseline": [], "optimized": []}
    gc.collect()
    enabled = gc.isenabled()
    if enabled:
        gc.disable()
    try:
        for _ in range(_PAIRED_ROUNDS):
            operations = [("baseline", _baseline), ("optimized", _optimized)]
            rng.shuffle(operations)
            for name, operation in operations:
                start = time.perf_counter_ns()
                for _ in range(_ITERATIONS_PER_ROUND):
                    operation(sites)
                elapsed = time.perf_counter_ns() - start
                recorded[name].append(elapsed / _ITERATIONS_PER_ROUND)
    finally:
        if enabled:
            gc.enable()
    old = statistics.median(recorded["baseline"])
    new = statistics.median(recorded["optimized"])
    return {
        "baseline_ms": round(old / 1e6, 6),
        "optimized_ms": round(new / 1e6, 6),
        "isolated_speedup": round(old / new, 4),
    }


def main() -> None:
    cores = _restrict_two_cores()
    results = {}
    for repetitions in _REPETITIONS:
        sites = [
            overlap.OverlapSite(
                f"src/mod_{index}.py", number + 1, f"Plan_Resolver_{number:02d}_Option"
            )
            for index in range(repetitions)
            for number in range(_UNIQUE_NAMES)
        ]
        results[str(repetitions)] = _paired(sites)
    report = json.dumps(
            {
                "schema": "hashmarks.navigation-name-reuse-benchmark.v1",
                "python": sys.version.split()[0],
                "cpu_affinity": cores,
                "unique_names": _UNIQUE_NAMES,
                "paired_rounds": _PAIRED_ROUNDS,
                "iterations_per_round": _ITERATIONS_PER_ROUND,
                "repetitions": results,
                "scope": "isolated synthetic identifier producer only",
            },
            indent=2,
            sort_keys=True,
    )
    sys.stdout.write(report + "\n")


if __name__ == "__main__":
    main()
