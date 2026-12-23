"""Qualified absence: present, absent, and unqualified-by-parse-failure."""

from __future__ import annotations

from pathlib import Path

import pytest
from test_structural_locality import _codemap, _write


def test_absence_qualified_when_scope_fully_parsed(tmp_path: Path) -> None:
    _write(
        tmp_path, "src/ok.py", "import os\n\ndef target():\n    return os.getcwd()\n"
    )
    with _codemap(tmp_path) as cm:
        missing = cm.structure.absence("src", kind="definition", value="ghost")
        imported = cm.structure.absence("src", kind="import", value="os")
        present = cm.structure.absence("src", kind="definition", value="target")
    assert missing == {
        "kind": "definition",
        "value": "ghost",
        "prefix": "src",
        "present": False,
        "count": 0,
        "qualified": True,
        "negative_evidence_admissible": True,
    }
    assert imported["present"] is True and imported["count"] == 1
    assert present["present"] is True and present["count"] == 1


def test_parse_failure_unqualifies_absence(tmp_path: Path) -> None:
    _write(tmp_path, "src/ok.py", "def target():\n    return 1\n")
    _write(tmp_path, "src/broken.py", "def broken(\n")
    with _codemap(tmp_path) as cm:
        result = cm.structure.absence("src", kind="definition", value="ghost")
    assert result["present"] is False
    assert result["qualified"] is False
    assert result["negative_evidence_admissible"] is False


def test_absence_rejects_unknown_kind(tmp_path: Path) -> None:
    _write(tmp_path, "src/ok.py", "def target():\n    return 1\n")
    with _codemap(tmp_path) as cm, pytest.raises(ValueError, match="kind"):
        cm.structure.absence("src", kind="call", value="target")
