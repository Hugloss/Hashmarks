"""A reused test node and plan can still have different reference evidence."""

import json
from pathlib import Path

import pytest
from contract_assertions import assert_object, assert_present

from hashmarks import CodeMap
from hashmarks.codemap.task_evidence_contract import (
    read_post_change_delta,
    read_task_evidence,
)
from hashmarks.evidence_inspection import post_change_view

_TASK = "Inspect normalize_value behavior and its tests"
_TEST = "tests/test_owner.py"
_API = "src/api.py"
_HELPERS = (
    "from src.owner import normalize_value\n"
    "def bridge(text): return normalize_value(text)\n"
    "def route(text): return normalize_value(text)\n"
)


def _fixture(root: Path, target: str) -> None:
    (root / "src").mkdir()
    (root / "tests").mkdir()
    (root / "src/owner.py").write_text(
        "def normalize_value(text): return text.strip()\n"
        "def trim(text): return text.strip()\n"
    )
    (root / _API).write_text(_HELPERS)
    (root / "src/proxy.py").write_text(_HELPERS)
    _write_test(root, target)


def _write_test(root: Path, target: str) -> None:
    (root / _TEST).write_text(
        f"from src.{target} as call\n\n"
        'def test_normalize_value(): assert call(" a ") == "a"\n'
    )


@pytest.mark.parametrize(
    ("task", "original", "replacement", "key", "expected"),
    [
        (
            _TASK,
            "api import bridge",
            "proxy import bridge",
            "indirect_via_paths",
            (_API, "src/proxy.py"),
        ),
        (
            _TASK,
            "api import bridge",
            "api import route",
            "indirect_reference_symbols",
            ("bridge", "route"),
        ),
        (
            "Inspect src/owner.py.",
            "owner import normalize_value",
            "owner import trim",
            "reference_symbols",
            ("normalize_value", "trim"),
        ),
    ],
    ids=["indirect-path", "indirect-symbol", "direct-symbol"],
)
def test_alias_change_replaces_the_observed_references_under_the_same_test(
    tmp_path: Path,
    task: str,
    original: str,
    replacement: str,
    key: str,
    expected: tuple[str, str],
) -> None:
    _fixture(tmp_path, original)
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        previous = cm.tasks.evidence(task)
        _write_test(tmp_path, replacement)
        delta, current = cm.changes.task_delta_observation(
            task, [_TEST], previous_evidence=previous
        )
        fresh = cm.tasks.evidence(task)
    old = assert_present(previous["verification"]["relevance"]["selected"])
    new = assert_present(current["verification"]["relevance"]["selected"])
    assert old.get(key) == [expected[0]]
    assert new.get(key) == [expected[1]]
    assert new == fresh["verification"]["relevance"]["selected"]
    for field in (
        "path",
        "test_symbol",
        "reference_strength",
        "direct_reference",
        "indirect_reference",
    ):
        assert old.get(field) == new.get(field)
    assert "verification-qualification" in delta["invalidated"]
    assert {"verification-surface", "verification-plan"}.issubset(delta["reused"])
    assert delta.get("replacement") == {"verification": current["verification"]}
    assert read_post_change_delta(json.loads(json.dumps(delta))) == delta
    view = assert_object(post_change_view(delta)["replacement"])
    relevance = assert_object(assert_object(view["verification"])["relevance"])
    assert assert_object(relevance["selected"])[key] == {
        "shown": [expected[1]],
        "omitted": 0,
    }


def test_reference_change_after_the_display_cap_still_invalidates(
    tmp_path: Path,
) -> None:
    (tmp_path / "tests").mkdir()
    (tmp_path / "owner.py").write_text(
        "".join(
            f"def {name}(): return 1\n"
            for name in ("first", "second", "third", "xray", "yellow")
        )
    )
    test = tmp_path / _TEST
    test.write_text(
        "from owner import first, second, third, xray\n"
        "def test_owner(): return first() + second() + third() + xray()\n"
    )
    task = "Inspect owner.py."
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        previous = cm.tasks.evidence(task)
        test.write_text(test.read_text().replace("xray", "yellow"))
        delta = cm.changes.task_delta(task, [_TEST], previous_evidence=previous)
    assert "verification-qualification" in delta["invalidated"]
    replacement = assert_present(
        assert_present(delta.get("replacement")).get("verification")
    )
    selected = assert_present(replacement["relevance"]["selected"])
    assert selected.get("reference_symbols") == ["first", "second", "third", "yellow"]
    view = assert_object(post_change_view(delta)["replacement"])
    relevance = assert_object(assert_object(view["verification"])["relevance"])
    assert assert_object(relevance["selected"])["reference_symbols"] == {
        "shown": ["first", "second", "third"],
        "omitted": 1,
    }


def test_same_reference_does_not_repeat_a_test_when_local_spelling_changes(
    tmp_path: Path,
) -> None:
    _fixture(tmp_path, "api import bridge")
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        previous = cm.tasks.evidence(_TASK)
        test = tmp_path / _TEST
        test.write_text(test.read_text().replace("call", "invoke"))
        (tmp_path / _API).write_text(
            _HELPERS.replace(
                "return normalize_value(text)", "return normalize_value(text).strip()"
            )
        )
        delta = cm.changes.task_delta(_TASK, [_TEST, _API], previous_evidence=previous)
    assert "verification-qualification" not in delta["invalidated"]
    assert "replacement" not in delta


def test_verification_reference_paths_require_strings_at_the_json_boundary(
    tmp_path: Path,
) -> None:
    _fixture(tmp_path, "api import bridge")
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        packet = json.loads(json.dumps(cm.tasks.evidence(_TASK)))
    selected = packet["verification"]["relevance"]["selected"]
    assert selected.pop("indirect_via_paths") == [_API]
    assert read_task_evidence(packet) == packet
    selected["indirect_via_paths"] = [True]
    with pytest.raises(RuntimeError, match="indirect_via_paths"):
        read_task_evidence(packet)
