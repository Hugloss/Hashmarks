"""Use the documented command lines on a real, editable checkout."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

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


def test_public_quick_start_observes_callers_and_cycle_edges(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A bounded public witness exercises the guide without assuming an edit plan."""
    files = {
        "prices.py": 'def total(amount):\n    """Calculate an order total."""\n    return amount + 1\n',
        "checkout.py": "from prices import total\n\ndef checkout(amount):\n    return total(amount)\n",
        "cycle_left.py": "import cycle_right\n",
        "cycle_right.py": "import cycle_left\n",
    }
    for name, content in files.items():
        (tmp_path / name).write_text(content)

    def observe(*command: str) -> dict[str, Any]:
        assert main(["--workspace", str(tmp_path), *command]) == 0
        return json.loads(capsys.readouterr().out)

    assert observe("find", "total")["results"][0]["path"] == "prices.py"
    initial = decode_initial_packet(
        observe(
            "task-evidence",
            "where is order total calculated?",
            "--result-mode",
            "initial",
            "--limit",
            "8",
            "--per-role",
            "3",
            "--budget",
            "1200",
        )
    )
    owner = initial["ownership"]
    assert (owner["owner"] or owner["candidate"])["path"] == "prices.py"
    assert owner["source_budget"]["requested_tokens"] == 1200
    locality = observe(
        "structural-locality",
        "prices.py::total",
        "--max-depth",
        "1",
        "--call-limit",
        "16",
        "--ref-limit",
        "32",
    )
    assert locality["target"] == "prices.py::total"
    assert locality["bounds"]["max_depth"] == 1
    assert locality["bounds"]["call_limit_per_symbol"] == 16
    assert locality["bounds"]["ref_limit_per_symbol"] == 32
    assert locality["nodes"][0]["exact_callers"][0]["path"] == "checkout.py"
    assert locality["claims"]["refactor_recommendation"] is False
    assert observe("deps", "checkout.py")["edges"][0]["resolved_paths"] == ["prices.py"]
    assert observe("deps", "prices.py")["edges"] == []
    assert observe("deps", "cycle_left.py")["edges"][0]["resolved_paths"] == [
        "cycle_right.py"
    ]
    assert observe("deps", "cycle_right.py")["edges"][0]["resolved_paths"] == [
        "cycle_left.py"
    ]
    impact = observe(
        "change-impact",
        "change total in prices.py",
        "--changed",
        "prices.py",
        "--max-depth",
        "2",
    )
    assert impact["changed"][0]["path"] == "prices.py"
    assert impact["bounds"]["depth"] == 2
