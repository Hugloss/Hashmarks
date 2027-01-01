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
    assert json.loads(capsys.readouterr().out) == json.loads(packet)
    saved = tmp_path / "previous.json"
    assert main([*args, "task-evidence", task, "--result-mode", "initial"]) == 0
    brief = capsys.readouterr().out
    assert (
        main(
            [
                *args,
                "task-evidence",
                task,
                "--result-mode",
                "initial",
                "--presentation",
                "text",
            ]
        )
        == 0
    )
    readable = capsys.readouterr().out
    presented = json.loads(readable)
    assert presented["result"] == json.loads(brief)
    assert "prices.py" in presented["presentation"]["text"]
    initial = decode_initial_packet(presented["result"])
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
    # Neither encoded initial evidence nor its readable wrapper is portable.
    # Reject both before publication, then the original v5 must still work.
    for invalid in (brief, readable):
        saved.write_text(invalid)
        with pytest.raises(SystemExit):
            main(change)
        assert not capsys.readouterr().out
    saved.write_text(packet)
    assert main(change) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["change"] == "changed"
    assert result["path_changes"][0]["state"] == "changed"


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
    readable = observe(
        "task-evidence",
        "where is order total calculated?",
        "--result-mode",
        "initial",
        "--presentation",
        "text",
        "--limit",
        "8",
        "--per-role",
        "3",
        "--budget",
        "1200",
    )
    assert "prices.py" in readable["presentation"]["text"]
    initial = decode_initial_packet(readable["result"])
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
    with pytest.raises(SystemExit) as help_exit:
        main(["structural-locality", "--help"])
    assert help_exit.value.code == 0
    examples = [
        line.split()[1:]
        for line in capsys.readouterr().out.splitlines()
        if line.startswith("  hashmarks structural-locality ")
    ]
    preview, expanded = (observe(*args) for args in examples)
    assert preview["exact_callers"]["shown"] == expanded["nodes"][0]["exact_callers"]
    assert preview["exact_callers"]["shown"][0]["path"] == "checkout.py"
    assert expanded["bounds"]["max_depth"] == 0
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


@pytest.mark.host_console_script
@pytest.mark.parametrize(
    ("verb", "query", "commands"),
    [
        ("search", "total", ("hashmarks find", "hashmarks grep")),
        (
            "query",
            "where is order total calculated?",
            ("hashmarks task-evidence", "--result-mode initial", "--presentation text"),
        ),
        ("read", "prices.py::total", ("hashmarks source", "hashmarks outline")),
    ],
)
def test_unknown_agent_verb_fails_with_actionable_command(
    tmp_path: Path,
    verb: str,
    query: str,
    commands: tuple[str, ...],
) -> None:
    import os
    import subprocess
    import sys

    executable = Path(sys.executable).with_name(
        "hashmarks.exe" if os.name == "nt" else "hashmarks"
    )
    state = tmp_path / "state"
    result = subprocess.run(
        [
            str(executable),
            "--workspace",
            str(tmp_path),
            "--state-dir",
            str(state),
            verb,
            query,
        ],
        env={**os.environ, "HASHMARKS_NO_UPDATE_CHECK": "1"},
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 2 and result.stdout == ""
    assert verb in result.stderr
    for command in commands:
        assert command in result.stderr
    assert not state.exists()


@pytest.mark.parametrize(
    "args",
    [
        ["frobnicate"],
        ["task-evidence", "where is total calculated?", "--result-mode", "search"],
        ["find", "total", "--limit", "query"],
        ["map", "read"],
    ],
)
def test_other_invalid_arguments_do_not_receive_top_level_verb_hint(
    tmp_path: Path,
    args: list[str],
    capsys: pytest.CaptureFixture[str],
) -> None:
    state = tmp_path / "state"
    with pytest.raises(SystemExit) as failure:
        main(["--workspace", str(tmp_path), "--state-dir", str(state), *args])
    captured = capsys.readouterr()
    assert failure.value.code == 2 and not captured.out
    assert "Try hashmarks" not in captured.err
    assert not state.exists()


def test_root_quick_start_uses_native_commands_without_indexing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = tmp_path / "repo"
    root.mkdir()
    (root / "prices.py").write_text("def total(amount): return amount + 1\n")
    args = ["--workspace", str(root)]
    with pytest.raises(SystemExit) as exc:
        main([*args, "--help"])
    assert exc.value.code == 0
    text = capsys.readouterr().out
    assert "Coding quick-start" in text
    assert "hashmarks find SYMBOL --limit 4" in text
    assert (
        "hashmarks structural-locality PATH::SYMBOL --result-mode member-brief" in text
    )
    assert "hashmarks task-evidence 'QUESTION' --brief" in text
    assert "hashmarks tests PATH --limit 8" in text
    assert "Known file: read it directly" in text
    assert "not runtime proof or test sufficiency" in text
    assert not (root / ".hashmarks").exists()
    with pytest.raises(SystemExit) as sub:
        main(["tests", "--help"])
    assert sub.value.code == 0
    subtext = capsys.readouterr().out
    assert subtext.startswith("usage: hashmarks tests ")
    assert "COMMAND [args] tests" not in subtext
    assert main([*args, "find", "total", "--limit", "4"]) == 0
    capsys.readouterr()
    assert (
        main(
            [
                *args,
                "structural-locality",
                "prices.py::total",
                "--result-mode",
                "member-brief",
            ]
        )
        == 0
    )
    assert json.loads(capsys.readouterr().out)["target"] == "prices.py::total"
    assert main([*args, "tests", "prices.py", "--limit", "8"]) == 0
    capsys.readouterr()
    assert main([*args, "task-evidence", "change total in prices.py", "--brief"]) == 0
    assert json.loads(capsys.readouterr().out)["portable_baseline"] is False
