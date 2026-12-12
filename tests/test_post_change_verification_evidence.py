"""Reusing a verifier locator cannot preserve stale plan or relevance claims."""

import json
from pathlib import Path

import pytest
from contract_assertions import is_available_plan

from hashmarks import CodeMap
from hashmarks.codemap.task_evidence_contract import read_post_change_delta

_TASK = "Inspect normalize_value behavior and its tests"
_TEST = "tests/test_owner.py"
_SOURCE = "src/owner.py"
_CONFIG = "pyproject.toml"
_DECLARATION = '[tool.pytest.ini_options]\ntestpaths=["tests"]\n'
_FUNCTION = "def normalize_value(value): return value.strip()\n"
_DIRECT = (
    "from src.owner import normalize_value\n\n"
    'def test_normalize_value(): assert normalize_value(" a ") == "a"\n'
)


def _fixture(root: Path) -> None:
    (root / "src").mkdir()
    (root / "tests").mkdir()
    (root / _SOURCE).write_text(_FUNCTION)
    (root / _TEST).write_text(_DIRECT)


@pytest.mark.parametrize(
    ("before", "after", "confidence"),
    [
        (None, _DECLARATION, "high"),
        (None, '[tool."pytest".ini_options]\n', "high"),
        (_DECLARATION, None, "medium"),
        (_DECLARATION, "# [tool.pytest.ini_options]\n", "medium"),
        (
            _DECLARATION,
            '[project]\ndescription = "[tool.pytest.ini_options]"\n',
            "medium",
        ),
        (_DECLARATION, "[tool.pytest.ini_options]\naddopts = [broken\n", "medium"),
    ],
    ids=["added", "quoted-key", "removed", "comment", "string-literal", "invalid-toml"],
)
def test_same_argv_cannot_reuse_changed_plan_evidence(
    tmp_path: Path, before: str | None, after: str | None, confidence: str
) -> None:
    _fixture(tmp_path)
    config = tmp_path / _CONFIG
    if before is not None:
        config.write_text(before)
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        previous = cm.tasks.evidence(_TASK)
        if after is None:
            config.unlink()
        else:
            config.write_text(after)
        delta = cm.changes.task_delta(_TASK, [_CONFIG], previous_evidence=previous)
        current = cm.tasks.evidence(_TASK)
    old = previous["verification"]["plan"]
    new = current["verification"]["plan"]
    assert is_available_plan(old)
    assert is_available_plan(new)
    assert old["argv"] == new["argv"]
    assert new["confidence"] == confidence != old["confidence"]
    assert new["evidence"] != old["evidence"]
    assert "verification-surface" in delta["reused"]
    assert "verification-plan" in delta["invalidated"]
    assert "verification-plan" not in delta["reused"]
    assert "replacement" in delta
    assert delta["replacement"].get("verification") == current["verification"]
    # Invalid syntax can independently withdraw import-based ownership proof.
    if "owner" not in delta["invalidated"]:
        assert "ownership" not in delta["replacement"]
    assert read_post_change_delta(json.loads(json.dumps(delta))) == delta


@pytest.mark.parametrize(
    ("path", "new", "field", "expected"),
    [
        (
            "tests/test_z.py",
            _DIRECT.replace("test_normalize_value", "test_z"),
            "candidate_count",
            2,
        ),
        (
            "src/other.py",
            "def run(worker): return worker.normalize_value('x')\n",
            "qualified_identity_ambiguous",
            True,
        ),
        (
            _SOURCE,
            _FUNCTION + "".join(f"def z{i}(): pass\n" for i in range(34)),
            "truncation",
            "truncated",
        ),
    ],
    ids=["extra-candidate", "unresolved-reference", "truncated-search"],
)
def test_same_selection_reports_changed_relevance_qualification(
    tmp_path: Path, path: str, new: str, field: str, expected: object
) -> None:
    _fixture(tmp_path)
    task = "Inspect src/owner.py behavior and its tests" if path == _SOURCE else _TASK
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        previous = cm.tasks.evidence(task)
        (tmp_path / path).write_text(new)
        delta = cm.changes.task_delta(task, [path], previous_evidence=previous)
        current = cm.tasks.evidence(task)
    assert previous["verification"]["relevance"].get(field) != expected
    assert current["verification"]["relevance"].get(field) == expected
    assert previous["verification"]["plan"] == current["verification"]["plan"]
    assert {"verification-surface", "verification-plan"}.issubset(delta["reused"])
    assert "verification-qualification" in delta["invalidated"]
    assert delta.get("replacement") == {"verification": current["verification"]}


def test_same_test_node_losing_direct_reference_replaces_the_claim(
    tmp_path: Path,
) -> None:
    _fixture(tmp_path)
    (tmp_path / "src/bridge.py").write_text(
        "from src.owner import normalize_value\ndef passthrough(value): return normalize_value(value)\n"
    )
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        previous = cm.tasks.evidence(_TASK)
        (tmp_path / _TEST).write_text(
            "from src.bridge import passthrough\n\n"
            'def test_normalize_value(): assert passthrough(" a ") == "a"\n'
        )
        delta = cm.changes.task_delta(_TASK, [_TEST], previous_evidence=previous)
        current = cm.tasks.evidence(_TASK)
    old = previous["verification"]["relevance"]["selected"]
    new = current["verification"]["relevance"]["selected"]
    assert old is not None and new is not None
    assert old.get("direct_reference") is True
    assert new.get("direct_reference") is False
    assert {"verification-surface", "verification-plan"}.issubset(delta["reused"])
    assert "verification-qualification" in delta["invalidated"]
    assert delta.get("replacement") == {"verification": current["verification"]}


def test_same_verification_evidence_avoids_replaying_body_and_config_edits(
    tmp_path: Path,
) -> None:
    _fixture(tmp_path)
    (tmp_path / _CONFIG).write_text(_DECLARATION)
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        previous = cm.tasks.evidence(_TASK)
        (tmp_path / _TEST).write_text(_DIRECT.replace('" a "', '"  a  "'))
        (tmp_path / _CONFIG).write_text(_DECLARATION + 'addopts = "-q"\n')
        delta = cm.changes.task_delta(
            _TASK, [_TEST, _CONFIG], previous_evidence=previous
        )
    assert {"verification-surface", "verification-plan"}.issubset(delta["reused"])
    assert "verification-qualification" not in delta["invalidated"]
    assert "replacement" not in delta
