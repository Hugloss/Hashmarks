from pathlib import Path
from unittest.mock import patch

from contract_assertions import assert_number

from hashmarks._development.qualification_economics import (
    qualification_classification_economics,
)
from hashmarks.qualification_classification import classify_nodeids
from hashmarks.test_shards import _nodeids


def _root() -> Path:
    return Path(__file__).resolve().parents[1]


def test_classification_economics_preserves_exact_membership_and_separates_work() -> (
    None
):
    result = qualification_classification_economics(_root())
    assert result["exact_total_membership_preserved"] is True
    assert (
        result["baseline_all_ordinary_correctness_members"]
        == result["total_verification_membership"]
    )
    assert (
        result["classified_ordinary_correctness_members"]
        == result["release_correctness_members"]
    )
    assert result["ordinary_correctness_members_avoided"] == (
        assert_number(result["process_sensitive_members"])
        + assert_number(result["empirical_benchmark_members"])
    )
    assert assert_number(result["owner_unit_count"]) > 0
    assert assert_number(result["singleton_unit_count"]) >= 7
    assert result["authority"] == "repository-intelligence-economics-only"


def test_classification_change_economics_reports_identity_bound_delta() -> None:
    root = _root()
    nodeids = [nodeid for nodeid, _weight in _nodeids(root)]
    current = classify_nodeids(root, nodeids)
    result = qualification_classification_economics(
        root,
        previous_classification=current,
    )
    assert result["classification_change_count"] == 0
    assert result["classification_changes"] == []


def test_economics_uses_one_membership_and_classification_snapshot(
    tmp_path: Path,
) -> None:
    import hashmarks._development.test_shards as selector
    import hashmarks.qualification_classification as classifier

    tests = tmp_path / "tests"
    tests.mkdir()
    (tests / "test_demo.py").write_text("def test_one(): pass\ndef test_two(): pass\n")
    with (
        patch.object(selector, "_nodeids", wraps=selector._nodeids) as collect,
        patch.object(
            classifier, "classify_nodeids", wraps=classifier.classify_nodeids
        ) as classify,
        patch.object(
            classifier,
            "repository_content_identity",
            wraps=classifier.repository_content_identity,
        ) as identify,
    ):
        result = qualification_classification_economics(tmp_path)
    assert collect.call_count == classify.call_count == identify.call_count == 1
    assert result["total_verification_membership"] == 2
    assert result["owner_unit_count"] == 1
    assert result["exact_total_membership_preserved"] is True
    assert result["repository_identity"] == result["classification_repository_identity"]
