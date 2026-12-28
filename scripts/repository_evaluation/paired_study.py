"""Model-free source checks for the paired study. EvalShot owns agent scoring."""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from collections import Counter
from pathlib import Path
from typing import Any

from hashmarks.test_shards import repository_content_identity

ROOT = (
    Path(__file__).resolve().parents[2]
    / "benchmarks/repository_evaluation/manifests/paired_study_v3"
)
V3_SHA256 = "7c70444969dec58b8650afd1d25c1e6614bf228af8b1125305310f9d4f354017"


def _digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _lock() -> dict[str, Any]:
    data = (ROOT / "lock.json").read_bytes()
    if _digest(data) != V3_SHA256:
        raise ValueError("the v3 study lock changed")
    return json.loads(data)


def _checked_bytes(name: str, lock: dict[str, Any]) -> bytes:
    data = (ROOT / name).read_bytes()
    if _digest(data) != lock["files"][name]:
        raise ValueError(f"{name} changed. Version the study before reuse")
    return data


def _questions(lock: dict[str, Any]) -> dict[str, dict[str, str]]:
    questions = {}
    for case in json.loads(_checked_bytes("cases.json", lock)):
        if set(case) != {"id", "repository", "family", "prompt"}:
            raise ValueError("unexpected worker case field")
        if not all(isinstance(v, str) and v.strip() for v in case.values()):
            raise ValueError("invalid case value")
        if case["id"] in questions or case["repository"] not in lock["corpora"]:
            raise ValueError("duplicate case or unknown corpus")
        questions[case["id"]] = case
    return questions


def worker_prompt(case_id: str) -> str:
    """Export a single question. Never load the controller's answers or edits."""
    cases = _questions(_lock())
    if case_id not in cases:
        raise ValueError("unknown public case")
    return cases[case_id]["prompt"]


def _member(root: Path, relative: str) -> bytes:
    if Path(relative).is_absolute() or ".." in Path(relative).parts:
        raise ValueError("expected repository-relative path")
    path = root / relative
    if not path.is_relative_to(root) or path.resolve() != path or not path.is_file():
        raise ValueError("expected a regular file inside the selected corpus")
    return path.read_bytes()


def edited_bytes(source: bytes, edit: dict[str, Any]) -> bytes:
    """Check both endpoints of one literal edit without mutating a checkout."""
    old = edit["old"].encode()
    if not old or _digest(source) != edit["before_sha256"] or source.count(old) != 1:
        raise ValueError("incorrect edit baseline")
    result = source.replace(old, edit["new"].encode(), 1)
    if result == source or _digest(result) != edit["after_sha256"]:
        raise ValueError("incorrect edit result")
    return result


def _verify_source(root: Path, pin: dict[str, str]) -> None:
    def git(*args: str) -> str:
        return subprocess.check_output(
            ["git", "-C", str(root), *args], text=True
        ).strip()

    if git("rev-parse", "HEAD", "HEAD^{tree}").splitlines() != [
        pin["commit"],
        pin["tree"],
    ]:
        raise ValueError("incorrect corpus commit or tree")
    if git(
        "--no-optional-locks",
        "status",
        "--porcelain",
        "--ignored",
        "--untracked-files=all",
    ):
        raise ValueError("expected a pristine corpus with no extra inputs")
    if _digest(_member(root, "AGENTS.md")) != pin["instructions_sha256"]:
        raise ValueError("repository instructions changed")
    if repository_content_identity(root) != pin["content_identity"]:
        raise ValueError("observed corpus bytes changed")


def _verify_witnesses(root: Path, rule: dict[str, Any]) -> None:
    if not rule["witnesses"] or not rule["expected"]:
        raise ValueError("missing independent source evidence")
    for item in rule["witnesses"]:
        lines = _member(root, item["path"]).splitlines(keepends=True)
        line = item["line"]
        if not 1 <= line <= len(lines) or _digest(lines[line - 1]) != item["sha256"]:
            raise ValueError("source witness changed")


def verify(sources: dict[str, Path]) -> dict[str, int]:
    """Require both clean source checkouts and reconcile every public fixture."""
    lock = _lock()
    questions = _questions(lock)
    oracles = json.loads(_checked_bytes("oracles.json", lock))
    edits = json.loads(_checked_bytes("edits.json", lock))
    if lock["version"] != 3 or sources.keys() != lock["corpora"].keys():
        raise ValueError("expected both v3 corpora")
    phases = {"cycle": "before-read", "change": "between-reads"}
    required = {k for k, q in questions.items() if q["family"] in phases}
    if oracles.keys() != questions.keys() or edits.keys() != required:
        raise ValueError("case, oracle or edit membership mismatch")
    for name, source in sources.items():
        _verify_source(source.resolve(), lock["corpora"][name])
    counts: Counter[str] = Counter()
    for key, case in questions.items():
        root = sources[case["repository"]].resolve()
        _verify_witnesses(root, oracles[key])
        if key in edits:
            edit = edits[key]
            if edit["phase"] != phases[case["family"]]:
                raise ValueError("incorrect observation phase")
            edited_bytes(_member(root, edit["path"]), edit)
        counts[case["repository"]] += 1
    return dict(counts)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    check = commands.add_parser("verify", help="verify the two independent checkouts")
    check.add_argument("--hashmarks", type=Path, required=True)
    check.add_argument("--evalshot", type=Path, required=True)
    prompt = commands.add_parser("prompt", help="emit only the selected public prompt")
    prompt.add_argument("case_id")
    args = parser.parse_args()
    if args.action == "prompt":
        sys.stdout.write(worker_prompt(args.case_id))
    else:
        sys.stdout.write(
            json.dumps(verify({"hashmarks": args.hashmarks, "evalshot": args.evalshot}))
            + "\n"
        )


if __name__ == "__main__":
    main()
