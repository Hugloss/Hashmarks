import json
import threading
import time
from pathlib import Path

import pytest

from hashmarks import cli
from hashmarks.codemap import CodeMap
from hashmarks.codemap.repository_observation import packet_digest
from hashmarks.codemap.service import CodeMapService, CodeMapServiceClient


def _repo(root: Path) -> tuple[Path, str]:
    (root / "src").mkdir()
    (root / "tests").mkdir()
    source = root / "src" / "owner.py"
    source.write_text("def widget(): return 'old'\n", encoding="utf-8")
    (root / "tests" / "test_owner.py").write_text(
        "from src.owner import widget\ndef test_widget(): assert widget() == 'new'\n",
        encoding="utf-8",
    )
    return source, "change widget implementation and verify widget test"


def test_task_post_change_delta_invalidates_only_changed_revision_and_reuses_authorities(
    tmp_path: Path,
) -> None:
    source, task = _repo(tmp_path)
    with CodeMap(tmp_path) as codemap:
        codemap.index.sync()
        previous = codemap.tasks.evidence(task)
        assert "revision" in previous["provenance"]
        old_revision = previous["provenance"]["revision"]
        source.write_text("def widget(): return 'new'\n", encoding="utf-8")
        delta = codemap.changes.task_delta(
            task, ["src/owner.py"], previous_evidence=previous
        )

    assert delta["schema"] == "hashmarks.task-post-change-delta.v2"
    assert delta["change"] == "changed"
    assert delta["scope"] == "changed-paths-only"
    assert delta["consumer_owner"] == "external"
    assert "previous_index_binding" not in delta
    assert delta["path_changes"][0]["state"] == "changed"
    assert "revision" in delta["path_changes"][0]
    assert delta["path_changes"][0]["revision"] != old_revision
    assert delta["generation_after"] > delta["generation_before"]
    assert delta["invalidated"] == [
        "previous-evidence-generation",
        "candidate-source-revision",
    ]
    assert set(delta["reused"]) >= {
        "task-candidate",
        "verification-surface",
        "verification-plan",
        "selection-provenance",
    }
    assert "revision" in delta["path_changes"][0]
    assert delta["path_changes"][0]["revision"] != old_revision
    assert "replacement" not in delta
    encoded = json.dumps(delta, sort_keys=True)
    assert "edit_evidence" not in encoded
    assert "def widget" not in encoded


def test_task_post_change_delta_noop_keeps_generation_and_revision_reusable(
    tmp_path: Path,
) -> None:
    source, task = _repo(tmp_path)
    with CodeMap(tmp_path) as codemap:
        codemap.index.sync()
        previous = codemap.tasks.evidence(task)
        source.write_text(source.read_text(encoding="utf-8"), encoding="utf-8")
        delta = codemap.changes.task_delta(
            task, ["src/owner.py"], previous_evidence=previous
        )

    assert delta["change"] == "unchanged"
    assert delta["generation_after"] == delta["generation_before"]
    assert delta["path_changes"] == [{"path": "src/owner.py", "state": "unchanged"}]
    assert delta["invalidated"] == []
    assert "candidate-source-revision" in delta["reused"]


@pytest.mark.parametrize(
    ("task", "keep_original", "expected_symbol"),
    [
        ("Inspect normalize_value behavior", False, "Beta.normalize_value"),
        ("Inspect normalize_value in src/formatting.py", True, None),
    ],
)
def test_same_file_owner_renamed_or_reduced_to_file_replaces_both_roles(
    tmp_path: Path, task: str, keep_original: bool, expected_symbol: str | None
) -> None:
    (tmp_path / "src").mkdir()
    source = tmp_path / "src" / "formatting.py"
    original = (
        "class Alpha:\n    def normalize_value(self, text): return text.strip()\n"
    )
    source.write_text(original, encoding="utf-8")
    with CodeMap(tmp_path) as codemap:
        codemap.index.sync()
        previous = codemap.tasks.evidence(task)
        owner = previous["ownership"]["owner"]
        assert owner is not None and owner.get("qualname") == "Alpha.normalize_value"
        source.write_text(
            (original if keep_original else "")
            + "class Beta:\n    def normalize_value(self, text): return text.lower()\n",
            encoding="utf-8",
        )
        delta = codemap.changes.task_delta(
            task, ["src/formatting.py"], previous_evidence=previous
        )
        current = codemap.tasks.evidence(task)

    roles = {"owner", "task-candidate"}
    assert roles.issubset(delta["invalidated"])
    assert roles.isdisjoint(delta["reused"])
    assert "replacement" in delta and "ownership" in delta["replacement"]
    replacement = delta["replacement"]["ownership"]
    assert replacement == current["ownership"]
    for row in (replacement["owner"], replacement["candidate"]):
        assert row is not None and row["path"] == "src/formatting.py"
        assert row.get("qualname") == expected_symbol
    assert "verification" not in delta["replacement"]


