"""Regression controls for the observer fixtures, without an agent or scorer."""

from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path

import pytest

from hashmarks.test_shards import repository_content_identity
from scripts.repository_evaluation import paired_study as study


def _digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def test_single_question_can_be_delivered_without_loading_any_answers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name in ("cases.json", "lock.json"):
        (tmp_path / name).write_bytes((study.ROOT / name).read_bytes())
    monkeypatch.setattr(study, "ROOT", tmp_path)
    rows = json.loads((tmp_path / "cases.json").read_bytes())
    questions = [study.worker_prompt(row["id"]) for row in rows]
    assert len(set(questions)) == len(rows)
    assert all(questions.count(row["prompt"]) == 1 for row in rows)
    # A worker cannot ask for another file by passing a path as the ID.
    with pytest.raises(ValueError, match="unknown public case"):
        study.worker_prompt("../oracles.json")
    rows[0]["prompt"] += " Extra coaching"
    (tmp_path / "cases.json").write_text(json.dumps(rows))
    with pytest.raises(ValueError, match="changed"):
        study.worker_prompt(rows[0]["id"])
    lock = json.loads((tmp_path / "lock.json").read_bytes())
    lock["files"]["cases.json"] = _digest((tmp_path / "cases.json").read_bytes())
    (tmp_path / "lock.json").write_text(json.dumps(lock))
    with pytest.raises(ValueError, match="v3 study lock changed"):
        study.worker_prompt(rows[0]["id"])


def test_same_size_edit_rejects_wrong_revision_and_wrong_replacement() -> None:
    before = b"def wait(): return 5\n"
    after = b"def wait(): return 8\n"
    edit = {
        "old": "5",
        "new": "8",
        "before_sha256": _digest(before),
        "after_sha256": _digest(after),
    }
    assert study.edited_bytes(before, edit) == after
    with pytest.raises(ValueError, match="baseline"):
        study.edited_bytes(b"def poll(): return 5\n", edit)
    with pytest.raises(ValueError, match="result"):
        study.edited_bytes(before, {**edit, "new": "9"})


@pytest.mark.host_git
def test_corpus_rejects_hidden_answer_files_and_same_length_source_drift(
    tmp_path: Path,
) -> None:
    def git(*args: str) -> str:
        return subprocess.check_output(
            ["git", "-C", str(tmp_path), *args], text=True
        ).strip()

    git("init", "-q")
    guide = tmp_path / "AGENTS.md"
    guide.write_text("Read the scoped source.")
    member = tmp_path / "owner.py"
    member.write_text("def price(): return 1\n")
    (tmp_path / ".gitignore").write_text("truth.json\n")
    git("add", ".")
    git(
        "-c",
        "user.name=Test",
        "-c",
        "user.email=test@example.invalid",
        "commit",
        "-qm",
        "fixture",
    )
    pin = {
        "commit": git("rev-parse", "HEAD"),
        "tree": git("rev-parse", "HEAD^{tree}"),
        "instructions_sha256": _digest(guide.read_bytes()),
        "content_identity": repository_content_identity(tmp_path),
    }
    study._verify_source(tmp_path, pin)
    leak = tmp_path / "truth.json"
    leak.write_text('{"answer":"price"}')
    with pytest.raises(ValueError, match="extra inputs"):
        study._verify_source(tmp_path, pin)
    leak.unlink()
    git("update-index", "--assume-unchanged", "owner.py")
    member.write_text("def price(): return 2\n")
    assert not git("status", "--porcelain")
    with pytest.raises(ValueError, match="bytes changed"):
        study._verify_source(tmp_path, pin)
