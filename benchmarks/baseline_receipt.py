"""Capture one pinned, comparable optimization baseline for this checkout.

This is a measurement harness, not a speed claim. It records only scalar
timings and counts from the public CodeMap API and the diagnostics surfaces,
with the implementation commit, Python version and CPU affinity bound to the
receipt. Future optimization candidates must be compared against a receipt
from the same harness on the same machine class, using interleaved pairs in
both orders (see docs/qualification/OPTIMIZATION_PREP.md).

Run from a checked-out, pinned Hashmarks source tree:
    PYTHONPATH=. python benchmarks/baseline_receipt.py \\
      --workspace . --output ../optimization-baseline.json
"""

from __future__ import annotations

import argparse
import ast
import json
import statistics
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable
from pathlib import Path
from typing import cast

import hashmarks
from benchmarks.navigation_profile_e2e import (
    _git_head,
    _two_cpu_affinity,
    _verify_package_owner,
)
from hashmarks.codemap import CodeMap
from hashmarks.codemap.navigation_body_shape import observe_python_body
from hashmarks.codemap.python_ast import lexical_records
from hashmarks.python_ast_cache import read_python_ast

_SCHEMA = "hashmarks.optimization-baseline.v1"


def _median_process_cpu(
    fn: Callable[[], object], *, trials: int
) -> dict[str, float | int | list[float]]:
    """Median process-CPU and wall time over repeated calls to *fn*."""
    cpu: list[float] = []
    wall: list[float] = []
    for _ in range(trials):
        before_wall = time.perf_counter()
        before_cpu = time.process_time()
        fn()
        wall.append(time.perf_counter() - before_wall)
        cpu.append(time.process_time() - before_cpu)
    return {
        "trials": trials,
        "median_wall_ms": round(statistics.median(wall) * 1000, 2),
        "median_cpu_ms": round(statistics.median(cpu) * 1000, 2),
        "cpu_ms": [round(value * 1000, 2) for value in cpu],
    }


def _clean_head(root: Path) -> str:
    head = _git_head(root)
    if head == "unavailable" or subprocess.check_output(
        ["git", "-C", str(root), "status", "--porcelain", "--untracked-files=normal"]
    ):
        raise ValueError("baseline requires a clean Git checkout")
    return head


def _package_inputs(
    package_root: Path,
) -> tuple[list[ast.FunctionDef | ast.AsyncFunctionDef], list[str]]:
    nodes: list[ast.FunctionDef | ast.AsyncFunctionDef] = []
    texts = []
    for path in sorted(package_root.rglob("*.py")):
        snapshot = read_python_ast(path)
        texts.append(snapshot.source)
        nodes.extend(
            node
            for node in ast.walk(snapshot.tree)
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        )
    return nodes, texts


def run_baseline(
    workspace: Path, *, scope: str, limit: int, file_limit: int
) -> dict[str, object]:
    package_root = Path(hashmarks.__file__).resolve().parent
    implementation = _clean_head(package_root.parent)
    corpus = _clean_head(workspace)
    affinity = _two_cpu_affinity()
    functions, texts = _package_inputs(package_root)
    with tempfile.TemporaryDirectory(prefix="hashmarks-baseline-") as directory:
        state = Path(directory)
        with CodeMap(
            workspace,
            state_dir=state / "state",
            artifact_db=state / "artifact.sqlite3",
        ) as cm:
            sync_started = time.perf_counter()
            publication = cm.index.sync()
            sync_wall = time.perf_counter() - sync_started
            profile = cm.structure.navigation_profile(
                path=scope,
                limit=limit,
                overlap=True,
                overlap_file_limit=file_limit,
                result_mode="diagnostics",
            )
    if (
        _clean_head(package_root.parent) != implementation
        or _clean_head(workspace) != corpus
    ):
        raise ValueError("baseline checkout changed during measurement")
    diagnostics = cast("dict[str, object]", profile["diagnostics"])
    accepted = cast("dict[str, object]", diagnostics["accepted_read"])
    return {
        "schema": _SCHEMA,
        "implementation_commit": implementation,
        "workspace_commit": corpus,
        "python": sys.version.split()[0],
        "cpu_affinity": affinity,
        "scope": scope,
        "limit": limit,
        "overlap_file_limit": file_limit,
        "cold_sync": {
            "wall_ms": round(sync_wall * 1000, 2),
            "indexed": publication.indexed,
            "reused_artifacts": publication.reused_artifacts,
            "parsed_artifacts": publication.parsed_artifacts,
            "phase_seconds": publication.economics.get("phase_seconds"),
        },
        "warm_first_profile": {
            "total_seconds": diagnostics.get("total_seconds"),
            "phase_seconds": accepted.get("phase_seconds"),
            "targets_reused": accepted.get("targets_reused"),
            "overlap_reused": accepted.get("overlap_reused"),
        },
        "body_observation": {
            "bodies": len(functions),
            **_median_process_cpu(
                lambda: [observe_python_body(node) for node in functions], trials=6
            ),
        },
        "lexical_records": {
            "files": len(texts),
            **_median_process_cpu(
                lambda: [lexical_records(text) for text in texts], trials=5
            ),
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, required=True)
    parser.add_argument("--scope", default="hashmarks")
    parser.add_argument("--limit", type=int, default=16)
    parser.add_argument("--overlap-file-limit", type=int, default=1024)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if not args.workspace.is_dir():
        parser.error("--workspace must be a readable directory")
    _verify_package_owner()
    report = run_baseline(
        args.workspace,
        scope=args.scope,
        limit=args.limit,
        file_limit=args.overlap_file_limit,
    )
    payload = json.dumps(report, indent=2, sort_keys=True) + "\n"
    if args.output is not None:
        args.output.write_text(payload, encoding="utf-8")
    sys.stdout.write(payload)


if __name__ == "__main__":
    main()
