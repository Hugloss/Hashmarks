"""Boundary controls for distinguishing task names and indexed scopes."""

from pathlib import Path

import pytest
from contract_assertions import assert_present

from hashmarks import CodeMap
from hashmarks.codemap.ownership_candidates import OwnershipCandidatesMixin
from hashmarks.codemap.query_primitives import _has_structural_term


def test_overlapping_qualified_names_do_not_leave_bare_fragments() -> None:
    task = "Change München.calculate_fee and AltMünchen.calculate_fee_more."
    assert OwnershipCandidatesMixin._task_action_exact_identifier_terms(task) == [
        "münchen.calculate_fee",
        "altmünchen.calculate_fee_more",
    ]


def test_unicode_anchors_keep_non_ascii_letters_and_marks() -> None:
    count = OwnershipCandidatesMixin._identifier_anchor_count
    assert count("unrelated", ["自動_振込", "___"]) == 0
    assert count("test_自動振込", ["自動_振込"]) == 1
    assert count("test_fee_rate", ["fee_rate\u0301"]) == 0
    assert count("CandidateCheckpoint", ["candidate_checkpoint"]) == 1
    assert _has_structural_term("test_charge_fee", "charge_fee")
    assert not _has_structural_term("écharge_fee", "charge_fee")
    assert not _has_structural_term("fee_rate\u0301", "fee_rate")


def test_module_prefix_cannot_replace_the_requested_class(tmp_path: Path) -> None:
    (tmp_path / "münchen.py").write_text(
        "class Other:\n    def calculate_fee(self): pass\n", encoding="utf-8"
    )
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        action = cm.tasks.action_map("Change München.calculate_fee")
        assert action["admitted_edit"] is None
        qualified = cm.tasks.action_map("Change münchen.Other.calculate_fee")
        assert assert_present(qualified["admitted_edit"])["path"] == "münchen.py"


def test_repeated_qualified_declarations_cannot_resolve_a_unique_edit(
    tmp_path: Path,
) -> None:
    (tmp_path / "owner.py").write_text(
        "class München:\n    def calculate_fee(self): pass\n" * 2, encoding="utf-8"
    )
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        action = cm.tasks.action_map("Change München.calculate_fee", limit=1)
        literal = cm.tasks.action_map("Change München.calculate_fee in owner.py")
    assert action["admitted_edit"] is None
    assert action["ownership_authority"]["owner_resolved"] is False
    edit = assert_present(literal["edit"])
    assert edit.get("qualname") == "München.calculate_fee"
    assert edit.get("start_line") is None
    assert edit.get("end_line") is None
    assert edit.get("signature") is None


@pytest.mark.parametrize(
    ("requested", "sibling"),
    [
        ("$charge_fee", "charge_fee"),
        ("fee_rate\u200dβ", "fee_rate"),
        ("fee_rate\u200cβ", "fee_rate"),
        ("fee_rate\u0301", "fee_rate"),
    ],
)
def test_javascript_identifiers_stay_whole(
    tmp_path: Path, requested: str, sibling: str
) -> None:
    pytest.importorskip("tree_sitter_language_pack")
    for path, name in (("owner.js", requested), ("other.js", sibling)):
        (tmp_path / path).write_text(
            f"export function {name}() {{}}\n", encoding="utf-8"
        )
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        action = cm.tasks.action_map(f"Change {requested}", limit=1)
    owner = assert_present(action["admitted_edit"])
    assert owner["path"] == "owner.js"
    assert owner.get("name") == requested


@pytest.mark.parametrize("reexport", [False, True])
def test_normalized_module_member_uses_python_export_spelling(
    tmp_path: Path, reexport: bool
) -> None:
    path = "implementation.py" if reexport else "fees.py"
    (tmp_path / path).write_text("def fee_raté(): pass\n", encoding="utf-8")
    if reexport:
        (tmp_path / "fees.py").write_text(
            "from implementation import fee_raté\n", encoding="utf-8"
        )
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        action = cm.tasks.action_map("Change fees.fee_rate\u0301", limit=1)
    assert action["exact_identifier_search"]["completeness"] == "complete"
    assert assert_present(action["admitted_edit"])["path"] == path
    assert action["owner_basis"] == (
        "exact-import-owner" if reexport else "qualified-symbol"
    )
