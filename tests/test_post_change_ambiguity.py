"""A reused provisional locator must not hide a changed set of competitors."""

from pathlib import Path

import pytest
from contract_assertions import assert_object, assert_present

from hashmarks import CodeMap
from hashmarks.evidence_inspection import post_change_view

_TASK = "Inspect normalize_value behavior and its tests"
_SOURCE = "def normalize_value(value): return value.strip()\n"


def _add(root: Path, name: str, *, with_test: bool = True) -> list[str]:
    source = f"src/{name}.py"
    (root / source).write_text(_SOURCE)
    if not with_test:
        return [source]
    test = f"tests/test_{name}.py"
    (root / test).write_text(
        f"from src.{name} import normalize_value\n"
        'def test_normalize_value(): assert normalize_value(" a ") == "a"\n'
    )
    return [source, test]


def _change(root: Path, second: list[str], change: str) -> list[str]:
    if change == "remove-imports":
        paths = ["tests/test_a.py", "tests/test_b.py"]
        for path in paths:
            (root / path).write_text("def test_normalize_value(): pass\n")
        return paths
    paths = _add(root, "c", with_test=change != "definitions")
    if change == "rename":
        for path in second:
            (root / path).unlink()
        paths.extend(second)
    return paths


@pytest.mark.parametrize("change", ["rename", "add", "remove-imports", "definitions"])
def test_ambiguous_owner_changes_even_when_the_first_candidate_is_stable(
    tmp_path: Path,
    change: str,
) -> None:
    (tmp_path / "src").mkdir()
    (tmp_path / "tests").mkdir()
    with_test = change != "definitions"
    _add(tmp_path, "a", with_test=with_test)
    second = _add(tmp_path, "b", with_test=with_test)
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        previous = cm.tasks.evidence(_TASK)
        paths = _change(tmp_path, second, change)
        delta, current = cm.changes.task_delta_observation(
            _TASK, paths, previous_evidence=previous
        )
    for packet in (previous, current):
        ownership = packet["ownership"]
        assert ownership["status"] == "ambiguous"
        assert ownership["owner"] is None
        assert assert_present(ownership["candidate"])["path"] == "src/a.py"
    assert "task-candidate" in delta["reused"]
    assert "owner" not in delta["reused"]
    assert "ownership-ambiguity" in delta["invalidated"]
    assert delta.get("replacement") == {"ownership": current["ownership"]}
    old = previous["ownership"]["ambiguity"]
    new = current["ownership"]["ambiguity"]
    visible = assert_object(post_change_view(delta)["replacement"])
    if change == "remove-imports":
        assert old["reason"] == "multiple-task-local-structural-owners"
        assert (
            assert_object(visible["ownership"])["reason"]
            == "multiple-exact-identifier-edit-owners"
        )
    elif change == "definitions":
        assert {item["path"] for item in new["candidates"]} == {
            "src/a.py",
            "src/b.py",
            "src/c.py",
        }
    else:
        assert old["task_local_structural_owners"] == ["src/a.py", "src/b.py"]
        expected = (
            ["src/a.py", "src/c.py"]
            if change == "rename"
            else ["src/a.py", "src/b.py", "src/c.py"]
        )
        assert assert_object(visible["structural_owners"])["shown"] == expected


def test_competing_body_edit_does_not_repeat_the_same_ambiguity(tmp_path: Path) -> None:
    (tmp_path / "src").mkdir()
    (tmp_path / "tests").mkdir()
    _add(tmp_path, "a")
    source, _ = _add(tmp_path, "b")
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        previous = cm.tasks.evidence(_TASK)
        (tmp_path / source).write_text("\n" + _SOURCE.replace("strip()", "lower()"))
        delta = cm.changes.task_delta(_TASK, [source], previous_evidence=previous)
    assert delta["ownership_status"] == "ambiguous"
    assert "ownership-ambiguity" not in delta["invalidated"]
    assert "replacement" not in delta
