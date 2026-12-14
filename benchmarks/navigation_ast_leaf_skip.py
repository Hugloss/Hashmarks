"""Two-CPU paired declaration-discovery benchmark on real Python source files.

This parses each source file once *outside* timing. It compares the prior
statement-only breadth-first visitor with safe leaf-statement pruning.
It does not measure source freshness, repository sync, indexing, body-shape
analysis, pagination or complete Hashmarks navigation latency.

Example:
    python benchmarks/navigation_ast_leaf_skip.py --workspace ../classification-engine
"""

from __future__ import annotations

import argparse
import ast
import gc
import json
import os
import random
import statistics
import sys
import time
from collections import deque
from pathlib import Path

from hashmarks.python_ast_cache import iter_python_statement_contexts

_LEAVES = (
    ast.Assign,
    ast.AnnAssign,
    ast.AugAssign,
    ast.Return,
    ast.Raise,
    ast.Delete,
    ast.Assert,
    ast.Expr,
    ast.Import,
    ast.ImportFrom,
    ast.Pass,
    ast.Break,
    ast.Continue,
    ast.Global,
    ast.Nonlocal,
)
_CONTAINERS = (ast.stmt, ast.ExceptHandler, ast.match_case)
_DECLARATIONS = (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)


def _declarations(
    tree: ast.Module, *, skip_leaves: bool
) -> tuple[tuple[str, str, int, str], ...]:
    pending: deque[tuple[ast.AST, str]] = deque([(tree, "")])
    records: list[tuple[str, str, int, str]] = []
    while pending:
        node, owner = pending.popleft()
        if isinstance(node, _DECLARATIONS):
            owner = f"{owner}.{node.name}" if owner else node.name
            records.append((type(node).__name__, node.name, node.lineno, owner))
        if skip_leaves and isinstance(node, _LEAVES):
            continue
        pending.extend(
            (child, owner)
            for child in ast.iter_child_nodes(node)
            if isinstance(child, _CONTAINERS)
        )
    return tuple(records)


def _old_statement_walk(tree: ast.Module) -> tuple[tuple[str, str, int, str], ...]:
    return _declarations(tree, skip_leaves=False)


def _new_statement_walk(tree: ast.Module) -> tuple[tuple[str, str, int, str], ...]:
    return _declarations(tree, skip_leaves=True)


def _old_function_index(
    tree: ast.Module,
) -> dict[str, list[ast.FunctionDef | ast.AsyncFunctionDef]]:
    index: dict[str, list[ast.FunctionDef | ast.AsyncFunctionDef]] = {}
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            index.setdefault(node.name, []).append(node)
    return index


