from __future__ import annotations

import argparse
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Any

if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from scripts.repository_evaluation.common import (
    GRADER_SCHEMA,
    REPORT_SCHEMA,
    RUN_SCHEMA,
    load_json,
    write_json,
)
from scripts.repository_evaluation.fact_grading import grade_facts


def _classification(
    *,
    actual_path: str,
    ambiguous: bool,
    expected_path: str,
    expected_ambiguous: bool,
    wrong_resolved_classification: str,
) -> str:
    if expected_ambiguous:
        if actual_path and not ambiguous:
            return "FALSE_UNIQUE"
        return "AMBIGUOUS_EXPECTED" if ambiguous else "NO_ANSWER"
    if not actual_path:
        return "NO_ANSWER"
    if actual_path == expected_path:
        return "OVER_AMBIGUOUS" if ambiguous else "PASS"
    if ambiguous:
        return "WRONG_AMBIGUOUS"
    return wrong_resolved_classification


def _failure_stage(
    classification: str, expected_path: str, retrieval_paths: set[str]
) -> str:
    if classification in {"PASS", "AMBIGUOUS_EXPECTED", "OVER_AMBIGUOUS"}:
        return "CORRECT"
    if expected_path and expected_path not in retrieval_paths:
        return "RETRIEVAL_MISS"
    if classification in {"FALSE_UNIQUE", "WRONG_AMBIGUOUS", "NO_ANSWER"}:
        return "AMBIGUITY_ERROR"
    if classification == "WRONG_VERIFIER":
        return "VERIFICATION_PROJECTION_DISPLACEMENT"
    if classification == "CONSUMER_ACTION_LEAK":
        return "AUTHORITY_BOUNDARY_ERROR"
    return "ACTION_PROJECTION_DISPLACEMENT"


def _observed_action_fields(action: Mapping[str, object]) -> dict[str, object]:
    edit_value = action.get("edit")
    ambiguity_value = action.get("ambiguity")
    verify_value = action.get("verify")
    authority_value = action.get("ownership_authority")
    edit = edit_value if isinstance(edit_value, Mapping) else {}
    ambiguity = ambiguity_value if isinstance(ambiguity_value, Mapping) else {}
    verify = verify_value if isinstance(verify_value, Mapping) else {}
    authority = authority_value if isinstance(authority_value, Mapping) else {}
    return {
        "path": str(edit.get("path") or ""),
        "qualname": str(edit.get("qualname") or ""),
        "ambiguous": bool(ambiguity.get("ambiguous")),
        "verify_path": str(verify.get("path") or ""),
        "consumer_action": str(authority.get("consumer_action") or ""),
    }


def _grade_case(
    case_id: str, item: Mapping[str, object], rule: Mapping[str, object]
) -> dict[str, object]:
    result = item.get("result")
    if isinstance(result, Mapping) and "checks" in rule:
        return dict(grade_facts(case_id, result, rule))
    action = result.get("action") if isinstance(result, Mapping) else None
    if not isinstance(action, Mapping):
        raise ValueError(f"missing task action result for {case_id}")
    observed = _observed_action_fields(action)
    actual_path = str(observed["path"])
    actual_qualname = str(observed["qualname"])
    expected_path = str(rule.get("expected_edit_path") or "")
    expected_qualname = str(rule.get("expected_edit_qualname") or "")
    expected_ambiguous = bool(rule.get("must_be_ambiguous", False))
    ambiguous = bool(observed["ambiguous"])
    classification = _classification(
        actual_path=actual_path,
        ambiguous=ambiguous,
        expected_path=expected_path,
        expected_ambiguous=expected_ambiguous,
        wrong_resolved_classification=str(
            rule.get("classification_on_wrong_resolved_edit") or "FALSE_SAFE_EDIT"
        ),
    )
    if (
        classification == "PASS"
        and expected_qualname
        and actual_qualname != expected_qualname
    ):
        classification = "OTHER_FAILURE"
    expected_verify_path = str(rule.get("expected_verify_path") or "")
    if (
        classification == "PASS"
        and expected_verify_path
        and observed["verify_path"] != expected_verify_path
    ):
        classification = "WRONG_VERIFIER"
    expected_consumer_action = str(rule.get("expected_consumer_action") or "")
    if (
        classification in {"PASS", "AMBIGUOUS_EXPECTED"}
        and expected_consumer_action
        and observed["consumer_action"] != expected_consumer_action
    ):
        classification = "CONSUMER_ACTION_LEAK"
    retrieval = result.get("retrieval") if isinstance(result, Mapping) else None
    retrieval_paths = {
        str(row.get("path") or "")
        for row in (retrieval or ())
        if isinstance(row, Mapping)
    }
    return {
        "id": case_id,
        "classification": classification,
        "failure_stage": _failure_stage(classification, expected_path, retrieval_paths),
        "actual_edit_path": actual_path,
        "actual_edit_qualname": actual_qualname,
        "actual_ambiguous": ambiguous,
        "expected_edit_path": expected_path,
        "expected_edit_qualname": expected_qualname,
        "expected_ambiguous": expected_ambiguous,
        "actual_verify_path": observed["verify_path"],
        "expected_verify_path": expected_verify_path,
        "actual_consumer_action": observed["consumer_action"],
        "expected_consumer_action": expected_consumer_action,
    }


