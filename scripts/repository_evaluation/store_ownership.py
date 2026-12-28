"""Materialize paired store cases away from the self-repository under study."""

from __future__ import annotations

import argparse
from pathlib import Path

from .common import CASES_SCHEMA, GRADER_SCHEMA, load_json, write_json

_MANIFESTS = (
    Path(__file__).resolve().parents[2] / "benchmarks/repository_evaluation/manifests"
)
_ORIGINAL = "hashmarks/codemap/repository_index_store.py"
_RELOCATED = "hashmarks/store/_map_store.py"


def materialize(output: Path) -> None:
    """Preserve historical prompts and labels, changing only relocated evidence."""
    cases = []
    rules = {}
    for stem in (
        "exact_identifier_ownership",
        "second_pass_exact_symbol",
        "heldout-v1/hashmarks",
    ):
        prompts = load_json(_MANIFESTS / f"{stem}.cases.json", schema=CASES_SCHEMA)
        grader = load_json(_MANIFESTS / f"{stem}.grader.json", schema=GRADER_SCHEMA)
        for case in prompts["cases"]:
            key = case["id"]
            rule = grader["cases"][key]
            if rule["expected_edit_path"] == _ORIGINAL:
                cases.append(case)
                rules[key] = rule

    if len(cases) != 14 or len(rules) != len(cases):
        raise ValueError("store comparison requires all 14 distinct historical cases")
    _write_pair(output, "store-ownership-v1", cases, rules)
    for case in cases:
        case["task"] = case["task"].replace(_ORIGINAL, _RELOCATED)
    for rule in rules.values():
        rule["expected_edit_path"] = _RELOCATED
    rules["hashmarks:paths-under"].update(
        source_declaration_paths=[_RELOCATED],
        expected_verify_path="tests/test_store_queries.py",
        label_basis="WorkspaceMapStore.paths_under and its direct segment-boundary assertions",
    )
    _write_pair(output, "store-ownership-v2", cases, rules)


def _write_pair(
    output: Path, suite: str, cases: list[dict], rules: dict[str, dict]
) -> None:
    write_json(
        output / f"{suite}.cases.json",
        {"schema": CASES_SCHEMA, "suite": suite, "cases": cases},
    )
    write_json(
        output / f"{suite}.grader.json",
        {"schema": GRADER_SCHEMA, "suite": suite, "cases": rules},
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    materialize(parser.parse_args().output)
