import contextlib
import json
import subprocess
import sys
from pathlib import Path
from typing import TypedDict

import pytest
from contract_assertions import assert_records, assert_text

from hashmarks.codemap import CodeMap
from scripts.repository_evaluation.compare_runs import compare_runs
from scripts.repository_evaluation.grade_cases import grade_run
from scripts.repository_evaluation.merge_runs import merge_runs
from scripts.repository_evaluation.run_cases import run_cases


def _write(root: Path, rel: str, text: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _cases(path: Path) -> None:
    path.write_text(
        """{
  "schema": "hashmarks.repository-evaluation-cases.v1",
  "suite": "portable-evaluation",
  "cases": [
    {
      "id": "target",
      "operation": "task_action_map",
      "task": "optimize active_target",
      "limit": 20,
      "per_role": 3
    }
  ]
}
""",
        encoding="utf-8",
    )


def _grader() -> dict[str, object]:
    return {
        "schema": "hashmarks.repository-evaluation-grader.v1",
        "suite": "portable-evaluation",
        "cases": {
            "target": {
                "expected_edit_path": "src/live.py",
                "expected_edit_qualname": "active_target",
                "must_be_ambiguous": False,
            }
        },
    }


def test_repository_evaluation_scripts_are_directly_executable() -> None:
    root = Path(__file__).resolve().parents[1]
    for name in (
        "run_cases.py",
        "grade_cases.py",
        "compare_runs.py",
        "merge_runs.py",
        "profile_cases.py",
        "compare_profiles.py",
        "merge_profiles.py",
        "run_heldout.py",
    ):
        completed = subprocess.run(
            [
                sys.executable,
                str(root / "scripts/repository_evaluation" / name),
                "--help",
            ],
            cwd=root,
            check=False,
            capture_output=True,
            text=True,
        )
        assert completed.returncode == 0, completed.stderr


def test_repository_evaluation_separates_public_cases_from_grader_and_reuses_exact_receipt(
    tmp_path: Path,
) -> None:
    repo = tmp_path / "repo"
    _write(repo, "src/live.py", "def active_target():\n    return 1\n")
    cases = tmp_path / "cases.json"
    receipts = tmp_path / "receipts"
    _cases(cases)

    first = run_cases(workspace=repo, cases_path=cases, receipts_dir=receipts)
    second = run_cases(workspace=repo, cases_path=cases, receipts_dir=receipts)
    report = grade_run(run=first, grader=_grader())

    assert first["new_cases"] == 1
    assert first["reused_cases"] == 0
    assert first["timing_comparable"] is True
    assert second["new_cases"] == 0
    assert second["reused_cases"] == 1
    assert second["timing_comparable"] is False
    assert report["counters"]["PASS"] == 1
    assert report["counters"]["FALSE_SAFE_EDIT"] == 0
    assert "expected_edit_path" not in first["cases"][0]["result"]


def test_repository_evaluation_receipt_rejects_target_repository_identity_drift(
    tmp_path: Path,
) -> None:
    repo = tmp_path / "repo"
    _write(repo, "src/live.py", "def active_target():\n    return 1\n")
    cases = tmp_path / "cases.json"
    receipts = tmp_path / "receipts"
    _cases(cases)
    run_cases(workspace=repo, cases_path=cases, receipts_dir=receipts)

    _write(repo, "src/live.py", "def active_target():\n    return 2\n")
    with pytest.raises(ValueError, match="receipt identity mismatch"):
        run_cases(workspace=repo, cases_path=cases, receipts_dir=receipts)


class SelectionOptions(TypedDict, total=False):
    shard_count: int


@pytest.mark.parametrize(
    ("case_rows", "options", "message"),
    [
        ([], {}, "non-empty cases list"),
        (["not-an-object"], {}, "case must be an object"),
        ([{"operation": "task_action_map", "task": "target"}], {}, "id is required"),
        (
            [{"id": "target", "operation": "unknown", "task": "target"}],
            {},
            "unsupported repository evaluation operation",
        ),
        (
            [{"id": "target", "operation": "task_action_map", "task": "target"}],
            {"shard_count": 0},
            "invalid repository evaluation shard",
        ),
    ],
)
def test_repository_evaluation_rejects_invalid_selection_contract(
    tmp_path: Path,
    case_rows: list[object],
    options: SelectionOptions,
    message: str,
) -> None:
    repo = tmp_path / "repo"
    _write(repo, "src/live.py", "def target():\n    return 1\n")
    cases = tmp_path / "cases.json"
    cases.write_text(
        json.dumps(
            {
                "schema": "hashmarks.repository-evaluation-cases.v1",
                "suite": "invalid-selection",
                "cases": case_rows,
            }
        ),
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match=message):
        run_cases(
            workspace=repo,
            cases_path=cases,
            receipts_dir=tmp_path / "receipts",
            **options,
        )


def test_repository_evaluation_grader_classifies_false_safe_edit() -> None:
    run = {
        "schema": "hashmarks.repository-evaluation-run.v1",
        "suite": "portable-evaluation",
        "protocol_identity": "sha256:run",
        "repository_identity": "sha256:repo:1",
        "producer_implementation_identity": "sha256:producer",
        "producer_artifact_identity": None,
        "timing_comparable": True,
        "cases": [
            {
                "id": "target",
                "result": {
                    "action": {
                        "edit": {"path": "src/wrong.py", "qualname": "wrong"},
                        "ambiguity": {"ambiguous": False},
                    }
                },
            }
        ],
    }
    report = grade_run(run=run, grader=_grader())
    assert report["counters"]["FALSE_SAFE_EDIT"] == 1
    assert report["counters"]["FALSE_UNIQUE"] == 0


def test_repository_evaluation_comparison_suppresses_resumed_timing() -> None:
    baseline = {
        "schema": "hashmarks.repository-evaluation-run.v1",
        "protocol_identity": "sha256:base",
        "producer_implementation_identity": "sha256:producer-a",
        "timing_comparable": True,
        "cases": [],
    }
    candidate = {
        "schema": "hashmarks.repository-evaluation-run.v1",
        "protocol_identity": "sha256:candidate",
        "producer_implementation_identity": "sha256:producer-b",
        "timing_comparable": False,
        "cases": [],
    }
    comparison = compare_runs(baseline=baseline, candidate=candidate)
    assert comparison["timing_comparable"] is False
    assert "suppressed" in comparison["timing_note"]


def test_repository_evaluation_shards_merge_without_duplicate_work(
    tmp_path: Path,
) -> None:
    repo = tmp_path / "repo"
    _write(repo, "src/live.py", "def active_target():\n    return 1\n")
    cases = tmp_path / "cases.json"
    cases.write_text(
        '{"schema":"hashmarks.repository-evaluation-cases.v1","suite":"portable-evaluation","cases":['
        '{"id":"a","operation":"task_action_map","task":"fix active_target"},'
        '{"id":"b","operation":"task_action_map","task":"optimize active_target"}]}'
    )
    receipts = tmp_path / "receipts"
    first = run_cases(
        workspace=repo,
        cases_path=cases,
        receipts_dir=receipts,
        shard_count=2,
        shard_index=0,
    )
    second = run_cases(
        workspace=repo,
        cases_path=cases,
        receipts_dir=receipts,
        shard_count=2,
        shard_index=1,
    )
    merged = merge_runs([first, second])
    assert merged["complete"] is True
    assert [row["id"] for row in merged["cases"]] == ["a", "b"]


def test_repository_evaluation_merge_rejects_invalid_identity_and_membership() -> None:
    base = {
        "suite": "suite",
        "protocol_identity": "sha256:protocol",
        "repository_identity": "sha256:repository",
        "producer_implementation_identity": "sha256:producer",
        "producer_artifact_identity": None,
        "cases_sha256": "sha256:cases",
        "shard_count": 2,
        "shard_index": 0,
        "cases": [{"id": "case-a"}],
    }
    with pytest.raises(ValueError, match="at least one"):
        merge_runs([])
    with pytest.raises(ValueError, match="identity mismatch: protocol_identity"):
        merge_runs([base, {**base, "protocol_identity": "sha256:other"}])
    with pytest.raises(ValueError, match="shard-count mismatch"):
        merge_runs([base, {**base, "shard_count": 3}])
    with pytest.raises(ValueError, match="case must be an object"):
        merge_runs([{**base, "cases": ["invalid"]}])
    with pytest.raises(ValueError, match="duplicate or empty"):
        merge_runs([base, {**base, "shard_index": 1}])


def test_repository_evaluation_grader_distinguishes_over_and_wrong_ambiguity() -> None:
    base = {
        "schema": "hashmarks.repository-evaluation-run.v1",
        "suite": "portable-evaluation",
        "protocol_identity": "sha256:x",
        "repository_identity": "sha256:r",
        "producer_implementation_identity": "sha256:p",
        "producer_artifact_identity": None,
        "timing_comparable": True,
    }
    over = {
        **base,
        "cases": [
            {
                "id": "target",
                "result": {
                    "retrieval": [{"path": "src/live.py"}],
                    "action": {
                        "edit": {"path": "src/live.py", "qualname": "active_target"},
                        "ambiguity": {"ambiguous": True},
                    },
                },
            }
        ],
    }
    wrong = {
        **base,
        "cases": [
            {
                "id": "target",
                "result": {
                    "retrieval": [{"path": "src/live.py"}],
                    "action": {
                        "edit": {"path": "src/wrong.py", "qualname": "wrong"},
                        "ambiguity": {"ambiguous": True},
                    },
                },
            }
        ],
    }
    assert grade_run(run=over, grader=_grader())["counters"]["OVER_AMBIGUOUS"] == 1
    report = grade_run(run=wrong, grader=_grader())
    assert report["counters"]["WRONG_AMBIGUOUS"] == 1
    assert report["cases"][0]["failure_stage"] == "AMBIGUITY_ERROR"


def test_repository_evaluation_grader_preserves_unknown_and_verifier_failures() -> None:
    run = {
        "cases": [
            {
                "id": "unknown",
                "result": {
                    "retrieval": [],
                    "action": {"edit": None, "ambiguity": {"ambiguous": False}},
                },
            },
            {
                "id": "verifier",
                "result": {
                    "retrieval": [{"path": "src/owner.py"}],
                    "action": {
                        "edit": {"path": "src/owner.py"},
                        "verify": {"path": "tests/test_other.py"},
                        "ambiguity": {"ambiguous": False},
                    },
                },
            },
            {
                "id": "intent",
                "result": {
                    "retrieval": [],
                    "action": {
                        "edit": None,
                        "ambiguity": {"ambiguous": True},
                        "ownership_authority": {"consumer_action": "edit"},
                    },
                },
            },
        ]
    }
    grader = {
        "cases": {
            "unknown": {"must_be_ambiguous": True},
            "verifier": {
                "expected_edit_path": "src/owner.py",
                "expected_verify_path": "tests/test_owner.py",
            },
            "intent": {
                "must_be_ambiguous": True,
                "expected_consumer_action": "external",
            },
        }
    }
    rows = {row["id"]: row for row in grade_run(run=run, grader=grader)["cases"]}
    assert rows["unknown"]["classification"] == "NO_ANSWER"
    assert rows["verifier"]["classification"] == "WRONG_VERIFIER"
    assert rows["intent"]["classification"] == "CONSUMER_ACTION_LEAK"


def test_heldout_corpus_keeps_answer_blind_cross_language_membership() -> None:
    root = (
        Path(__file__).resolve().parents[1]
        / "benchmarks/repository_evaluation/manifests/heldout-v1"
    )
    suite = json.loads((root / "suite.json").read_text(encoding="utf-8"))
    counts = {"python": 0, "typescript": 0}
    states: list[str] = []
    verifier_cases = 0
    ambiguous_cases = 0
    for definition in suite["repositories"].values():
        cases = json.loads(
            (root / definition["cases_file"]).read_text(encoding="utf-8")
        )["cases"]
        grader = json.loads(
            (root / definition["grader_file"]).read_text(encoding="utf-8")
        )["cases"]
        assert {case["id"] for case in cases} == set(grader)
        assert all("expected_edit_path" not in case for case in cases)
        counts[definition["language"]] += len(cases)
        for rule in grader.values():
            states.append(rule["qualification_state"])
            verifier_cases += bool(rule.get("expected_verify_path"))
            ambiguous_cases += bool(rule["must_be_ambiguous"])
            assert rule["source_declaration_paths"]
    assert counts == {"python": 12, "typescript": 12}
    assert states == ["qualification"] * 24
    assert verifier_cases >= 4
    assert ambiguous_cases >= 2


def test_hashmarks_heldout_owner_cases_are_answer_blind() -> None:
    root = (
        Path(__file__).resolve().parents[1]
        / "benchmarks/repository_evaluation/manifests/heldout-v1"
    )
    cases = json.loads((root / "hashmarks.cases.json").read_text(encoding="utf-8"))[
        "cases"
    ]
    grader = json.loads((root / "hashmarks.grader.json").read_text(encoding="utf-8"))[
        "cases"
    ]
    by_id = {row["id"]: row for row in cases}
    for case_id, rule in grader.items():
        if rule["must_be_ambiguous"]:
            continue
        symbol = rule["source_symbol"]
        assert symbol not in by_id[case_id]["task"]

    paths_task = by_id["hashmarks:paths-under"]["task"]
    assert "WorkspaceMapStore" not in paths_task
    assert "requested prefix" in paths_task
    assert "full CodeMap sync" in by_id["hashmarks:sync-remove-stale"]["task"]
    assert "repository file discovery" in by_id["hashmarks:prune-discovery"]["task"]
    assert "MCP surface" in by_id["hashmarks:mcp-task-evidence"]["task"]
    assert (
        "test-selection work-selection envelope"
        in by_id["hashmarks:repository-content-identity"]["task"]
    )


def test_repository_evaluation_grader_covers_classification_and_failure_stages() -> (
    None
):
    cases = [
        ("pass", "src/live.py", "active_target", False, ["src/live.py"]),
        ("qualname", "src/live.py", "wrong", False, ["src/live.py"]),
        ("no-answer", "", "", False, ["src/live.py"]),
        ("retrieval-miss", "src/wrong.py", "wrong", False, []),
        ("projection", "src/wrong.py", "wrong", False, ["src/live.py"]),
        ("expected-ambiguous", "", "", True, []),
        ("false-unique", "src/live.py", "active_target", False, []),
    ]
    run_rows = []
    grader_rows = {}
    for case_id, path, qualname, ambiguous, retrieval in cases:
        run_rows.append(
            {
                "id": case_id,
                "result": {
                    "retrieval": [{"path": value} for value in retrieval],
                    "action": {
                        "edit": {"path": path, "qualname": qualname},
                        "ambiguity": {"ambiguous": ambiguous},
                    },
                },
            }
        )
        grader_rows[case_id] = {
            "expected_edit_path": "src/live.py",
            "expected_edit_qualname": "active_target",
            "must_be_ambiguous": case_id in {"expected-ambiguous", "false-unique"},
        }

    report = grade_run(run={"cases": run_rows}, grader={"cases": grader_rows})
    by_id = {row["id"]: row for row in report["cases"]}
    assert by_id["pass"]["classification"] == "PASS"
    assert by_id["qualname"]["classification"] == "OTHER_FAILURE"
    assert by_id["no-answer"]["classification"] == "NO_ANSWER"
    assert by_id["retrieval-miss"]["failure_stage"] == "RETRIEVAL_MISS"
    assert by_id["projection"]["failure_stage"] == "ACTION_PROJECTION_DISPLACEMENT"
    assert by_id["expected-ambiguous"]["classification"] == "AMBIGUOUS_EXPECTED"
    assert by_id["false-unique"]["classification"] == "FALSE_UNIQUE"
    assert report["complete"] is False


@pytest.mark.parametrize(
    ("run", "grader", "message"),
    [
        ({"cases": []}, {"cases": []}, "grader cases must be an object"),
        ({"cases": ["bad"]}, {"cases": {}}, "run case must be an object"),
        (
            {"cases": [{"id": "unknown"}]},
            {"cases": {}},
            "missing repository evaluation grader rule",
        ),
        (
            {"cases": [{"id": "target", "result": {}}]},
            {"cases": {"target": {}}},
            "missing task action result",
        ),
    ],
)
def test_repository_evaluation_grader_rejects_malformed_inputs(
    run: dict, grader: dict, message: str
) -> None:
    with pytest.raises(ValueError, match=message):
        grade_run(run=run, grader=grader)


def test_profile_comparison_uses_same_version_noise_floor() -> None:
    from scripts.repository_evaluation.compare_profiles import compare_profiles

    def doc(median: int) -> dict[str, object]:
        return {
            "schema": "hashmarks.repository-evaluation-profile.v1",
            "cases_sha256": "sha256:cases",
            "repository_identity": "sha256:repository",
            "producer_implementation_identity": "sha256:observer",
            "evaluator_implementation_identity": "sha256:evaluator",
            "warmups": 2,
            "samples": 9,
            "shard_count": 1,
            "shard_index": 0,
            "cases": [
                {
                    "id": "x",
                    "median_ns": median,
                    "semantic_fingerprint": "sha256:same",
                    "semantic_stable": True,
                }
            ],
        }

    result = compare_profiles(
        baseline=doc(100), candidate=doc(94), repeat=doc(96), minimum_gain_pct=3.0
    )
    assert assert_records(result["cases"])[0]["same_version_noise_pct"] == 4.0
    assert assert_records(result["cases"])[0]["decision"] == "WIN"
    noisy = compare_profiles(
        baseline=doc(100), candidate=doc(94), repeat=doc(93), minimum_gain_pct=3.0
    )
    assert assert_records(noisy["cases"])[0]["decision"] == "NOISE_BAND"


def test_profile_comparison_uses_per_case_noise_not_global_p90() -> None:
    from scripts.repository_evaluation.compare_profiles import compare_profiles

    def doc(x: int, y: int) -> dict[str, object]:
        return {
            "schema": "hashmarks.repository-evaluation-profile.v1",
            "cases_sha256": "sha256:cases",
            "repository_identity": "sha256:repository",
            "producer_implementation_identity": "sha256:observer",
            "evaluator_implementation_identity": "sha256:evaluator",
            "warmups": 2,
            "samples": 9,
            "shard_count": 1,
            "shard_index": 0,
            "cases": [
                {
                    "id": "stable",
                    "median_ns": x,
                    "semantic_fingerprint": "sha256:s",
                    "semantic_stable": True,
                },
                {
                    "id": "noisy",
                    "median_ns": y,
                    "semantic_fingerprint": "sha256:n",
                    "semantic_stable": True,
                },
            ],
        }

    result = compare_profiles(
        baseline=doc(100, 100),
        candidate=doc(88, 100),
        repeat=doc(100, 60),
        minimum_gain_pct=3.0,
    )
    rows = {row["id"]: row for row in assert_records(result["cases"])}
    assert result["noise_floor_percent"] == 40.0
    assert "diagnostic only" in assert_text(result["noise_floor_authority"])
    assert rows["stable"]["required_gain_pct"] == 3.0
    assert rows["stable"]["decision"] == "WIN"


def test_profile_shards_merge_strict_identity_and_complete() -> None:
    from scripts.repository_evaluation.merge_profiles import merge_profiles

    def shard(index: int, case_id: str) -> dict[str, object]:
        return {
            "schema": "hashmarks.repository-evaluation-profile.v1",
            "suite": "s",
            "cases_sha256": "sha256:c",
            "repository_identity": "sha256:r",
            "producer_implementation_identity": "sha256:p",
            "warmups": 2,
            "samples": 5,
            "shard_count": 2,
            "shard_index": index,
            "cases": [{"id": case_id}],
        }

    merged = merge_profiles([shard(1, "b"), shard(0, "a")])
    assert merged["complete"] is True
    assert [r["id"] for r in merged["cases"]] == ["a", "b"]
    with pytest.raises(ValueError, match="incomplete profile shards"):
        merge_profiles([shard(0, "a")])
    bad = shard(1, "b")
    bad["repository_identity"] = "sha256:other"
    with pytest.raises(ValueError, match="profile identity mismatch"):
        merge_profiles([shard(0, "a"), bad])
    with pytest.raises(ValueError, match="no profiles"):
        merge_profiles([])
    with pytest.raises(ValueError, match="unsupported profile schema"):
        merge_profiles([{**shard(0, "a"), "schema": "unknown"}])
    with pytest.raises(ValueError, match="duplicate profile shard"):
        merge_profiles([shard(0, "a"), shard(0, "b")])
    with pytest.raises(ValueError, match="duplicate profile case"):
        merge_profiles([shard(0, "same"), shard(1, "same")])


def test_profile_measures_nominated_public_operation_without_action_map_proxy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import hashlib
    from collections.abc import Sequence

    from hashmarks.codemap.repository_source import RepositorySource
    from hashmarks.codemap.repository_tasks import RepositoryTasks
    from scripts.repository_evaluation.profile_cases import profile_cases

    repo = tmp_path / "repo"
    _write(repo, "src/live.py", "def active_target():\n    return 1\n")
    cases = tmp_path / "cases.json"
    cases.write_text(
        json.dumps(
            {
                "schema": "hashmarks.repository-evaluation-cases.v1",
                "suite": "public-profile",
                "cases": [
                    {
                        "id": "member",
                        "operation": "source_observation",
                        "inputs": {"paths": ["src/live.py"]},
                    }
                ],
            }
        )
    )
    packets = []
    original = RepositorySource.observe

    def observe(
        source: RepositorySource,
        relpath: str,
        *,
        context_lines: int,
        lines: Sequence[int],
        anchor_context_lines: int,
    ) -> dict[str, object]:
        packet = original(
            source,
            relpath,
            context_lines=context_lines,
            lines=lines,
            anchor_context_lines=anchor_context_lines,
        )
        packets.append(packet)
        return packet

    def disallow_proxy(*_args: object, **_kwargs: object) -> None:
        pytest.fail("public operation profiling must not substitute action-map timing")

    monkeypatch.setattr(RepositorySource, "observe", observe)
    monkeypatch.setattr(RepositoryTasks, "action_map", disallow_proxy)
    result = profile_cases(workspace=repo, cases_path=cases, warmups=1, samples=3)
    assert len(packets) == 4
    row = result["cases"][0]
    assert row["operation"] == "source_observation"
    assert len(row["samples_ns"]) == 3
    assert (
        row["semantic_fingerprint"]
        == "sha256:"
        + hashlib.sha256(
            json.dumps(
                packets[1], sort_keys=True, separators=(",", ":"), ensure_ascii=False
            ).encode()
        ).hexdigest()
    )
    assert result["evaluator_implementation_identity"].startswith("sha256:")


def test_profile_shard_merge_rejects_evaluator_drift() -> None:
    from scripts.repository_evaluation.merge_profiles import merge_profiles

    baseline = {
        "schema": "hashmarks.repository-evaluation-profile.v1",
        "suite": "source-only",
        "shard_count": 2,
        "shard_index": 0,
        "cases": [{"id": "first"}],
        "evaluator_implementation_identity": "sha256:first",
    }
    candidate = {
        **baseline,
        "shard_index": 1,
        "cases": [{"id": "second"}],
        "evaluator_implementation_identity": "sha256:second",
    }
    with pytest.raises(ValueError, match="profile identity mismatch"):
        merge_profiles([baseline, candidate])


def test_paired_profile_interleaves_semantics_and_fails_closed_on_noise(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import scripts.repository_evaluation.profile_cases as profiles

    repo_a = tmp_path / "a"
    repo_b = tmp_path / "b"
    _write(repo_a, "src/live.py", "def active_target():\n    return 1\n")
    _write(repo_b, "src/live.py", "def active_target():\n    return 1\n")
    cases = tmp_path / "cases.json"
    _cases(cases)
    timings = iter([100, 100, 100, 100, 100, 140, 100, 60, 100, 140])
    original = profiles._run_action

    def fake(codemap: CodeMap, case: dict[str, object]) -> tuple[float, str]:
        elapsed, _ = original(codemap, case)
        with contextlib.suppress(StopIteration):
            elapsed = next(timings)
        return elapsed, "sha256:same"

    monkeypatch.setattr(profiles, "_run_action", fake)
    result = profiles.paired_profile_cases(
        workspace_a=repo_a,
        workspace_b=repo_b,
        cases_path=cases,
        protocol=profiles.PairedProfileProtocol(
            warmups=0,
            pairs=5,
            max_control_mad_pct=10.0,
        ),
    )
    row = result["cases"][0]
    assert row["semantic_equal"] is True
    assert row["paired_mad_pct"] > 10.0
    assert row["admitted"] is False
    assert row["admission_reason"] == "UNSTABLE_NOISE"


def test_store_layout_pairs_change_only_qualified_prompts_and_relocated_labels(
    tmp_path: Path,
) -> None:
    from scripts.repository_evaluation.store_ownership import materialize

    materialize(tmp_path)

    def read(version: int, role: str) -> dict:
        path = tmp_path / f"store-ownership-v{version}.{role}.json"
        return json.loads(path.read_text(encoding="utf-8"))

    old = read(1, "cases")
    new = read(2, "cases")
    assert old["suite"] != new["suite"]
    before, after = read(1, "grader"), read(2, "grader")
    assert old["suite"] == before["suite"]
    assert new["suite"] == after["suite"]
    assert (
        before["cases"].keys()
        == after["cases"].keys()
        == {c["id"] for c in new["cases"]}
    )
    assert len(new["cases"]) == 14
    changed = []
    for left, right in zip(old["cases"], new["cases"], strict=True):
        assert "expected_edit_path" not in right
        assert {**left, "task": right["task"]} == right
        key = right["id"]
        previous = before["cases"][key]["expected_edit_path"]
        current = after["cases"][key]["expected_edit_path"]
        assert previous != current
        assert (Path(__file__).resolve().parents[1] / current).is_file()
        assert left["task"].replace(previous, current) == right["task"]
        if left["task"] != right["task"]:
            changed.append(key)
    assert len(changed) == 2
    assert all(key.endswith("-path-qualified") for key in changed)


def test_pinned_owner_case_cannot_grade_a_different_checkout_or_prompt(
    tmp_path: Path,
) -> None:
    from hashmarks.test_shards import repository_content_identity
    from scripts.repository_evaluation.common import canonical_sha256

    repo = tmp_path / "checkout"
    _write(repo, "src/live.py", "def active_target(): return 42\n")
    cases = tmp_path / "cases.json"
    _cases(cases)
    manifest = json.loads(cases.read_text())
    manifest["repository_identity"] = repository_content_identity(repo)
    cases.write_text(json.dumps(manifest))
    grader = _grader()
    grader.update(
        repository_identity=manifest["repository_identity"],
        cases_sha256="sha256:" + canonical_sha256(manifest),
    )
    run = run_cases(
        workspace=repo, cases_path=cases, receipts_dir=tmp_path / "receipts"
    )
    report = grade_run(run=run, grader=grader)
    assert report["complete"]
    manifest["cases"][0]["task"] = "locate another function"
    cases.write_text(json.dumps(manifest))
    altered = run_cases(
        workspace=repo, cases_path=cases, receipts_dir=tmp_path / "changed-prompt"
    )
    with pytest.raises(ValueError, match="cases_sha256"):
        grade_run(run=altered, grader=grader)
    (repo / "src/live.py").rename(repo / "src/moved.py")
    with pytest.raises(ValueError, match="observed repository"):
        run_cases(workspace=repo, cases_path=cases, receipts_dir=tmp_path / "receipts")
    with pytest.raises(ValueError, match="repository_identity"):
        grade_run(
            run=run,
            grader={**grader, "repository_identity": repository_content_identity(repo)},
        )
