"""A nearer pytest configuration can appear during a single read scope."""

from pathlib import Path

import pytest
from contract_assertions import assert_object, assert_records

from hashmarks import CodeMap
from hashmarks.codemap.decision_session import DecisionRefreshRequired

_TEST = "tests/test_fee.py"
_NEAR = "tests/pyproject.toml"


def _repository(root: Path) -> None:
    (root / "tests").mkdir()
    (root / "lib").mkdir()
    (root / "lib/owner.py").write_text("def quote_fee(): return 10\n")
    (root / _TEST).write_text(
        "from owner import quote_fee\ndef test_fee(): assert quote_fee()\n"
    )
    (root / "pyproject.toml").write_text(
        "[tool.pytest.ini_options]\npythonpath=['lib']\n"
    )


def test_new_nearer_manifest_requires_reconciliation_inside_read(
    tmp_path: Path,
) -> None:
    _repository(tmp_path)
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        with cm.reads.session():
            earlier = cm.verification.nomination(_TEST)
            assert earlier["confidence"] == "high"
            assert {"path": _NEAR, "state": "known-absent"} in assert_records(
                earlier["supporting_source_members"]
            )
            (tmp_path / _NEAR).write_text("[tool.pytest]\naddopts=['-q']\n")
            with pytest.raises(DecisionRefreshRequired) as refresh:
                cm.verification.nomination(_TEST)
            assert refresh.value.path == _NEAR

        current = cm.verification.nomination(_TEST)
        assert current["confidence"] == "medium"
        members = assert_records(current["supporting_source_members"])
        assert [row["path"] for row in members] == [_TEST, _NEAR]
        assert members[1]["state"] == "known-present"
        assert current["nomination_identity"] != earlier["nomination_identity"]


@pytest.mark.parametrize("target", ["../pyproject.toml", "missing.toml"])
def test_nearer_symlink_blocks_previously_qualified_parent(
    tmp_path: Path, target: str
) -> None:
    _repository(tmp_path)
    nearer = tmp_path / _NEAR
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        with cm.reads.session():
            earlier = cm.verification.nomination(_TEST)
            assert earlier["confidence"] == "high"
            nearer.symlink_to(target)
            blocked = cm.verification.nomination(_TEST)
            assert blocked["available"] is False
            assert blocked["reason"] == "source-evidence-unqualified"
            nearer.unlink()
            assert cm.verification.nomination(_TEST) == earlier


def test_dangling_pytest_ini_withdraws_parent_pythonpath_inside_read(
    tmp_path: Path,
) -> None:
    _repository(tmp_path)
    task = "Change quote_fee in lib/owner.py"
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        with cm.reads.session():
            earlier = cm.tasks.verification_relevance(task)
            (qualified,) = earlier["candidates"]
            assert assert_object(qualified.get("import_context"))["roots"] == ["lib"]
            assert qualified.get("direct_reference") is True
            (tmp_path / "tests/pytest.ini").symlink_to("missing.ini")
            # A different task exercises a new selection in the same read.
            current = cm.tasks.verification_relevance(task + " to handle discounts")
            (uncertain,) = current["candidates"]
            assert uncertain["path"] == _TEST
            assert "import_context" not in uncertain
            assert uncertain.get("direct_reference") is False
            assert current.get("negative_evidence_admissible") is False
