from pathlib import Path

import pytest
from contract_assertions import assert_present

from hashmarks.codemap import CodeMap
from hashmarks.codemap.index_watch import _IndexWatchSession
from hashmarks.codemap.task_evidence_types import (
    SourceReadPending,
    TaskEvidencePacket,
    TaskFreshness,
    TaskOwnership,
    TaskSourceEvidence,
    TaskVerification,
)


def _repo(root: Path) -> None:
    (root / "src").mkdir()
    (root / "tests").mkdir()
    (root / "src" / "engine.py").write_text(
        "def cobalt_value() -> str:\n    return 'old'\n", encoding="utf-8"
    )
    (root / "tests" / "test_engine.py").write_text(
        "from src.engine import cobalt_value\n\n"
        "def test_cobalt_value():\n    assert cobalt_value() == 'new'\n",
        encoding="utf-8",
    )


def _task() -> str:
    return "Change cobalt_value from old to new and verify cobalt_value"


def _ownership(start: TaskEvidencePacket) -> TaskOwnership:
    value = start.get("ownership")
    assert isinstance(value, dict)
    return value


def _verification(start: TaskEvidencePacket) -> TaskVerification:
    value = start.get("verification")
    assert isinstance(value, dict)
    return value


def _freshness(start: TaskEvidencePacket) -> TaskFreshness:
    value = start.get("freshness")
    assert isinstance(value, dict)
    return value


def test_task_evidence_exposes_compact_selection_source_revision_and_unknown_freshness(
    tmp_path: Path,
) -> None:
    _repo(tmp_path)
    with CodeMap(tmp_path) as codemap:
        codemap.index.sync()
        start = codemap.tasks.evidence(_task(), token_budget=512)

    with CodeMap(tmp_path) as codemap:
        row = codemap.store.file_row("src/engine.py")
        assert row is not None
        expected = str(row["file_digest"])
    provenance = start["provenance"]
    assert _ownership(start)["basis"] in {"exact-symbol", "unique-exact-symbol"}
    assert provenance["why"] == "canonical-edit-role"
    assert "revision" in provenance
    assert provenance["revision"] == expected
    assert provenance["freshness"] == "unknown"
    assert _freshness(start)["state"] == "unknown"
    assert "generation" not in provenance
    assert "freshness_reason" not in provenance


def test_task_evidence_maps_generation_bound_continuity_to_current(
    tmp_path: Path,
) -> None:
    _repo(tmp_path)
    with CodeMap(tmp_path) as codemap:
        codemap.index.sync()
        watcher = _IndexWatchSession(codemap.index, None)
        watcher.acquire()
        assert watcher.tracker.mark_reconciled(expected_generation=0)
        watcher.publish()
        start = codemap.tasks.evidence(_task(), token_budget=512)

    provenance = start["provenance"]
    assert provenance["freshness"] == "current"
    assert _freshness(start)["state"] == "current"
    assert "identity_generation" not in provenance
    assert "freshness_reason" not in provenance


def test_task_evidence_reports_stale_when_continuity_reports_change(
    tmp_path: Path,
) -> None:
    _repo(tmp_path)
    with CodeMap(tmp_path) as codemap:
        codemap.index.sync()
        watcher = _IndexWatchSession(codemap.index, None)
        watcher.acquire()
        assert watcher.tracker.mark_reconciled(expected_generation=0)
        watcher.tracker.mark_dirty(["src/engine.py"])
        watcher.publish()
        start = codemap.tasks.evidence(_task(), token_budget=512)

    assert _freshness(start)["state"] == "stale"
    assert start["provenance"]["freshness"] == "stale"
    assert "freshness_reason" in start["provenance"]
    assert start["provenance"]["freshness_reason"] == "continuity-reported-change"


def test_task_evidence_marks_action_stale_if_selected_source_refresh_changes_generation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _repo(tmp_path)
    with CodeMap(tmp_path) as codemap:
        codemap.index.sync()
        original = codemap.tasks._task_evidence_evidence_item

        def mutate_then_project(
            row: dict[str, object], *, role: str, token_budget: int, task: str = ""
        ) -> tuple[TaskSourceEvidence | None, SourceReadPending | None]:
            path = tmp_path / str(row["path"])
            path.write_text(
                path.read_text(encoding="utf-8") + "# changed during packet\n",
                encoding="utf-8",
            )
            return original(row, role=role, token_budget=token_budget, task=task)

        monkeypatch.setattr(
            codemap.tasks, "_task_evidence_evidence_item", mutate_then_project
        )
        start = codemap.tasks.evidence(_task(), token_budget=512)

    assert _freshness(start)["state"] == "stale"
    provenance = start["provenance"]
    assert provenance["freshness"] == "stale"
    assert "freshness_reason" in provenance
    assert provenance["freshness_reason"] == "generation-changed-during-start"
    assert "selection_generation" in provenance
    assert "generation" in provenance
    assert provenance["selection_generation"] < provenance["generation"]


