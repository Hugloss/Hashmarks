from __future__ import annotations

import argparse
import sys
import time
from collections.abc import Mapping
from pathlib import Path
from typing import Any

if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from benchmarks.research_receipts import evaluate_with_receipt, work_identity
from hashmarks.codemap import CodeMap
from hashmarks.producer_identity import native_producer_implementation_identity
from hashmarks.test_shards import repository_content_identity
from scripts.repository_evaluation.common import (
    CASES_SCHEMA,
    RUN_SCHEMA,
    canonical_sha256,
    evaluator_implementation_identity,
    load_json,
    write_json,
)
from scripts.repository_evaluation.operations import observe_case


def _repository_identity(codemap: CodeMap) -> str:
    excluded = [codemap.state_dir]
    artifact_path = getattr(getattr(codemap, "artifacts", None), "db_path", None)
    if isinstance(artifact_path, Path):
        excluded.append(artifact_path)
    return repository_content_identity(
        codemap.workspace,
        excluded_paths=tuple(excluded),
    )


def _case_bound(value: object, default: int) -> int:
    if not value:
        return default
    if not isinstance(value, (int, float, str)):
        raise ValueError("case bounds must be numeric")
    return int(value)


def _case_result(codemap: CodeMap, case: Mapping[str, object]) -> dict[str, Any]:
    operation = str(case.get("operation") or "")
    if operation != "task_action_map":
        started = time.perf_counter_ns()
        return {
            "operation": operation,
            "packet": observe_case(codemap, case),
            "elapsed_ns": time.perf_counter_ns() - started,
        }
    task = str(case.get("task") or "")
    limit = _case_bound(case.get("limit"), 20)
    started = time.perf_counter_ns()
    with codemap.reads.session(diagnostics=True):
        hits = codemap.search.find_task(task, limit=limit)
        action = codemap.tasks.action_map(
            task,
            limit=limit,
            per_role=_case_bound(case.get("per_role"), 3),
        )
        diagnostics = codemap.reads.diagnostics()
    return {
        "task": task,
        "retrieval": [
            {
                "path": hit.path,
                "name": hit.name,
                "qualname": hit.qualname,
                "score": hit.score,
                "kind": hit.kind,
            }
            for hit in hits
        ],
        "action": action,
        "diagnostics": diagnostics,
        "elapsed_ns": time.perf_counter_ns() - started,
    }


def _validate_pinned_checkout(
    manifest: Mapping[str, object], workspace: Path, receipts_dir: Path
) -> None:
    if "repository_identity" not in manifest:
        return
    if receipts_dir.resolve().is_relative_to(workspace):
        raise ValueError(
            "keep pinned evaluation receipts outside the observed repository"
        )
    if manifest["repository_identity"] != repository_content_identity(workspace):
        raise ValueError("case manifest does not match the observed repository")