def test_same_symbol_moved_and_edited_reuses_role_not_source(tmp_path: Path) -> None:
    (tmp_path / "src").mkdir()
    source = tmp_path / "src" / "formatting.py"
    source.write_text(
        "class Alpha:\n    def normalize_value(self, text): return text.strip()\n",
        encoding="utf-8",
    )
    task = "Inspect normalize_value behavior"
    with CodeMap(tmp_path) as codemap:
        codemap.index.sync()
        previous = codemap.tasks.evidence(task)
        source.write_text(
            "\n\nclass Alpha:\n    def normalize_value(self, text):\n        return text.lower()\n",
            encoding="utf-8",
        )
        delta = codemap.changes.task_delta(
            task, ["src/formatting.py"], previous_evidence=previous
        )

    assert {"owner", "task-candidate"}.issubset(delta["reused"])
    assert "candidate-source-revision" in delta["invalidated"]
    assert "replacement" not in delta


def test_same_file_test_rename_invalidates_verification_surface(tmp_path: Path) -> None:
    _, task = _repo(tmp_path)
    test_path = "tests/test_owner.py"
    with CodeMap(tmp_path) as codemap:
        codemap.index.sync()
        previous = codemap.tasks.evidence(task)
        selected = previous["verification"]["selected"]
        assert (
            selected is not None
            and selected.get("verification_test_symbol") == "test_widget"
        )
        (tmp_path / test_path).write_text(
            "from src.owner import widget\ndef test_widget_changed(): assert widget() == 'new'\n",
            encoding="utf-8",
        )
        delta = codemap.changes.task_delta(
            task, [test_path], previous_evidence=previous
        )

    assert {"verification-surface", "verification-plan"}.issubset(delta["invalidated"])
    assert "verification-surface" not in delta["reused"]
    assert "replacement" in delta and "verification" in delta["replacement"]
    assert "ownership" not in delta["replacement"]
    selected = delta["replacement"]["verification"]["selected"]
    assert selected is not None and selected["path"] == test_path
    assert selected.get("verification_test_symbol") == "test_widget_changed"


def test_task_post_change_delta_rejects_historical_v4_packet_before_sync(
    tmp_path: Path,
) -> None:
    source, task = _repo(tmp_path)
    with CodeMap(tmp_path) as codemap:
        codemap.index.sync()
        previous = codemap.tasks.evidence(task)
        previous["schema"] = "hashmarks.task-evidence.v4"
        previous["evidence_packet_identity"] = "sha256:" + packet_digest(
            previous["schema"],
            {
                key: value
                for key, value in previous.items()
                if key != "evidence_packet_identity"
            },
        )
        source.write_text("def widget(): return 'new'\n", encoding="utf-8")
        generation = codemap.store.generation()
        with pytest.raises(ValueError, match="hashmarks.task-evidence.v5 packet"):
            codemap.changes.task_delta(
                task, ["src/owner.py"], previous_evidence=previous
            )
        assert codemap.store.generation() == generation


def test_task_post_change_delta_reports_new_owner_without_replaying_unchanged_verification(
    tmp_path: Path,
) -> None:
    (tmp_path / "src").mkdir()
    (tmp_path / "tests").mkdir()
    (tmp_path / "src" / "engine_a.py").write_text(
        "def widget(): return 'a'\n", encoding="utf-8"
    )
    (tmp_path / "src" / "engine_b.py").write_text(
        "def widget(): return 'b'\n", encoding="utf-8"
    )
    route = tmp_path / "src" / "route.py"
    route.write_text(
        "from src.engine_a import widget\ndef route(): return widget()\n",
        encoding="utf-8",
    )
    (tmp_path / "tests" / "test_route.py").write_text(
        "from src.route import route\ndef test_route(): assert route() == 'new'\n",
        encoding="utf-8",
    )
    task = "change route widget behavior and verify route test"
    with CodeMap(tmp_path) as codemap:
        codemap.index.sync()
        previous = codemap.tasks.evidence(task)
        assert previous["ownership"]["candidate"] is not None
        assert previous["ownership"]["candidate"]["path"] == "src/engine_a.py"
        route.write_text(
            "from src.engine_b import widget\ndef route(): return widget()\n",
            encoding="utf-8",
        )
        delta = codemap.changes.task_delta(
            task, ["src/route.py"], previous_evidence=previous
        )

    assert "replacement" in delta
    assert "ownership" in delta["replacement"]
    ownership = delta["replacement"]["ownership"]
    assert isinstance(ownership, dict)
    candidate = ownership["candidate"]
    assert isinstance(candidate, dict)
    assert candidate["path"] == "src/engine_b.py"
    assert "task-candidate" in delta["invalidated"]
    assert "verification-surface" in delta["reused"]
    assert "verification-plan" in delta["reused"]
    assert "verification" not in delta["replacement"]


