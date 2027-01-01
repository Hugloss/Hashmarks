"""Real CLI disclosure reuses canonical member and source-line observations."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from contract_assertions import assert_records

from hashmarks.digest import FILE_DOMAIN, hash_file
from scripts.repository_evaluation.backend_transport import capture_cli


def test_cli_source_lines_follow_current_revision_in_every_format(
    tmp_path: Path,
) -> None:
    root, state = tmp_path / "repo", tmp_path / "state"
    root.mkdir()
    path = root / "service.py"
    case = {
        "operation": "source_observation",
        "inputs": {
            "paths": ["service.py"],
            "result_mode": "member",
            "context_lines": {"lines": [2], "radius": 1},
        },
    }
    identities = []
    for value in (1, 2):
        path.write_text(f"def process():\n    return {value}\n")
        revision = hash_file(path, domain=FILE_DOMAIN).hash
        for capture in capture_cli(root, state, case):
            response = capture["response"]
            packet = response.get("result", response)
            assert packet["member"]["state"] == "known-present"
            assert packet["member"]["member_revision"] == revision
            assert packet["requested_lines"] == [2]
            assert packet["line_coverage"] == "complete"
            assert packet["line_anchors"][0]["line"] == 2
            assert packet["line_anchors"][0]["member_revision"] == revision
            identities.append(packet["observation_identity"])
    assert len(set(identities[:4])) == len(set(identities[4:])) == 1
    assert identities[0] != identities[4]


def test_invalid_source_line_fails_before_creating_index_state(tmp_path: Path) -> None:
    root, state = tmp_path / "repo", tmp_path / "state"
    root.mkdir()
    (root / "service.py").write_text("def process():\n    return 1\n")
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "hashmarks.cli",
            "--workspace",
            str(root),
            "--state-dir",
            str(state),
            "source-observation",
            "service.py",
            "--line",
            "0",
        ],
        env={**os.environ, "HASHMARKS_NO_UPDATE_CHECK": "1"},
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode != 0
    assert "positive integers" in result.stderr
    assert not state.exists()


def _run_source_cli(
    root: Path, state: Path, arguments: list[str]
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            sys.executable,
            "-m",
            "hashmarks.cli",
            "--workspace",
            str(root),
            "--state-dir",
            str(state),
            "source-observation",
            *arguments,
        ],
        env={**os.environ, "HASHMARKS_NO_UPDATE_CHECK": "1"},
        capture_output=True,
        text=True,
        check=False,
    )


def test_cli_literal_modes_match_canonical_mcp_surface(tmp_path: Path) -> None:
    import json

    from hashmarks.mcp_surface import HashmarksMcpSurface

    root, state = tmp_path / "repo", tmp_path / "state"
    root.mkdir()
    (root / "a.py").write_text("def alpha():\n    return 'needle'\n")
    (root / "b.py").write_text("def beta():\n    return 'needle'\n")
    (root / ".env").write_text("needle=hidden\n")
    surface = HashmarksMcpSurface(str(root), state_dir=str(state))
    try:
        cases = [
            (["a.py"], "member", ["def alpha("]),
            (["b.py", "a.py"], "scope", ["needle"]),
            (["b.py", "a.py", ".env"], "literals", ["def alpha(", "def beta("]),
        ]
        for paths, mode, literals in cases:
            args = [
                *paths,
                "--result-mode",
                mode,
                "--limit",
                "2",
                "--context-lines",
                "1",
            ]
            for literal in literals:
                args.extend(["--literal", literal])
            cli = _run_source_cli(root, state, args)
            assert cli.returncode == 0, cli.stderr
            assert len(cli.stdout.splitlines()) == 1
            expected = surface.source_observation(
                paths,
                result_mode=mode,
                literal=literals[0] if mode != "literals" else None,
                literals=literals if mode == "literals" else None,
                limit=2,
                context_lines=1,
            )
            assert json.loads(cli.stdout) == expected
            assert len(assert_records(expected["occurrences"])) == (
                1 if mode == "member" else 2
            )
            presented = _run_source_cli(
                root, state, [*args, "--presentation", "compact"]
            )
            assert presented.returncode == 0, presented.stderr
            assert json.loads(presented.stdout)["result"] == expected
            assert "needle=hidden" not in presented.stdout
    finally:
        surface.close()


def test_cli_literal_selectors_fail_before_repository_state(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    root.mkdir()
    (root / "a.py").write_text("needle = 1\n")
    invalid = [
        ["a.py", "b.py"],
        ["a.py", "--result-mode", "scope"],
        ["", "--result-mode", "scope", "--literal", "x"],
        [".", "--result-mode", "scope", "--literal", "x"],
        ["../outside.py", "--result-mode", "literals", "--literal", "x"],
        ["a.py", "--result-mode", "literals"],
        ["a.py", "--result-mode", "literals", "--literal", "x", "--literal", "x"],
        ["a.py", "--literal", "x", "--literal", "y"],
        ["a.py", "--literal", "ab\ncd"],
        ["a.py", "--literal", ""],
        ["a.py", "--context-lines", "1"],
        ["a.py", "--literal", "x", "--line", "1"],
        ["a.py", "--literal", "x", "--limit", "51"],
        ["a.py", "--result-mode", "scope", "--literal", "x", "--max-bytes", "2"],
        ["a.py", "--result-mode", "scope", "--literal", "x", "--start-byte", "0"],
        ["a.py", "--result-mode", "bindings", "--literal", "x"],
        [*["a.py"] * 33, "--result-mode", "scope", "--literal", "x"],
    ]
    for index, args in enumerate(invalid):
        state = tmp_path / f"state-{index}"
        result = _run_source_cli(root, state, args)
        assert result.returncode != 0, args
        assert not state.exists(), args


def test_cli_literal_path_balance_is_opt_in_and_count_preserving(
    tmp_path: Path,
) -> None:
    import json

    from hashmarks.mcp_surface import HashmarksMcpSurface

    root, state = tmp_path / "repo", tmp_path / "state"
    root.mkdir()
    (root / "a.py").write_text("needle = 1\nneedle = 2\n")
    (root / "b.py").write_text("needle = 3\n")
    args = [
        "a.py",
        "b.py",
        "--result-mode",
        "literals",
        "--literal",
        "needle",
        "--limit",
        "2",
    ]
    baseline = _run_source_cli(root, state, args)
    balanced = _run_source_cli(root, state, [*args, "--balance-paths"])
    assert baseline.returncode == balanced.returncode == 0
    before, after = json.loads(baseline.stdout), json.loads(balanced.stdout)
    assert [row["path"] for row in before["occurrences"]] == ["a.py", "a.py"]
    assert [row["path"] for row in after["occurrences"]] == ["a.py", "b.py"]
    for field in (
        "exact_match_count",
        "observed_source_bytes",
        "source_coverage",
        "negative_evidence",
    ):
        assert before[field] == after[field]
    assert after["exact_match_count"] == 3
    assert after["selection_order"] == "round-robin-by-path-and-literal"
    assert after["truncation"] == "truncated"
    surface = HashmarksMcpSurface(str(root), state_dir=str(state))
    try:
        assert after == surface.source_observation(
            ["b.py", "a.py"],
            result_mode="literals",
            literals=["needle"],
            limit=2,
            balance_paths=True,
        )
        assert before == surface.source_observation(
            ["b.py", "a.py"], result_mode="literals", literals=["needle"], limit=2
        )
    finally:
        surface.close()
    invalid = _run_source_cli(
        root, tmp_path / "invalid", ["a.py", "--literal", "needle", "--balance-paths"]
    )
    assert invalid.returncode != 0
    assert not (tmp_path / "invalid").exists()