def test_config_projection_provenance_stays_post_selection(tmp_path: Path) -> None:
    from scripts.agent_evaluation.generate_hard_agent_corpus import generate

    repo = tmp_path / "repo"
    public = tmp_path / "public.json"
    secret = tmp_path / "secret.json"
    generate(repo, public, secret, cases_per_category=1)
    import json

    tasks = json.loads(public.read_text(encoding="utf-8"))["tasks"]
    task = next(row for row in tasks if row["id"] == "hard-004")
    # This test qualifies source projection/provenance after explicit selection;
    # the natural-language ranking alone does not establish config ownership.
    policy = next(repo.glob("src/*/policy.toml")).relative_to(repo).as_posix()
    with CodeMap(repo) as codemap:
        codemap.index.sync()
        start = codemap.tasks.evidence(f"{task['query']} in {policy}", token_budget=512)

    assert assert_present(_ownership(start)["candidate"])["path"].endswith(
        "policy.toml"
    )
    assert (
        assert_present(_ownership(start)["source_evidence"])["representation"]
        == "config-key-range"
    )
    assert start["provenance"]["why"] == "contract-authority"
    assert "revision" in start["provenance"]
    assert len(start["provenance"]["revision"]) == 64


def test_task_evidence_context_identity_is_budget_independent_and_revision_bound(
    tmp_path: Path,
) -> None:
    _repo(tmp_path)
    with CodeMap(tmp_path) as codemap:
        codemap.index.sync()
        starts = [
            codemap.tasks.evidence(_task(), token_budget=budget)
            for budget in (1, 32, 512)
        ]
        identities = {str(start["provenance"]["context_identity"]) for start in starts}
        assert len(identities) == 1
        assert next(iter(identities)).startswith("sha256:")

        (tmp_path / "src" / "engine.py").write_text(
            "def cobalt_value() -> str:\n    return 'new-revision'\n", encoding="utf-8"
        )
        codemap.index.sync()
        changed = codemap.tasks.evidence(_task(), token_budget=32)
    assert changed["provenance"]["context_identity"] not in identities


def test_task_evidence_context_identity_changes_with_freshness_authority(
    tmp_path: Path,
) -> None:
    _repo(tmp_path)
    with CodeMap(tmp_path) as codemap:
        codemap.index.sync()
        unknown = codemap.tasks.evidence(_task(), token_budget=32)
        watcher = _IndexWatchSession(codemap.index, None)
        watcher.acquire()
        assert watcher.tracker.mark_reconciled(expected_generation=0)
        watcher.publish()
        current = codemap.tasks.evidence(_task(), token_budget=32)
    assert unknown["provenance"]["freshness"] == "unknown"
    assert current["provenance"]["freshness"] == "current"
    assert (
        unknown["provenance"]["context_identity"]
        != current["provenance"]["context_identity"]
    )


def test_task_evidence_marks_stale_when_selected_verification_contents_change_after_sync(
    tmp_path: Path,
) -> None:
    _repo(tmp_path)
    with CodeMap(tmp_path) as codemap:
        codemap.index.sync()
        (tmp_path / "tests" / "test_engine.py").write_text(
            "def test_unrelated():\n    assert True\n", encoding="utf-8"
        )
        start = codemap.tasks.evidence(_task(), token_budget=512)
    assert _freshness(start)["state"] == "stale"
    assert (
        assert_present(_verification(start)["selected"])["path"]
        == "tests/test_engine.py"
    )
    assert start["provenance"]["freshness"] == "stale"
    assert "freshness_reason" in start["provenance"]
    assert (
        start["provenance"]["freshness_reason"]
        == "verification-changed-since-selection"
    )


def test_task_evidence_marks_stale_when_selected_verification_is_deleted_after_sync(
    tmp_path: Path,
) -> None:
    _repo(tmp_path)
    with CodeMap(tmp_path) as codemap:
        codemap.index.sync()
        (tmp_path / "tests" / "test_engine.py").unlink()
        start = codemap.tasks.evidence(_task(), token_budget=512)
    assert _freshness(start)["state"] == "stale"
    assert "freshness_reason" in start["provenance"]
    assert (
        start["provenance"]["freshness_reason"]
        == "verification-changed-since-selection"
    )


def test_task_evidence_marks_stale_when_selected_verification_is_renamed_after_sync(
    tmp_path: Path,
) -> None:
    _repo(tmp_path)
    with CodeMap(tmp_path) as codemap:
        codemap.index.sync()
        (tmp_path / "tests" / "test_engine.py").rename(
            tmp_path / "tests" / "test_engine_renamed.py"
        )
        start = codemap.tasks.evidence(_task(), token_budget=512)
    assert _freshness(start)["state"] == "stale"
    assert "freshness_reason" in start["provenance"]
    assert (
        start["provenance"]["freshness_reason"]
        == "verification-changed-since-selection"
    )


def test_task_evidence_closing_fence_catches_verification_mutation_during_packet_projection(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _repo(tmp_path)
    with CodeMap(tmp_path) as codemap:
        codemap.index.sync()
        original = codemap.tasks._task_evidence_evidence_item

        def mutate_verification_then_project(
            row: dict[str, object], *, role: str, token_budget: int, task: str = ""
        ) -> tuple[TaskSourceEvidence | None, SourceReadPending | None]:
            (tmp_path / "tests" / "test_engine.py").write_text(
                "def test_replaced():\n    assert True\n", encoding="utf-8"
            )
            return original(row, role=role, token_budget=token_budget, task=task)

        monkeypatch.setattr(
            codemap.tasks,
            "_task_evidence_evidence_item",
            mutate_verification_then_project,
        )
        start = codemap.tasks.evidence(_task(), token_budget=512)
    assert _freshness(start)["state"] == "stale"
    assert "freshness_reason" in start["provenance"]
    assert (
        start["provenance"]["freshness_reason"]
        == "verification-changed-since-selection"
    )
