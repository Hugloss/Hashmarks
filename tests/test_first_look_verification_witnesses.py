"""Bounded first-look test/source witnesses preserve unresolved ownership."""

from __future__ import annotations

from copy import deepcopy
from pathlib import Path

import pytest
from contract_assertions import assert_object, assert_records

from hashmarks import CodeMap
from hashmarks.evidence_inspection import task_first_look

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
