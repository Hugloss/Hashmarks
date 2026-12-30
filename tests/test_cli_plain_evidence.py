"""Direct CLI display never substitutes for the portable native comparison packet."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import pytest

from hashmarks.cli import main

if TYPE_CHECKING:
    from pathlib import Path


@pytest.mark.parametrize("ambiguous", [False, True])
def test_plain_reuses_exact_native_text_and_identity(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], ambiguous: bool
) -> None:
    (tmp_path / "prices.py").write_text("def total(amount): return amount + 1\n")
    if ambiguous:
        (tmp_path / "alternate.py").write_text("def total(amount): return amount + 2\n")
    args = ["--workspace", str(tmp_path), "task-evidence", "Inspect total behavior"]
    assert main([*args, "--result-mode", "initial", "--presentation", "text"]) == 0
    wrapped = json.loads(capsys.readouterr().out)
    projection = wrapped["presentation"]
    assert main([*args, "--plain"]) == 0
    plain = capsys.readouterr().out
    assert plain.startswith(projection["text"] + "\n")
    assert (
        f"initial evidence identity: {wrapped['result']['evidence_packet_identity']}"
        in plain
    )
    assert (
        f"source evidence identity: {wrapped['result']['source_evidence_identity']}"
        in plain
    )
    assert "Coverage: projection-only" in plain and "Navigation only" in plain
    assert "omissions do not establish absence" in plain
    assert "Ambiguity: True" in plain if ambiguous else "Ambiguity: False" in plain
    assert main([*args, "--plain", "--result-mode", "initial"]) == 0
    assert capsys.readouterr().out == plain
    assert main([*args, "--result-mode", "initial", "--presentation", "text"]) == 0
    assert json.loads(capsys.readouterr().out) == wrapped


@pytest.mark.parametrize(
    "flags",
    [
        ["--plain", "--presentation", "text"],
        ["--plain", "--presentation", "none"],
        ["--plain", "--presentation", "compact"],
        ["--plain", "--presentation", "structured"],
        ["--presentation", "text", "--plain"],
        ["--presentation", "none", "--plain"],
        ["--presentation", "compact", "--plain"],
        ["--presentation", "structured", "--plain"],
        ["--plain", "--result-mode", "default"],
        ["--result-mode", "default", "--plain"],
    ],
)
def test_plain_conflicts_fail_before_observation(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], flags: list[str]
) -> None:
    state = tmp_path / "state"
    with pytest.raises(SystemExit) as failure:
        main(
            [
                "--workspace",
                str(tmp_path),
                "--state-dir",
                str(state),
                "task-evidence",
                "Inspect total",
                *flags,
            ]
        )
    output = capsys.readouterr()
    assert not output.out and "plain" in (output.err or str(failure.value.code))
    assert not state.exists()


def test_plain_cannot_replace_saved_full_packet(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = tmp_path / "repo"
    root.mkdir()
    member = root / "prices.py"
    member.write_text("def total(amount): return amount + 1\n")
    args = ["--workspace", str(root)]
    task = "change total in prices.py"
    assert main([*args, "task-evidence", task, "--plain"]) == 0
    plain = capsys.readouterr().out
    assert main([*args, "task-evidence", task]) == 0
    full = capsys.readouterr().out
    assert (
        main(
            [
                *args,
                "task-evidence",
                task,
                "--result-mode",
                "default",
                "--presentation",
                "none",
            ]
        )
        == 0
    )
    assert capsys.readouterr().out == full
    saved = tmp_path / "prior.json"
    member.write_text("def total(amount): return amount + 2\n")
    change = [
        *args,
        "post-change",
        task,
        "--changed",
        "prices.py",
        "--previous-evidence",
        str(saved),
    ]
    saved.write_text(plain)
    with pytest.raises(SystemExit):
        main(change)
    assert not capsys.readouterr().out
    saved.write_text(full)
    assert main(change) == 0
    assert json.loads(capsys.readouterr().out)["change"] == "changed"