def _validate_grader_inputs(
    *, run: Mapping[str, object], grader: Mapping[str, object]
) -> None:
    for key in ("repository_identity", "cases_sha256"):
        if key in grader and (not grader[key] or run.get(key) != grader[key]):
            raise ValueError(f"grader requires a matching {key}")


def grade_run(
    *, run: Mapping[str, object], grader: Mapping[str, object]
) -> dict[str, Any]:
    _validate_grader_inputs(run=run, grader=grader)
    expected = grader.get("cases")
    if not isinstance(expected, Mapping):
        raise ValueError("repository evaluation grader cases must be an object")
    counters = {
        "PASS": 0,
        "FALSE_SAFE_EDIT": 0,
        "FALSE_UNIQUE": 0,
        "AMBIGUOUS_EXPECTED": 0,
        "OVER_AMBIGUOUS": 0,
        "WRONG_AMBIGUOUS": 0,
        "NO_ANSWER": 0,
        "OTHER_FAILURE": 0,
        "WRONG_VERIFIER": 0,
        "CONSUMER_ACTION_LEAK": 0,
    }
    rows: list[dict[str, object]] = []
    seen: set[str] = set()

    cases = run.get("cases", [])
    if not isinstance(cases, list):
        raise ValueError("repository evaluation cases must be a list")
    for item in cases:
        if not isinstance(item, Mapping):
            raise ValueError("repository evaluation run case must be an object")
        case_id = str(item.get("id") or "")
        if not case_id or case_id in seen:
            raise ValueError(
                f"duplicate or empty repository evaluation result: {case_id}"
            )
        rule = expected.get(case_id)
        if not isinstance(rule, Mapping):
            raise ValueError(f"missing repository evaluation grader rule for {case_id}")
        row = _grade_case(case_id, item, rule)
        classification = str(row["classification"])
        counters.setdefault(classification, 0)
        counters[classification] += 1
        seen.add(case_id)
        rows.append(row)

    missing = sorted(set(map(str, expected)) - seen)
    return {
        "schema": REPORT_SCHEMA,
        "suite": run.get("suite"),
        "protocol_identity": run.get("protocol_identity"),
        "repository_identity": run.get("repository_identity"),
        "producer_implementation_identity": run.get("producer_implementation_identity"),
        "producer_artifact_identity": run.get("producer_artifact_identity"),
        "timing_comparable": run.get("timing_comparable"),
        "counters": counters,
        "missing_cases": missing,
        "complete": not missing
        and counters.get("INCOMPLETE", 0) == 0
        and counters.get("OTHER_FAILURE", 0) == 0,
        "cases": rows,
        "authority": "grader-only",
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--run", type=Path, required=True)
    parser.add_argument("--grader", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    run = load_json(args.run, schema=RUN_SCHEMA)
    grader = load_json(args.grader, schema=GRADER_SCHEMA)
    write_json(args.output, grade_run(run=run, grader=grader))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
