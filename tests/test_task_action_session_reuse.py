from __future__ import annotations

from typing import TYPE_CHECKING
from unittest.mock import patch

from hashmarks import CodeMap
from hashmarks.codemap import verification_relevance_model
from hashmarks.codemap.task_action_types import _TaskActionSelectionState
from hashmarks.codemap.task_retrieval import _TaskRetrievalResult
from hashmarks.codemap.verification_relevance_model import _VerificationInputs

if TYPE_CHECKING:
    from pathlib import Path

    from pytest import MonkeyPatch


def _repo(root: Path) -> str:
    (root / "src").mkdir(parents=True)
    (root / "tests").mkdir()
    (root / "src" / "owner.py").write_text(
        "def widget(value: str) -> str:\n    return value + '-old'\n",
        encoding="utf-8",
    )
    (root / "tests" / "test_owner.py").write_text(
        "from src.owner import widget\n\n"
        "def test_widget():\n    assert widget('x') == 'x-new'\n",
        encoding="utf-8",
    )
    return "fix widget behavior and verify owner test"


def test_identical_task_action_requests_reuse_one_session_composition(
    tmp_path: Path,
    monkeypatch: MonkeyPatch,
) -> None:
    task = _repo(tmp_path)
    with CodeMap(tmp_path) as codemap:
        codemap.index.sync()
        calls = 0
        original = codemap.search.observe_task

        def counted(*args, **kwargs) -> _TaskRetrievalResult:
            nonlocal calls
            calls += 1
            return original(*args, **kwargs)

        monkeypatch.setattr(codemap.search, "observe_task", counted)
        with codemap.reads.session():
            first = codemap.tasks.action_map(task, limit=20, per_role=3)
            second = codemap.tasks.action_map(task, limit=20, per_role=3)
            stats = codemap.reads.stats()

        assert second == first
        assert calls == 1
        assert stats["task_action_miss"] == 1
        assert stats["task_action_hit"] == 1


def test_task_action_reuse_key_includes_task_limit_and_per_role(
    tmp_path: Path,
    monkeypatch: MonkeyPatch,
) -> None:
    task = _repo(tmp_path)
    with CodeMap(tmp_path) as codemap:
        codemap.index.sync()
        calls = 0
        original = codemap.search.observe_task

        def counted(*args, **kwargs) -> _TaskRetrievalResult:
            nonlocal calls
            calls += 1
            return original(*args, **kwargs)

        monkeypatch.setattr(codemap.search, "observe_task", counted)
        compositions = 0
        nominate = codemap.ownership.nominate

        def counted_nomination(*args, **kwargs) -> _TaskActionSelectionState:
            nonlocal compositions
            compositions += 1
            return nominate(*args, **kwargs)

        monkeypatch.setattr(codemap.ownership, "nominate", counted_nomination)
        with codemap.reads.session():
            codemap.tasks.action_map(task, limit=20, per_role=3)
            codemap.tasks.action_map(task + " safely", limit=20, per_role=3)
            codemap.tasks.action_map(task, limit=21, per_role=3)
            codemap.tasks.action_map(task, limit=20, per_role=4)
            codemap.tasks.action_map(task, limit=20, per_role=3)
            stats = codemap.reads.stats()

        assert compositions == 4
        assert calls == 3
        assert stats["task_action_miss"] == 4
        assert stats["task_action_hit"] == 1


def test_cached_task_action_isolated_from_caller_mutation(tmp_path: Path) -> None:
    task = _repo(tmp_path)
    with CodeMap(tmp_path) as codemap:
        codemap.index.sync()
        with codemap.reads.session():
            first = codemap.tasks.action_map(task)
            original_canonical = list(first["canonical"])
            first["canonical"].clear()
            first["bounds"]["limit"] = -1
            second = codemap.tasks.action_map(task)

        assert second["canonical"] == original_canonical
        assert second["bounds"]["limit"] == 20


def test_task_action_cache_is_not_reused_across_decision_sessions(
    tmp_path: Path,
    monkeypatch: MonkeyPatch,
) -> None:
    task = _repo(tmp_path)
    with CodeMap(tmp_path) as codemap:
        codemap.index.sync()
        calls = 0
        original = codemap.search.observe_task

        def counted(*args, **kwargs) -> _TaskRetrievalResult:
            nonlocal calls
            calls += 1
            return original(*args, **kwargs)

        monkeypatch.setattr(codemap.search, "observe_task", counted)
        with codemap.reads.session():
            codemap.tasks.action_map(task)
            codemap.tasks.action_map(task)
        with codemap.reads.session():
            codemap.tasks.action_map(task)

        assert calls == 2


def test_unchanged_action_rechecks_each_verification_input_once(tmp_path: Path) -> None:
    task = _repo(tmp_path)
    (tmp_path / "pyproject.toml").write_text("[tool.pytest.ini_options]\n")
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        with cm.reads.session():
            earlier = cm.tasks.action_map(task)
            with patch.object(
                cm.source,
                "_bounded_source_observation",
                wraps=cm.source._bounded_source_observation,
            ) as reads:
                assert cm.tasks.action_map(task) == earlier
            paths = [call.args[0] for call in reads.call_args_list]
            assert {"pyproject.toml", "tests/pytest.ini", "tests/test_owner.py"} <= set(
                paths
            )
            assert len(paths) == len(set(paths))
            assert cm.reads.stats()["task_action_hit"] == 1


def test_input_bound_disables_reuse_without_clipping_results(
    tmp_path: Path, monkeypatch: MonkeyPatch
) -> None:
    task = _repo(tmp_path)
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        expected = cm.tasks.action_map(task)
        monkeypatch.setattr(verification_relevance_model, "_MAX_REUSE_MEMBERS", 1)
        with cm.reads.session():
            assert cm.tasks.action_map(task) == expected
            assert cm.tasks.action_map(task) == expected
            assert cm.reads.stats()["task_action_hit"] == 0
            assert cm.reads.stats()["task_action_miss"] == 2


def test_uncertain_or_conflicting_inputs_cannot_authorize_a_hit() -> None:
    absent = {"path": "pytest.ini", "state": "known-absent"}
    for unsupported in (
        None,
        {"state": "known-absent"},
        {"path": "other", "state": "unknown"},
        {"path": "other", "state": "known-present"},
        {"path": "other", "state": "known-absent", "member_revision": "a"},
        {"path": "pytest.ini", "state": "known-present", "member_revision": "b"},
    ):
        inputs = _VerificationInputs()
        inputs.record([absent, unsupported, absent])
        assert inputs.claims() is None
    inputs = _VerificationInputs()
    inputs.record_support({"available": False})
    assert inputs.claims() is None
