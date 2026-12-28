from __future__ import annotations

import io
import sys

import pytest

from hashmarks.cli import main


def _help(argv: list[str]) -> str:
    stream = io.StringIO()
    previous = sys.stdout
    sys.stdout = stream
    try:
        with pytest.raises(SystemExit) as excinfo:
            main(argv)
        assert excinfo.value.code == 0
    finally:
        sys.stdout = previous
    return stream.getvalue()


def test_task_evidence_help_explains_result_modes_and_limits() -> None:
    text = _help(["task-evidence", "--help"])
    assert "initial" in text and "post-change" in text
    assert "estimated tokens" in text
    assert "maximum candidate rows" in text
    assert "hashmarks task-evidence" in text


def test_post_change_help_requires_default_packet() -> None:
    text = _help(["post-change", "--help"])
    assert "full default-mode packet" in text


def test_structural_locality_help_has_caller_example() -> None:
    text = _help(["structural-locality", "--help"])
    assert "git_overlay_paths" in text
    assert "relationships" in text


def test_find_help_has_example() -> None:
    assert "hashmarks find git_base_identity" in _help(["find", "--help"])


def test_presentation_help_is_shared() -> None:
    for command in ("task-evidence", "change-impact", "structural-locality"):
        assert "readability only" in _help([command, "--help"])