def test_task_post_change_delta_rejects_non_start_packet(tmp_path: Path) -> None:
    _source, task = _repo(tmp_path)
    with CodeMap(tmp_path) as codemap:
        codemap.index.sync()
        try:
            codemap.changes.task_delta(
                task, ["src/owner.py"], previous_evidence={"schema": "wrong"}
            )
        except ValueError as exc:
            assert "hashmarks.task-evidence.v5" in str(exc)
        else:
            raise AssertionError("invalid previous_evidence must fail closed")


def test_post_change_cli_reads_exact_previous_evidence_packet(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source, task = _repo(tmp_path)
    previous_path = tmp_path / "previous-evidence.json"
    with CodeMap(tmp_path) as codemap:
        codemap.index.sync()
        previous_path.write_text(
            json.dumps(codemap.tasks.evidence(task)), encoding="utf-8"
        )
    source.write_text("def widget(): return 'new'\n", encoding="utf-8")

    assert (
        cli.main(
            [
                "--workspace",
                str(tmp_path),
                "post-change",
                task,
                "--changed",
                "src/owner.py",
                "--previous-evidence",
                str(previous_path),
            ]
        )
        == 0
    )
    output = json.loads(capsys.readouterr().out)
    assert output["schema"] == "hashmarks.task-post-change-delta.v2"
    assert output["path_changes"][0]["state"] == "changed"
    assert "candidate-source-revision" in output["invalidated"]


def _wait(client: CodeMapServiceClient) -> None:
    for _ in range(100):
        try:
            client.status()
            return
        except OSError:
            time.sleep(0.01)
    raise AssertionError("service did not start")


def test_service_task_post_change_delta_preserves_external_execution_owner(
    tmp_path: Path,
) -> None:
    source, task = _repo(tmp_path)
    socket_path = tmp_path / "post-change.sock"
    service = CodeMapService(tmp_path, socket_path=socket_path)
    thread = threading.Thread(target=service.serve_forever, daemon=True)
    thread.start()
    client = CodeMapServiceClient(tmp_path, socket_path=socket_path)
    _wait(client)
    try:
        previous = client.task_evidence(task)
        source.write_text("def widget(): return 'new'\n", encoding="utf-8")
        delta = client.task_post_change_delta(
            task, ["src/owner.py"], previous_evidence=previous
        )
        assert delta["schema"] == "hashmarks.task-post-change-delta.v2"
        assert delta["consumer_owner"] == "external"
        assert "candidate-source-revision" in delta["invalidated"]
    finally:
        client.stop()
        thread.join(timeout=5)


def test_external_evaluation_post_change_qualification_freezes_before_secret_join(
    tmp_path: Path,
) -> None:
    from scripts.agent_evaluation.generate_hard_agent_corpus import generate
    from scripts.agent_evaluation.score_agent_post_edit_delta import run

    repo = tmp_path / "repo"
    public = tmp_path / "public.json"
    secret = tmp_path / "secret.json"
    output = tmp_path / "post-change.json"
    generate(repo, public, secret, cases_per_category=1)
    payload = run(repo, public, secret, output)

    assert payload["summary"]["tasks"] == 6
    assert payload["summary"]["fully_correct"] == 6
    assert payload["summary"]["path_change_detected"] == 6
    assert payload["summary"]["revision_invalidated"] == 6
    assert payload["summary"]["generation_invalidated"] == 6
    assert payload["summary"]["candidate_reused"] == 6
    assert payload["summary"]["verification_surface_reused"] == 6
    assert payload["summary"]["verification_plan_reused"] == 6
    assert payload["summary"]["replacement_absent"] == 6
    assert (
        payload["summary"]["delta_visible_bytes"]
        < payload["summary"]["full_refreshed_start_visible_bytes"]
    )
    assert (
        payload["protocol"][
            "secret_join_after_start_edit_delta_and_counterfactual_freeze"
        ]
        is True
    )


def test_task_post_change_delta_rejects_foreign_repository_previous_evidence(
    tmp_path: Path,
) -> None:
    repo_a = tmp_path / "repo-a"
    repo_b = tmp_path / "repo-b"
    repo_a.mkdir()
    repo_b.mkdir()
    source_a, task = _repo(repo_a)
    _source_b, _ = _repo(repo_b)
    with CodeMap(repo_a) as codemap_a:
        codemap_a.index.sync()
        previous = codemap_a.tasks.evidence(task)
    with CodeMap(repo_b) as codemap_b:
        codemap_b.index.sync()
        try:
            codemap_b.changes.task_delta(
                task, ["src/owner.py"], previous_evidence=previous
            )
        except ValueError as exc:
            assert "repository-mismatch" in str(exc)
        else:
            raise AssertionError("foreign repository continuity must fail closed")


def test_task_post_change_delta_rejects_previous_evidence_for_other_task(
    tmp_path: Path,
) -> None:
    _source, task = _repo(tmp_path)
    with CodeMap(tmp_path) as codemap:
        codemap.index.sync()
        previous = codemap.tasks.evidence(task)
        try:
            codemap.changes.task_delta(
                "different task", ["src/owner.py"], previous_evidence=previous
            )
        except ValueError as exc:
            assert "task-mismatch" in str(exc)
        else:
            raise AssertionError("cross-task continuity must fail closed")


def test_task_post_change_delta_rejects_tampered_context_identity(
    tmp_path: Path,
) -> None:
    _source, task = _repo(tmp_path)
    with CodeMap(tmp_path) as codemap:
        codemap.index.sync()
        previous = codemap.tasks.evidence(task)
        previous["provenance"] = previous["provenance"].copy()
        previous["provenance"]["context_identity"] = "sha256:" + "0" * 64
        try:
            codemap.changes.task_delta(
                task, ["src/owner.py"], previous_evidence=previous
            )
        except ValueError as exc:
            assert "context-identity-mismatch" in str(exc)
        else:
            raise AssertionError("tampered evidence context must fail closed")


def test_task_post_change_delta_rejects_tampered_retained_ownership(
    tmp_path: Path,
) -> None:
    _source, task = _repo(tmp_path)
    with CodeMap(tmp_path) as codemap:
        codemap.index.sync()
        previous = codemap.tasks.evidence(task)
        assert previous["ownership"]["candidate"] is not None
        previous["ownership"]["candidate"]["path"] = "tests/test_owner.py"

        try:
            codemap.changes.task_delta(
                task, ["src/owner.py"], previous_evidence=previous
            )
        except ValueError as exc:
            assert "evidence-packet-identity-mismatch" in str(exc)
        else:
            raise AssertionError("tampered retained decision evidence must fail closed")


def test_task_post_change_delta_rejects_tampered_retained_verification(
    tmp_path: Path,
) -> None:
    _source, task = _repo(tmp_path)
    with CodeMap(tmp_path) as codemap:
        codemap.index.sync()
        previous = codemap.tasks.evidence(task)
        verification_plan = previous["verification"]["plan"]
        assert verification_plan["available"]
        assert "argv" in verification_plan
        verification_plan["argv"] = ["pytest", "forged-target"]

        try:
            codemap.changes.task_delta(
                task, ["src/owner.py"], previous_evidence=previous
            )
        except ValueError as exc:
            assert "evidence-packet-identity-mismatch" in str(exc)
        else:
            raise AssertionError("tampered retained verification must fail closed")


def test_task_post_change_delta_rejects_previous_generation_before_reuse(
    tmp_path: Path,
) -> None:
    source, task = _repo(tmp_path)
    with CodeMap(tmp_path) as codemap:
        codemap.index.sync()
        previous = codemap.tasks.evidence(task)
        source.write_text("def widget(): return 'new'\n", encoding="utf-8")
        codemap.index.sync(["src/owner.py"])
        try:
            codemap.changes.task_delta(
                task, ["src/owner.py"], previous_evidence=previous
            )
        except ValueError as exc:
            assert "codemap-generation-mismatch" in str(exc)
        else:
            raise AssertionError("older-generation continuity must fail closed")


def test_task_post_change_delta_rejects_unbound_previous_evidence(
    tmp_path: Path,
) -> None:
    _source, task = _repo(tmp_path)
    with CodeMap(tmp_path) as codemap:
        codemap.index.sync()
        previous = dict(codemap.tasks.evidence(task))
        previous.pop("provenance")
        try:
            codemap.changes.task_delta(
                task, ["src/owner.py"], previous_evidence=previous
            )
        except ValueError as exc:
            assert "bound authority receipt and provenance" in str(exc)
        else:
            raise AssertionError("unbound continuity must fail closed")
