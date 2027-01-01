"""A reused verifier plan does not preserve alternate reference locators."""

from pathlib import Path

from contract_assertions import assert_object, assert_present, assert_records

from hashmarks import CodeMap
from hashmarks.codemap.task_evidence_contract import read_post_change_delta
from hashmarks.evidence_inspection import post_change_view, task_first_look

_TASK = "Inspect update_metadata behavior"
_FRONTEND = "tests/test_frontend.py"
_ARCHIVE = "tests/test_archive.py"
_LIVE = "src/live.py"
_LEGACY = "src/legacy.py"
_LABEL = "verification-candidate-reference-locators"


def _test_source(module: str, expected: bool, trailing: str = "") -> str:
    return (
        f"from src.{module} import Worker as Current\n\n"
        "def test_response():\n"
        f"    assert Current().update_metadata()['canonical'] is {expected}{trailing}\n"
    )


def _fixture(root: Path) -> None:
    (root / "src").mkdir()
    (root / "tests").mkdir()
    for module, expected in (("live", True), ("legacy", False)):
        (root / f"src/{module}.py").write_text(
            f"class Worker:\n    def update_metadata(self):\n        return {{'canonical': {expected}}}\n"
        )
    (root / _ARCHIVE).write_text(_test_source("legacy", False))
    (root / _FRONTEND).write_text(_test_source("live", True))


def _witness(endpoint: object, source: str) -> None:
    body = assert_object(endpoint)
    assert body["test_symbol"] == "test_response"
    assert body["verification_selection_authority"] is False
    assert body["edit_relationship"] == "unestablished"
    assert body["negative_evidence_admissible"] is False
    bases = assert_object(body["source_candidate_basis"])
    rows = assert_records(bases["shown"])
    assert len(rows) == 1
    assert rows[0]["path"] == source
    # The class import is observed, not an exact method or runtime proof.
    assert rows[0]["symbol"] == "Worker"
    assert rows[0]["ownership_authority"] is False
    assert rows[0]["direct_reference"] is True
    assert bases["omitted"] == 3


def test_alternate_reference_reroute_is_visible_without_replacing_selected_plan(
    tmp_path: Path,
) -> None:
    _fixture(tmp_path)
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        before = cm.tasks.evidence(_TASK)
        (tmp_path / _FRONTEND).write_text(_test_source("legacy", False))
        delta, current = cm.changes.task_delta_observation(
            _TASK, [_FRONTEND], previous_evidence=before
        )
        (tmp_path / _FRONTEND).write_text(_test_source("live", True))
        reverse, restored = cm.changes.task_delta_observation(
            _TASK, [_FRONTEND], previous_evidence=current
        )
    assert before["ownership"]["owner"] is None
    assert before["verification"]["selected"] == current["verification"]["selected"]
    assert assert_present(before["verification"]["selected"])["path"] == _ARCHIVE
    assert before["verification"]["plan"] == current["verification"]["plan"]
    assert (
        before["verification"]["relevance"]["selected"]
        == current["verification"]["relevance"]["selected"]
    )
    for compared, old, new in ((delta, _LIVE, _LEGACY), (reverse, _LEGACY, _LIVE)):
        assert {"verification-plan", "verification-surface"} <= set(compared["reused"])
        assert "verification-qualification" not in compared["invalidated"]
        assert _LABEL in compared["invalidated"]
        assert _LABEL not in compared["reused"]
        assert "replacement" not in compared
        comparison = assert_object(compared.get("verification_candidate_references"))
        assert comparison["scope"] == "bounded-positive-candidate-reference-locators"
        assert comparison["source_revisions_compared"] is False
        assert comparison["negative_evidence_admissible"] is False
        assert comparison["changed_rows_omitted"] == 0
        rows = assert_records(comparison["changes"])
        assert len(rows) == 1 and rows[0]["path"] == _FRONTEND
        _witness(rows[0]["before"], old)
        _witness(rows[0]["after"], new)
        assert (
            post_change_view(compared)["verification_candidate_references"]
            == comparison
        )
        assert read_post_change_delta(compared) == compared
    for packet, expected in ((before, _LIVE), (current, _LEGACY), (restored, _LIVE)):
        relevance = assert_object(task_first_look(packet)["verification_relevance"])
        row = next(
            row
            for row in assert_records(relevance["candidate_reference_witnesses"])
            if row["path"] == _FRONTEND
        )
        _witness(row, expected)


def test_body_only_edit_does_not_change_positive_reference_locators(
    tmp_path: Path,
) -> None:
    _fixture(tmp_path)
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        before = cm.tasks.evidence(_TASK)
        (tmp_path / _FRONTEND).write_text(
            _test_source("live", True, "  # unchanged witness")
        )
        delta, current = cm.changes.task_delta_observation(
            _TASK, [_FRONTEND], previous_evidence=before
        )
    assert (
        before["verification"]["relevance"]["candidates"]
        != current["verification"]["relevance"]["candidates"]
    )
    assert _LABEL not in delta["invalidated"]
    assert _LABEL not in delta["reused"]
    assert "verification_candidate_references" not in delta
    assert {"verification-plan", "verification-surface"} <= set(delta["reused"])


def test_disappearing_positive_locator_is_not_repository_absence(
    tmp_path: Path,
) -> None:
    _fixture(tmp_path)
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        before = cm.tasks.evidence(_TASK)
        (tmp_path / _FRONTEND).write_text("def test_response():\n    assert True\n")
        delta = cm.changes.task_delta(_TASK, [_FRONTEND], previous_evidence=before)
    comparison = assert_object(delta.get("verification_candidate_references"))
    row = next(
        item
        for item in assert_records(comparison["changes"])
        if item["path"] == _FRONTEND
    )
    _witness(row["before"], _LIVE)
    assert row["after"] is None
    assert comparison["negative_evidence_admissible"] is False


def test_candidate_reference_comparison_counts_bounds_and_ignores_reordering() -> None:
    from hashmarks.codemap.post_change import _candidate_reference_comparison

    def packet(prefix: str, *, reverse: bool = False) -> dict[str, object]:
        candidates = [
            {
                "path": f"tests/test_{index}.py",
                "test_symbol": "test_target",
                "source_candidate_basis": [
                    {"path": f"{prefix}{base}.py", "direct_reference": True}
                    for base in range(5)
                ],
            }
            for index in range(5)
        ]
        if reverse:
            candidates.reverse()
            for row in candidates:
                assert isinstance(row["source_candidate_basis"], list)
                row["source_candidate_basis"].reverse()
        return {"verification": {"relevance": {"candidates": candidates}}}

    before = packet("old")
    assert _candidate_reference_comparison(before, packet("old", reverse=True)) is None
    comparison = assert_object(_candidate_reference_comparison(before, packet("new")))
    assert comparison["negative_evidence_admissible"] is False
    assert comparison["changed_rows_omitted"] == 2
    changed = assert_records(comparison["changes"])
    assert len(changed) == 3
    for row in changed:
        for endpoint in (row["before"], row["after"]):
            bases = assert_object(assert_object(endpoint)["source_candidate_basis"])
            assert len(assert_records(bases["shown"])) == 3
            assert bases["omitted"] == 2
