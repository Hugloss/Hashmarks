"""One native CLI observation can supply readable facts and portable full evidence."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING
from unittest.mock import patch

import pytest

from hashmarks.cli import main
from hashmarks.codemap.task_evidence_contract import read_task_evidence
from hashmarks.evidence_inspection import task_brief_projection
from hashmarks.repository_cli_output import CLI_TASK_BRIEF_SCHEMA

if TYPE_CHECKING:
    from pathlib import Path


def _fixture(root: Path) -> Path:
    (root / "src").mkdir(parents=True)
    (root / "tests").mkdir()
    member = root / "src/feature.py"
    member.write_text("def normalize_value(value):\n    return value.strip()\n")
    (root / "tests/test_feature.py").write_text(
        "from src.feature import normalize_value\n"
        "def test_normalize_value():\n    assert normalize_value(' a ') == 'a'\n"
    )
    (root / "tests/test_other.py").write_text(
        "from src.feature import normalize_value as clean\n"
        "def test_alias():\n    assert clean(' b ') == 'b'\n"
    )
    return member


def test_brief_exports_exact_full_packet_from_one_observation(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    from hashmarks.codemap.repository_tasks import RepositoryTasks

    root = tmp_path / "repo"
    member = _fixture(root)
    task = "Inspect src/feature.py::normalize_value"
    args = ["--workspace", str(root), "--state-dir", str(tmp_path / "state")]
    saved = tmp_path / "prior.json"
    original = RepositoryTasks.evidence
    with patch.object(
        RepositoryTasks, "evidence", autospec=True, side_effect=original
    ) as observe:
        assert (
            main([*args, "task-evidence", task, "--brief", "--save-full", str(saved)])
            == 0
        )
        assert observe.call_count == 1
    brief = json.loads(capsys.readouterr().out)
    native = read_task_evidence(json.loads(saved.read_text()))
    assert brief["schema"] == CLI_TASK_BRIEF_SCHEMA
    assert brief["portable_baseline"] is False and brief["full_v5_saved"] is True
    assert brief["source_evidence_identity"] == native["evidence_packet_identity"]
    assert {
        key: brief[key] for key in ("view", "details", "source_schema")
    } == task_brief_projection(native)
    assert (
        brief["details"]["source_observation"]["source_evidence"]
        == native["ownership"]["source_evidence"]
    )

    # The explicitly exported native packet, not the brief itself, is accepted
    # after a genuine edit; no second baseline acquisition was needed.
    member.write_text("def normalize_value(value):\n    return value.strip().lower()\n")
    assert (
        main(
            [
                *args,
                "post-change",
                task,
                "--changed",
                "src/feature.py",
                "--previous-evidence",
                str(saved),
            ]
        )
        == 0
    )
    assert json.loads(capsys.readouterr().out)["change"] == "changed"


@pytest.mark.parametrize(
    "flags",
    [
        ["--brief", "--plain"],
        ["--brief", "--presentation", "none"],
        ["--brief", "--presentation", "text"],
        ["--presentation", "compact", "--brief"],
        ["--brief", "--result-mode", "default"],
        ["--result-mode", "default", "--brief"],
        ["--save-full", "unused.json"],
        ["--brief", "--save-full", "missing/unused.json"],
    ],
)
def test_brief_incompatible_flags_fail_before_repository_observation(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], flags: list[str]
) -> None:
    state = tmp_path / "state"
    with pytest.raises(SystemExit):
        main(
            [
                "--workspace",
                str(tmp_path),
                "--state-dir",
                str(state),
                "task-evidence",
                "Inspect normalize_value",
                *flags,
            ]
        )
    assert not state.exists()
    assert not capsys.readouterr().out


def test_brief_refuses_overwrite_and_legacy_full_output_remains_unchanged(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = tmp_path / "repo"
    _fixture(root)
    state = tmp_path / "state"
    args = [
        "--workspace",
        str(root),
        "--state-dir",
        str(state),
        "task-evidence",
        "Inspect normalize_value",
    ]
    saved = tmp_path / "prior.json"
    saved.write_text("caller-owned")
    with pytest.raises(SystemExit):
        main([*args, "--brief", "--save-full", str(saved)])
    assert saved.read_text() == "caller-owned" and not state.exists()
    assert not capsys.readouterr().out
    assert main(args) == 0
    full = json.loads(capsys.readouterr().out)
    assert main([*args, "--brief"]) == 0
    brief = json.loads(capsys.readouterr().out)
    assert brief["full_v5_saved"] is False
    assert brief["source_evidence_identity"] == full["evidence_packet_identity"]
    assert main([*args, "--brief", "--result-mode", "initial"]) == 0
    assert json.loads(capsys.readouterr().out) == brief
    assert main(args) == 0
    assert json.loads(capsys.readouterr().out) == full
