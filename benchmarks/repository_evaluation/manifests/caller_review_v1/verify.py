"""Model-free controller checks using the pinned EvalShot oracle. No agent runs."""

from __future__ import annotations

import hashlib
import importlib
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read(name: str) -> dict[str, Any]:
    doc = json.loads((ROOT / name).read_bytes())
    if not isinstance(doc, dict):
        raise ValueError(name)
    return doc


def rows(name: str) -> list[dict[str, Any]]:
    doc = json.loads((ROOT / name).read_bytes())
    if not isinstance(doc, list) or not all(isinstance(item, dict) for item in doc):
        raise ValueError(name)
    return doc


def check(value: bool, message: str) -> None:
    if not value:
        raise ValueError(message)


def verify_plan(lock: dict[str, Any], count: int) -> None:
    plan = lock["design"]
    pairs = count
    for axis in ("interfaces", "cache", "efforts", "replicate_ids", "comparators"):
        choices = plan[axis]
        check(len(choices) == len(set(choices)) == 2, axis)
        pairs *= len(choices)
    check(
        plan["planned_public"]
        == {"cases": count, "pairs": pairs, "attempts": 2 * pairs},
        "scheduled public pairs",
    )
    check(lock["live_admitted"] is False, "controller handoff only")


def verify_inputs(lock: dict[str, Any]) -> None:
    for name, sha in lock["inputs_sha256"].items():
        check(digest(ROOT / name) == sha, name)
    cases = rows("cases.json")
    verify_plan(lock, len(cases))
    fixtures = read("fixtures.json")
    controls = read("synthetic-controls.json")
    ids = {case["id"] for case in cases}
    check(ids == set(fixtures) | {"review751"} and len(cases) == len(ids), "cases")
    check(set(fixtures) == set(controls), "synthetic oracle membership")
    check({case["issue"] for case in cases} == set(range(843, 850)), "coverage")
    for key, fixture in fixtures.items():
        phases = ("before", "after") if key == "replacement" else ("before",)
        for phase in phases:
            files = fixture[phase]
            hashes = {}
            for name, source in files.items():
                check(Path(name).name == name and name not in ("", ".", ".."), name)
                if name.endswith(".py"):
                    compile(source, name, "exec")
                hashes[name] = hashlib.sha256(source.encode()).hexdigest()
            check(hashes == fixture[phase + "_sha256"], key)


def verify_grader(es: Path, lock: dict[str, Any]) -> None:
    head = subprocess.check_output(
        ["git", "-C", str(es), "rev-parse", "HEAD"], text=True
    ).strip()
    check(head == lock["evalshot"]["commit"], "EvalShot revision")
    status = subprocess.check_output(
        ["git", "-C", str(es), "status", "--porcelain"], text=True
    )
    check(not status, "use a clean EvalShot checkout")
    sys.path.insert(0, str(es))
    oracles = importlib.import_module("benchmarks.adapters.oracles")
    model = importlib.import_module("benchmarks.harness.model")

    check(
        Path(oracles.__file__ or "").resolve() == es / "benchmarks/adapters/oracles.py",
        "oracle",
    )
    ctx = model.TrialContext(workspace=ROOT, control_root=ROOT, environment={})
    controls = read("synthetic-controls.json")
    for item in rows("challenges.json"):
        expected = controls[item["case"]]
        grader = oracles.ExpectedJsonOracle("caller-review", "1", expected, strict=True)
        message = item.get("message", json.dumps(expected))
        actual = grader.grade(ctx, model.Observation({"final_message": message}, ""))
        check(actual.payload["passed"] is item["pass"], item["name"])
        if message is None:
            check("missing" in actual.payload["reason"], "missing message")
        sys.stdout.write(item["name"] + " PASS\n")


def main() -> None:
    lock = read("preregistration.json")
    verify_inputs(lock)
    verify_grader(Path(sys.argv[1]).resolve(), lock)
    if len(sys.argv) > 2:
        corpus = Path(sys.argv[2]).resolve()
        for name, sha in lock["reviewed_source"]["witness_sha256"].items():
            check(digest(corpus / name) == sha, name)
        sys.stdout.write(
            "reviewed source witnesses match (not full workspace identity)\n"
        )


if __name__ == "__main__":
    main()
