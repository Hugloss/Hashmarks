"""Bounded first-look test/source witnesses preserve unresolved ownership."""

from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path

import pytest
from contract_assertions import assert_object, assert_records

from hashmarks import CodeMap
from hashmarks.cli import main
from hashmarks.evidence_inspection import task_first_look
from hashmarks.evidence_presentation_response import presentation_response

_TASK = "Inspect update_metadata behavior"


def _fixture(root: Path, names: list[str]) -> None:
    (root / "src").mkdir()
    (root / "tests").mkdir()
    for name in names:
        (root / "src" / f"{name}.py").write_text(
            "class Worker:\n    def update_metadata(self):\n        return True\n"
        )
        (root / "tests" / f"test_{name}.py").write_text(
            f"from src.{name} import Worker as Alias\n\n"
            "def test_response():\n    assert Alias().update_metadata()\n"
        )


def _assert_witness(shown: dict[str, object], record: dict[str, object]) -> None:
    assert shown["path"] == record["path"]
    assert shown["verification_selection_authority"] is False
    assert shown["edit_relationship"] == "unestablished"
    assert shown["negative_evidence_admissible"] is False
    bases = assert_records(record["source_candidate_basis"])
    expected = [
        basis
        for basis in bases
        if basis.get("direct_reference") or basis.get("indirect_reference")
    ][:3]
    projected = assert_object(shown["source_candidate_basis"])
    rows = assert_records(projected["shown"])
    assert projected["omitted"] == len(bases) - len(rows)
    assert len(rows) == len(expected)
    for row, basis in zip(rows, expected, strict=True):
        assert all(basis[key] == value for key, value in row.items())
        # The class import is a real reference, not a resolved method call.
        assert row["symbol"] == "Worker"
        assert row["ownership_authority"] is False
        assert row["direct_reference"] is True
        name = Path(str(shown["path"])).stem.removeprefix("test_")
        assert row["path"] == f"src/{name}.py"


@pytest.mark.parametrize("names", [["live", "legacy"], ["a", "b", "c", "d", "e"]])
def test_first_look_keeps_bounded_candidate_source_witnesses(
    tmp_path: Path, names: list[str]
) -> None:
    root = tmp_path / "repo"
    root.mkdir()
    _fixture(root, names)
    with CodeMap(root, state_dir=tmp_path / "state") as cm:
        cm.index.sync()
        full = cm.tasks.evidence(_TASK)
        initial = cm.tasks.evidence(_TASK, result_mode="initial")
    before = deepcopy(full)
    view = task_first_look(full)
    assert view == task_first_look(initial)
    assert full == before
    owner = assert_object(view["ownership"])
    assert owner["owner"] is None and owner["display_qualified"] is False
    assert view["negative_evidence_admissible"] is False
    observed = full["verification"]["relevance"]["candidates"]
    relevance = assert_object(view["verification_relevance"])
    witnesses = assert_records(relevance["candidate_reference_witnesses"])
    # Account for the exact producer list, not the total repository population.
    positive = []
    for candidate in observed:
        bases = assert_records(
            assert_object(candidate).get("source_candidate_basis", [])
        )
        if any(
            basis.get("direct_reference") or basis.get("indirect_reference")
            for basis in bases
        ):
            positive.append(candidate)
    assert len(positive) >= min(3, len(names))
    assert len(witnesses) == min(3, len(positive))
    assert relevance["candidate_rows_omitted"] == len(observed) - len(witnesses)
    for shown, raw in zip(witnesses, positive, strict=False):
        _assert_witness(shown, assert_object(raw))


def test_first_look_resolved_owner_does_not_add_candidate_details(
    tmp_path: Path,
) -> None:
    root = tmp_path / "repo"
    root.mkdir()
    (root / "formatting.py").write_text(
        "class Format1:\n    def normalize_value(self, text): return text.strip()\n"
    )
    with CodeMap(root, state_dir=tmp_path / "state") as cm:
        cm.index.sync()
        full = cm.tasks.evidence("Inspect Format1.normalize_value in formatting.py")
    view = task_first_look(full)
    assert assert_object(view["ownership"])["owner"] is not None
    relevance = assert_object(view["verification_relevance"])
    assert "candidate_reference_witnesses" not in relevance
    assert relevance["candidate_rows_omitted"] == len(
        full["verification"]["relevance"]["candidates"]
    )


@pytest.mark.parametrize("names", [["live", "legacy"], ["a", "b", "c", "d", "e"]])
def test_readable_initial_surfaces_share_the_first_look_witnesses(
    tmp_path: Path, names: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    root = tmp_path / "repo"
    root.mkdir()
    _fixture(root, names)
    state = tmp_path / "state"
    with CodeMap(root, state_dir=state) as cm:
        cm.index.sync()
        initial = cm.tasks.evidence(_TASK, result_mode="initial")
    previous = deepcopy(initial)
    view = assert_object(task_first_look(initial)["verification_relevance"])
    expected = {
        row["path"]: row["source_candidate_basis"]
        for row in assert_records(view["candidate_reference_witnesses"])
    }
    for format_name in ("text", "structured", "compact"):
        response = presentation_response(
            "task_evidence", initial, result_mode="initial", format=format_name
        )
        assert response["result"] == previous
        projected = assert_object(response["presentation"])
        if format_name == "text":
            lines = str(projected["text"]).splitlines()
            rows = _text_candidates(lines)
        else:
            group = next(
                row
                for row in assert_records(projected["groups"])
                if row["family"] == "verification"
            )
            rows = [
                assert_object(row["details"])
                for row in assert_records(group["findings"])
            ]
        assert _sampled_by_path(rows) == expected
    assert initial == previous
    assert (
        main(
            [
                "--workspace",
                str(root),
                "--state-dir",
                str(state),
                "task-evidence",
                _TASK,
                "--plain",
            ]
        )
        == 0
    )
    assert (
        _sampled_by_path(_text_candidates(capsys.readouterr().out.splitlines()))
        == expected
    )


def _text_candidates(lines: list[str]) -> list[dict[str, object]]:
    prefix = "Verification candidate: "
    return [
        assert_object(json.JSONDecoder().raw_decode(line.removeprefix(prefix))[0])
        for line in lines
        if line.startswith(prefix)
    ]


def _sampled_by_path(rows: list[dict[str, object]]) -> dict[object, object]:
    return {
        row["path"]: row["source_candidate_basis"]
        for row in rows
        if "source_candidate_basis" in row
    }