def run_cases(
    *,
    workspace: Path,
    cases_path: Path,
    receipts_dir: Path,
    producer_artifact_identity: str | None = None,
    shard_count: int = 1,
    shard_index: int = 0,
) -> dict[str, Any]:
    cases_doc = load_json(cases_path, schema=CASES_SCHEMA)
    cases = cases_doc.get("cases")
    if not isinstance(cases, list) or not cases:
        raise ValueError("repository evaluation requires a non-empty cases list")
    _validate_case_membership(cases)
    if shard_count < 1 or not 0 <= shard_index < shard_count:
        raise ValueError("invalid repository evaluation shard")
    selected_cases = [
        case for index, case in enumerate(cases) if index % shard_count == shard_index
    ]

    workspace = workspace.resolve()
    _validate_pinned_checkout(cases_doc, workspace, receipts_dir)
    producer_identity = native_producer_implementation_identity()
    started = time.perf_counter_ns()
    rows: list[dict[str, object]] = []
    counters = {"reused": 0, "created": 0}

    shard_state = (receipts_dir / f".state-{shard_index}").resolve()
    shard_state.mkdir(parents=True, exist_ok=True)
    with CodeMap(
        workspace,
        state_dir=shard_state,
        artifact_db=shard_state / "artifacts.sqlite3",
    ) as codemap:
        sync = codemap.index.sync()
        repository_identity = _repository_identity(codemap)
        if (
            cases_doc.get("repository_identity", repository_identity)
            != repository_identity
        ):
            raise ValueError("pinned repository changed during indexing")
        protocol_identity = "sha256:" + canonical_sha256(
            {
                "schema": CASES_SCHEMA,
                "suite": cases_doc.get("suite"),
                "cases_sha256": canonical_sha256(cases_doc),
                "repository_identity": repository_identity,
                "producer_implementation_identity": producer_identity,
                "producer_artifact_identity": producer_artifact_identity,
                "evaluator_implementation_identity": evaluator_implementation_identity(),
            }
        )

        for case in selected_cases:
            if not isinstance(case, Mapping):
                raise ValueError("repository evaluation case must be an object")
            case_id = str(case.get("id") or "")
            if not case_id:
                raise ValueError("repository evaluation case id is required")
            result, was_reused = evaluate_with_receipt(
                receipt_path=receipts_dir / f"{case_id}.json",
                identity=work_identity(
                    protocol_identity=protocol_identity,
                    work_id=case_id,
                    work_payload={
                        "case": dict(case),
                        "repository_identity": repository_identity,
                        "producer_implementation_identity": producer_identity,
                    },
                    lane="repository-evaluation",
                ),
                evaluate=lambda case=case: _case_result(codemap, case),
            )
            counters["reused"] += int(was_reused)
            counters["created"] += int(not was_reused)
            rows.append(
                {
                    "id": case_id,
                    "receipt_reused": was_reused,
                    "result": result,
                }
            )

        _validate_pinned_checkout(cases_doc, workspace, receipts_dir)

    return {
        "schema": RUN_SCHEMA,
        "suite": cases_doc.get("suite"),
        "protocol_identity": protocol_identity,
        "repository_identity": repository_identity,
        "producer_implementation_identity": producer_identity,
        "producer_artifact_identity": producer_artifact_identity,
        "codemap_generation": int(sync.generation),
        "cases_sha256": "sha256:" + canonical_sha256(cases_doc),
        "shard_count": shard_count,
        "shard_index": shard_index,
        "selected_case_count": len(selected_cases),
        "reused_cases": counters["reused"],
        "new_cases": counters["created"],
        "timing_comparable": counters["reused"] == 0,
        "elapsed_ns": time.perf_counter_ns() - started,
        "cases": rows,
        "authority": "repository-intelligence-measurement-only",
        "execution_authority": "external",
    }


def _validate_case_membership(cases: list[Any]) -> None:
    seen: set[str] = set()
    for case in cases:
        if not isinstance(case, Mapping):
            raise ValueError("repository evaluation case must be an object")
        case_id = case.get("id")
        if not isinstance(case_id, str) or not case_id:
            raise ValueError("repository evaluation case id is required")
        if case_id in seen:
            raise ValueError(f"duplicate repository evaluation case: {case_id}")
        if any(character in case_id for character in ("/", "\\", "\0")) or case_id in {
            ".",
            "..",
        }:
            raise ValueError("repository evaluation case id must be a receipt basename")
        seen.add(case_id)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--workspace", type=Path, required=True)
    parser.add_argument("--cases", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--receipts", type=Path, required=True)
    parser.add_argument("--producer-artifact-identity")
    parser.add_argument("--shard-count", type=int, default=1)
    parser.add_argument("--shard-index", type=int, default=0)
    args = parser.parse_args()
    result = run_cases(
        workspace=args.workspace,
        cases_path=args.cases,
        receipts_dir=args.receipts,
        producer_artifact_identity=args.producer_artifact_identity,
        shard_count=args.shard_count,
        shard_index=args.shard_index,
    )
    write_json(args.output, result)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
