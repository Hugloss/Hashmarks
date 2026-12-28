"""Use the documented command lines on a real, editable checkout."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from hashmarks.cli import main
from hashmarks.codemap.task_evidence_initial import decode_initial_packet


def test_cli_saved_packet_workflow(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = tmp_path / "checkout"
    root.mkdir()
    owner = root / "prices.py"
    owner.write_text("def total(amount): return amount + 1\n")
    task = "change total in prices.py"
    args = ["--workspace", str(root)]
    assert main([*args, "task-evidence", task]) == 0
    packet = capsys.readouterr().out
    saved = tmp_path / "previous.json"
    saved.write_text(packet)
    assert main([*args, "task-evidence", task, "--result-mode", "initial"]) == 0
    brief = capsys.readouterr().out
    initial = decode_initial_packet(json.loads(brief))
    assert (
        initial["source_evidence_identity"]
        == json.loads(packet)["evidence_packet_identity"]
    )
    assert initial["ownership"]["owner"]["path"] == "prices.py"
    owner.write_text("def total(amount): return amount + 2\n")
    change = [
        *args,
        "post-change",
        task,
        "--changed",
        "prices.py",
        "--previous-evidence",
        str(saved),
    ]
    assert main(change) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["change"] == "changed"
    assert result["path_changes"][0]["state"] == "changed"
    saved.write_text(brief)
    with pytest.raises(SystemExit):
        main(change)
    assert not capsys.readouterr().out
