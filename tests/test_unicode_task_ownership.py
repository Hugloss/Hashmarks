"""Task ownership must match the complete identifier in the request."""

from pathlib import Path
from unicodedata import normalize

import pytest
from contract_assertions import assert_present

from hashmarks import CodeMap


def _declaration(qualname: str) -> str:
    scope, _, name = qualname.rpartition(".")
    if scope:
        return f"class {scope}:\n    def {name}(self): pass\n"
    return f"def {name}(): pass\n"


@pytest.mark.parametrize(
    ("requested", "sibling"),
    [
        ("écharge_fee", "charge_fee"),
        ("fee_rateβ", "fee_rate"),
        ("名payroll_amt", "payroll_amt"),
        ("自動_振込", "振込"),
        ("काcharge_fee", "charge_fee"),
        ("a·b_fee", "b_fee"),
        ("München.calculate_fee", "nchen.calculate_fee"),
        ("fee_rate\u0301", "fee_rate"),
        ("Mu\u0308nchen.calculate_fee", "nchen.calculate_fee"),
        ("ｆee_rate", "ee_rate"),
        ("e\u0301_x", "e_x"),
    ],
)
def test_complete_unicode_name_owns_the_edit(
    tmp_path: Path, requested: str, sibling: str
) -> None:
    # The request can differ from the NFKC spelling recorded by Python's parser.
    canonical = normalize("NFKC", requested)
    (tmp_path / "owner.py").write_text(_declaration(canonical), encoding="utf-8")
    (tmp_path / "other.py").write_text(_declaration(sibling), encoding="utf-8")
    task = f"Change {requested}"
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        action = cm.tasks.action_map(task)
        packet = cm.tasks.evidence(task)

    owner = assert_present(action["admitted_edit"])
    assert owner["path"] == "owner.py"
    assert owner.get("qualname") == canonical
    assert owner.get("exact_identifier_projection") is True
    if "." in requested:
        assert action["owner_basis"] == "qualified-symbol"
    else:
        assert action["owner_basis"] in {"exact-symbol", "unique-exact-symbol"}
    assert packet["ownership"]["status"] == "resolved"
    assert packet["ownership"]["owner"] == owner


@pytest.mark.parametrize(
    ("requested", "sibling"),
    [
        ("écharge_fee", "charge_fee"),
        ("fee_rateβ", "fee_rate"),
        ("München.calculate_fee", "nchen.calculate_fee"),
        ("fee_rate\u0301", "fee_rate"),
        ("Mu\u0308nchen.calculate_fee", "nchen.calculate_fee"),
    ],
)
def test_missing_unicode_name_cannot_admit_a_substring_owner(
    tmp_path: Path, requested: str, sibling: str
) -> None:
    (tmp_path / "other.py").write_text(_declaration(sibling), encoding="utf-8")
    task = f"Change {requested}"
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        action = cm.tasks.action_map(task)
        packet = cm.tasks.evidence(task)

    assert action["ownership_authority"]["owner_resolved"] is False
    assert action["admitted_edit"] is None
    assert packet["ownership"]["status"] != "resolved"
    assert packet["ownership"]["owner"] is None


@pytest.mark.parametrize("target_present", [True, False])
def test_dependency_cannot_replace_the_unicode_edit_target(
    tmp_path: Path, target_present: bool
) -> None:
    (tmp_path / "dependency.py").write_text(
        _declaration("charge_fee"), encoding="utf-8"
    )
    if target_present:
        (tmp_path / "owner.py").write_text(
            _declaration("écharge_fee"), encoding="utf-8"
        )
    task = "Change écharge_fee using charge_fee"
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        action = cm.tasks.action_map(task)
        packet = cm.tasks.evidence(task)

    assert action["ownership_authority"]["owner_resolved"] is target_present
    assert packet["ownership"]["owner"] == action["admitted_edit"]
    if target_present:
        owner = assert_present(action["admitted_edit"])
        assert owner["path"] == "owner.py"
        assert owner.get("qualname") == "écharge_fee"
        assert owner.get("exact_identifier_projection") is True
    else:
        assert action["admitted_edit"] is None


@pytest.mark.parametrize("limit", [1, 20])
def test_python_normalized_and_javascript_literal_owners_are_ambiguous(
    tmp_path: Path, limit: int
) -> None:
    pytest.importorskip("tree_sitter_language_pack")
    (tmp_path / "fees.py").write_text(_declaration("fee_rate\u0301"), encoding="utf-8")
    (tmp_path / "fees.js").write_text(
        "export function fee_rate\u0301() {}\n", encoding="utf-8"
    )
    task = "Change fee_rate\u0301"
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        assert [s["name"] for s in cm.reads.symbols_for_path("fees.py")] == ["fee_raté"]
        assert [s["name"] for s in cm.reads.symbols_for_path("fees.js")] == [
            "fee_rate\u0301"
        ]
        action = cm.tasks.action_map(task, limit=limit, per_role=1)
        packet = cm.tasks.evidence(task, limit=limit, per_role=1)

    assert action["ambiguity"]["reason"] == "multiple-exact-identifier-edit-owners"
    assert action["ownership_authority"]["owner_resolved"] is False
    assert action["admitted_edit"] is None
    assert packet["ownership"]["status"] == "ambiguous"
    assert packet["ownership"]["owner"] is None


def test_javascript_identifier_does_not_inherit_python_normalization(
    tmp_path: Path,
) -> None:
    pytest.importorskip("tree_sitter_language_pack")
    (tmp_path / "fees.js").write_text(
        "export function fee_raté() {}\n", encoding="utf-8"
    )
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        literal = cm.tasks.action_map("Change fee_raté")
        action = cm.tasks.action_map("Change fee_rate\u0301")
        packet = cm.tasks.evidence("Change fee_rate\u0301")

    assert assert_present(literal["admitted_edit"]).get("qualname") == "fee_raté"
    assert action["ownership_authority"]["owner_resolved"] is False
    assert action["admitted_edit"] is None
    assert packet["ownership"]["owner"] is None
