"""Replay bounded dependency-query preservation against explicit source trees.

Run with the candidate's frozen dependency environment. Only the query owner
varies; both versions import the candidate's unchanged supporting owners.
This is supplementary qualification evidence, not an installed product surface.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import importlib
import json
import os
import random
import sys
import tempfile
import types
from collections.abc import Iterator, Mapping, Sequence
from pathlib import Path
from typing import cast

SOURCE_PATH = "hashmarks/codemap/dependency_resolution_query.py"
SEED = 1729
FIXTURES = 120
VARIANTS = 8
OPERATIONS = (
    "component",
    "inventory",
    "contexts",
    "module-owners",
    "dependencies",
    "dependents",
    "paths",
    "reachability",
)
KINDS = (
    "selection",
    "resolution-graph",
    "resolved-inventory",
    "module-ownership",
)


def _selections(rng: random.Random, contexts: Sequence[str]) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    for node in range(4):
        selected = [context for context in contexts if rng.randrange(3)] or [
            contexts[0]
        ]
        row: dict[str, object] = {
            "node_id": f"n{node}",
            "component_id": f"c{node}",
            "contexts": selected,
            "version": "1",
            "source": "registry",
            "evidence_sources": [f"source:{context}" for context in selected],
        }
        if rng.randrange(5) == 0:
            row["marker"] = "conditional"
        rows.append(row)
    return rows


def _relationships(
    rng: random.Random,
    contexts: Sequence[str],
    selections: Sequence[Mapping[str, object]],
) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    for context in contexts:
        for start in range(4):
            for target in range(4):
                if (
                    context not in cast(Sequence[str], selections[start]["contexts"])
                    or context
                    not in cast(Sequence[str], selections[target]["contexts"])
                    or rng.randrange(3)
                ):
                    continue
                edge: dict[str, object] = {
                    "source": f"n{start}",
                    "target": f"n{target}",
                    "context": context,
                    "kind": "dependency",
                    "evidence_sources": [f"source:{context}"],
                }
                if rng.randrange(4) == 0:
                    edge["marker"] = "conditional"
                rows.append(edge)
                if rng.randrange(4) == 0:
                    rows.append({**edge, "effective_scope": "duplicate"})
    return rows


def _coverage(rng: random.Random, contexts: Sequence[str]) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    for context in contexts:
        for kind in KINDS:
            mode = rng.randrange(5)
            if mode:
                rows.append(
                    {
                        "context": context,
                        "kind": kind,
                        "completeness": "incomplete" if mode in (1, 2) else "complete",
                        "truncation": "truncated" if mode == 2 else "complete",
                        "evidence_sources": [f"source:{context}"],
                    }
                )
    return rows


def _inventory(
    rng: random.Random, selections: Sequence[Mapping[str, object]]
) -> list[dict[str, object]]:
    return [
        {
            "node_id": row["node_id"],
            "context": context,
            "evidence_sources": [f"source:{context}"],
        }
        for row in selections
        for context in cast(Sequence[str], row["contexts"])
        if rng.randrange(3)
    ]


def _module_ownership(
    rng: random.Random,
    contexts: Sequence[str],
    selections: Sequence[Mapping[str, object]],
) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    for context in contexts:
        selected_owners = [
            row["node_id"]
            for row in selections
            if context in cast(Sequence[str], row["contexts"])
        ]
        rows.append(
            {
                "module": "module",
                "context": context,
                "owners": [] if rng.randrange(2) else selected_owners[:1],
                "completeness": "unknown" if rng.randrange(4) == 0 else "complete",
                "evidence_sources": [f"source:{context}"],
            }
        )
    return rows


def _snapshot(rng: random.Random, fixture: int) -> dict[str, object]:
    contexts = ["compile", "runtime"] if fixture % 2 else ["compile"]
    selections = _selections(rng, contexts)
    relationships = _relationships(rng, contexts, selections)
    coverage = _coverage(rng, contexts)
    inventory = _inventory(rng, selections)
    module_ownership = _module_ownership(rng, contexts, selections)
    return {
        "schema": "hashmarks.dependency-resolution.v3",
        "producer": {"kind": "neutral-review", "schema_version": "1"},
        "scope": {"environment": "bounded-review"},
        "contexts": contexts,
        "roots": [],
        "repository_inputs": [],
        "evidence_sources": [
            {
                "source_id": f"source:{context}",
                "kind": "neutral-review-source",
                "authorities": list(KINDS),
                "context": context,
                "completeness": "complete",
                "truncation": "complete",
            }
            for context in contexts
        ],
        "components": [
            {
                "component_id": f"c{node}",
                "name": f"component{node}",
                "ecosystem": "test",
            }
            for node in range(4)
        ],
        "selections": selections,
        "relationships": relationships,
        "coverage": coverage,
        "inventory": inventory,
        "module_ownership": module_ownership,
    }


def _request_selector(operation: str, variant: int) -> dict[str, object]:
    if operation == "component":
        return {"component_id": "missing" if variant % 2 else "c0"}
    if operation == "module-owners":
        return {"module": "missing" if variant % 2 else "module"}
    if operation != "inventory" or variant % 2:
        return {"node_id": "missing" if variant == 4 else f"n{variant % 4}"}
    return {}


def _query_request(operation: str, variant: int) -> dict[str, object]:
    request: dict[str, object] = {
        "operation": operation,
        **_request_selector(operation, variant),
    }
    if operation not in ("contexts", "component") and variant % 3:
        request["context"] = "runtime" if variant % 2 else "compile"
    if operation in ("paths", "reachability"):
        request["target_id"] = (
            "missing"
            if variant == 5
            else request["node_id"]
            if variant >= 6
            else f"n{(variant + 1) % 4}"
        )
    if operation in ("dependencies", "dependents", "paths", "reachability"):
        request["max_depth"] = 1 + variant % 3
        request["max_visits"] = 1 + variant
    if operation != "reachability":
        request["max_results"] = 1 + variant % 3
    return request


def _json_bytes(value: object) -> bytes:
    # Python equality collapses True, 1 and 1.0, even inside nested responses.
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode("utf-8")


def _query_outcome(
    module: types.ModuleType,
    observation: Mapping[str, object],
    request: Mapping[str, object],
) -> tuple[tuple[object, ...], bool]:
    supplied = copy.deepcopy(observation)
    supplied_request = copy.deepcopy(request)
    try:
        outcome = ("result", module.dependency_query(supplied, supplied_request))
    except ValueError as exc:
        outcome = ("error", type(exc).__name__, str(exc))
    mutated = _json_bytes((supplied, supplied_request)) != _json_bytes(
        (observation, request)
    )
    return outcome, mutated


def _observed_queries(
    modules: tuple[types.ModuleType, types.ModuleType],
    observation: Mapping[str, object],
) -> Iterator[tuple[dict[str, object], list[tuple[object, ...]], int]]:
    for operation in OPERATIONS:
        for variant in range(VARIANTS):
            request = _query_request(operation, variant)
            observations = [
                _query_outcome(module, observation, request) for module in modules
            ]
            yield (
                request,
                [row[0] for row in observations],
                sum(row[1] for row in observations),
            )


def _run_review(
    baseline: types.ModuleType,
    candidate: types.ModuleType,
    engine: types.ModuleType,
) -> dict[str, object]:
    counts: dict[str, int] = {
        "qualified_observations": 0,
        "equal_outcomes": 0,
        "equal_result_outcomes": 0,
        "equal_error_outcomes": 0,
        "input_mutations": 0,
    }
    mismatches: list[dict[str, object]] = []
    digest = hashlib.sha256()
    rng = random.Random(SEED)
    with tempfile.TemporaryDirectory(prefix="query-contract-review-") as temporary:
        with engine.CodeMap(Path(temporary)) as codemap:
            codemap.index.sync()
            for fixture in range(FIXTURES):
                observation = codemap.dependencies.observe(_snapshot(rng, fixture))
                counts["qualified_observations"] += 1
                for request, outcomes, mutations in _observed_queries(
                    (baseline, candidate), observation
                ):
                    counts["input_mutations"] += mutations
                    if _json_bytes(outcomes[0]) == _json_bytes(outcomes[1]):
                        counts["equal_outcomes"] += 1
                        counts[
                            "equal_error_outcomes"
                            if outcomes[0][0] == "error"
                            else "equal_result_outcomes"
                        ] += 1
                    else:
                        mismatches.append(
                            {
                                "fixture": fixture,
                                "request": request,
                                "baseline": outcomes[0],
                                "candidate": outcomes[1],
                            }
                        )
                    digest.update(_json_bytes([fixture, request, outcomes]))
    return {**counts, "mismatches": mismatches, "outcomes_sha256": digest.hexdigest()}


def _candidate_modules(root: Path) -> tuple[types.ModuleType, types.ModuleType]:
    sys.path.insert(0, str(root))
    query = importlib.import_module("hashmarks.codemap.dependency_resolution_query")
    engine = importlib.import_module("hashmarks.codemap.engine")
    for module, path in ((query, SOURCE_PATH), (engine, "hashmarks/codemap/engine.py")):
        if Path(str(module.__file__)).resolve() != (root / path).resolve():
            raise ValueError(f"import did not bind the selected candidate: {path}")
    return query, engine


def _baseline_module(source: bytes, path: Path) -> types.ModuleType:
    name = "hashmarks.codemap._query_preservation_review_baseline"
    module = types.ModuleType(name)
    module.__package__ = "hashmarks.codemap"
    module.__file__ = str(path)
    sys.modules[name] = module
    exec(compile(source, str(path), "exec"), module.__dict__)
    return module


def _arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--baseline", required=True, type=Path, help="Baseline source tree"
    )
    parser.add_argument(
        "--candidate", required=True, type=Path, help="Candidate source tree"
    )
    parser.add_argument(
        "--output", required=True, type=Path, help="JSON receipt destination"
    )
    return parser.parse_args()


def main() -> None:
    args = _arguments()
    roots = {"baseline": args.baseline.resolve(), "candidate": args.candidate.resolve()}
    source_paths = {label: root / SOURCE_PATH for label, root in roots.items()}
    sources = {label: path.read_bytes() for label, path in source_paths.items()}
    candidate, engine = _candidate_modules(roots["candidate"])
    baseline = _baseline_module(sources["baseline"], source_paths["baseline"])
    receipt = _run_review(baseline, candidate, engine)
    unchanged = {
        label: path.read_bytes() == sources[label]
        for label, path in source_paths.items()
    }
    passed = (
        receipt["equal_outcomes"] == FIXTURES * len(OPERATIONS) * VARIANTS
        and not receipt["mismatches"]
        and not receipt["input_mutations"]
        and all(unchanged.values())
    )
    receipt.update(
        {
            "scope": "Independent differential on full v3 observations qualified by CodeMap.dependencies.observe",
            "comparison": "Sorted compact JSON bytes for outcomes and input mutations",
            "source_path": SOURCE_PATH,
            "baseline_source_root": str(roots["baseline"]),
            "candidate_source_root": str(roots["candidate"]),
            "base_sha256": hashlib.sha256(sources["baseline"]).hexdigest(),
            "candidate_sha256": hashlib.sha256(sources["candidate"]).hexdigest(),
            "supporting_imports": "Candidate source tree; only the query owner varies",
            "baseline_source_unchanged": unchanged["baseline"],
            "candidate_source_unchanged": unchanged["candidate"],
            "seed": SEED,
            "fixture_count": FIXTURES,
            "cpu_affinity": sorted(os.sched_getaffinity(0)),
            "pytest_test_count": 0,
            "qualification": "Supplementary behavioral observation, not full-suite or complete-locality closure",
            "status": "passed" if passed else "failed",
        }
    )
    rendered = json.dumps(receipt, indent=2, sort_keys=True) + "\n"
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(rendered)
    sys.stdout.write(rendered)
    if not passed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