def _new_function_index(
    tree: ast.Module,
) -> dict[str, list[ast.FunctionDef | ast.AsyncFunctionDef]]:
    index: dict[str, list[ast.FunctionDef | ast.AsyncFunctionDef]] = {}
    for node, _owner in iter_python_statement_contexts(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            index.setdefault(node.name, []).append(node)
    return index


def _old_qualname_index(
    tree: ast.Module,
) -> dict[str, list[ast.FunctionDef | ast.AsyncFunctionDef]]:
    index: dict[str, list[ast.FunctionDef | ast.AsyncFunctionDef]] = {}

    def visit(node: ast.AST, scope: tuple[str, ...]) -> None:
        if isinstance(node, _DECLARATIONS):
            scope = (*scope, node.name)
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                index.setdefault(".".join(scope), []).append(node)
        for child in ast.iter_child_nodes(node):
            if isinstance(child, _CONTAINERS):
                visit(child, scope)

    visit(tree, ())
    return index


def _new_qualname_index(
    tree: ast.Module,
) -> dict[str, list[ast.FunctionDef | ast.AsyncFunctionDef]]:
    index: dict[str, list[ast.FunctionDef | ast.AsyncFunctionDef]] = {}

    def visit(node: ast.AST, scope: tuple[str, ...]) -> None:
        if isinstance(node, _DECLARATIONS):
            scope = (*scope, node.name)
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                index.setdefault(".".join(scope), []).append(node)
        if isinstance(node, _LEAVES):
            return
        for child in ast.iter_child_nodes(node):
            if isinstance(child, _CONTAINERS):
                visit(child, scope)

    visit(tree, ())
    return index


def _two_cores() -> list[int]:
    if not hasattr(os, "sched_getaffinity") or not hasattr(os, "sched_setaffinity"):
        raise RuntimeError("two-CPU affinity requires Linux")
    available = sorted(os.sched_getaffinity(0))
    if len(available) < 2:
        raise RuntimeError("two-CPU affinity requires at least two available CPUs")
    cores = available[:2]
    os.sched_setaffinity(0, set(cores))
    return cores


def _corpus(root: Path, limit: int) -> tuple[list[ast.Module], int, int]:
    trees: list[ast.Module] = []
    total_bytes = skipped = 0
    excluded = {".venv", "venv", ".git", "node_modules", "dist", "build", "__pycache__"}
    for path in sorted(root.rglob("*.py")):
        if len(trees) >= limit:
            break
        if any(part in excluded for part in path.relative_to(root).parts):
            skipped += 1
            continue
        try:
            raw = path.read_bytes()
            if len(raw) > 120_000:
                skipped += 1
                continue
            tree = ast.parse(raw, filename=str(path))
        except (OSError, SyntaxError, UnicodeError, RecursionError, ValueError):
            skipped += 1
            continue
        if _declarations(tree, skip_leaves=False) != _declarations(
            tree, skip_leaves=True
        ):
            raise AssertionError(f"declaration mismatch in {path}")
        trees.append(tree)
        total_bytes += len(raw)
    if not trees:
        raise ValueError(f"no parseable Python source files found in {root}")
    return trees, total_bytes, skipped


def _paired(
    trees: list[ast.Module], rounds: int, iterations: int, mode: str
) -> dict[str, float]:
    samples: dict[str, list[float]] = {"previous": [], "optimized": []}
    if mode == "function-index":
        modes = [("previous", _old_function_index), ("optimized", _new_function_index)]
    elif mode == "qualname-index":
        modes = [("previous", _old_qualname_index), ("optimized", _new_qualname_index)]
    else:
        modes = [("previous", _old_statement_walk), ("optimized", _new_statement_walk)]
    rng = random.Random(44)
    gc.collect()
    enabled = gc.isenabled()
    gc.disable()
    try:
        for _ in range(rounds):
            ordered = list(modes)
            rng.shuffle(ordered)
            for label, operation in ordered:
                start = time.perf_counter_ns()
                for _ in range(iterations):
                    for tree in trees:
                        operation(tree)
                samples[label].append(
                    (time.perf_counter_ns() - start) / iterations / 1e6
                )
    finally:
        if enabled:
            gc.enable()
    before = statistics.median(samples["previous"])
    after = statistics.median(samples["optimized"])
    return {
        "previous_median_ms": round(before, 4),
        "optimized_median_ms": round(after, 4),
        "isolated_speedup": round(before / after, 4),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, required=True)
    parser.add_argument(
        "--mode",
        choices=("statement-leaves", "function-index", "qualname-index"),
        default="statement-leaves",
    )
    parser.add_argument("--max-files", type=int, default=110)
    parser.add_argument("--rounds", type=int, default=24)
    parser.add_argument("--iterations", type=int, default=8)
    args = parser.parse_args()
    if min(args.max_files, args.rounds, args.iterations) < 1:
        parser.error("max-files, rounds and iterations must be positive")
    cores = _two_cores()
    trees, total_bytes, skipped = _corpus(args.workspace, args.max_files)
    if args.mode in {"function-index", "qualname-index"}:
        old, new = (
            (_old_function_index, _new_function_index)
            if args.mode == "function-index"
            else (_old_qualname_index, _new_qualname_index)
        )
        for tree in trees:
            if old(tree) != new(tree):
                raise AssertionError(f"{args.mode} contents or order differed")
    report = {
        "schema": "hashmarks.navigation-ast-leaf-benchmark.v1",
        "python": sys.version.split()[0],
        "workspace": str(args.workspace.resolve()),
        "cpu_affinity": cores,
        "source_files_read_once": len(trees),
        "mode": args.mode,
        "total_source_bytes": total_bytes,
        "skipped_files": skipped,
        "paired_rounds": args.rounds,
        "iterations_per_round": args.iterations,
        "timings": _paired(trees, args.rounds, args.iterations, args.mode),
        "scope": "AST discovery/indexing only; parsing and repository operations excluded",
    }
    sys.stdout.write(json.dumps(report, indent=2, sort_keys=True) + "\n")


if __name__ == "__main__":
    main()
