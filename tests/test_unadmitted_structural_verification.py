"""A nominated file is not authority for replacing an unrelated verifier."""

from __future__ import annotations

from pathlib import Path

from contract_assertions import assert_array, assert_object, assert_records

from hashmarks.codemap import CodeMap
from hashmarks.evidence_inspection import task_first_look

_TASK = (
    "Change checkout.calculate_amount so it handles the shipping amount. "
    "Locate the executing implementation and the existing test that actually "
    "detects a change to that behavior. Do not edit."
)


def _fixture(root: Path) -> None:
    for path, source in {
        "shop/__init__.py": "",
        "shop/pricing.py": (
            "from typing import overload\n\n"
            "@overload\ndef total(base: int, shipping: int) -> int: ...\n\n"
            "@overload\ndef total(base: float, shipping: float) -> float: ...\n\n"
            "def total(base, shipping):\n    return base + shipping\n\n"
            "def currency() -> str:\n    return 'SEK'\n"
        ),
        "shop/checkout.py": (
            "from shop.pricing import total as calculate_amount\n"
            "from shop.pricing import currency\n"
        ),
        "shop/legacy.py": "def total(base, shipping):\n    return base\n",
        "tests/test_checkout_amount.py": (
            "from shop.checkout import calculate_amount\n\n"
            "def test_shipping_is_included():\n"
            "    assert calculate_amount(10, 3) == 13\n"
        ),
        "tests/test_checkout_currency.py": (
            "from shop.checkout import calculate_amount, currency\n\n"
            "def test_currency():\n    assert currency() == 'SEK'\n"
        ),
        "tests/test_legacy.py": (
            "from shop.legacy import total\n\n"
            "def test_old_amount():\n    assert total(10, 3) == 10\n"
        ),
    }.items():
        member = root / path
        member.parent.mkdir(parents=True, exist_ok=True)
        member.write_text(source, encoding="utf-8")


def test_unqualified_structural_file_cannot_replace_canonical_test(
    tmp_path: Path,
) -> None:
    _fixture(tmp_path)
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        packet = cm.tasks.evidence(_TASK, limit=8, per_role=3, token_budget=1200)
        action = cm.tasks.action_map(_TASK, limit=8, per_role=3)
    assert packet["ownership"]["owner"] is None
    assert packet["ownership"]["proof_scope_complete"] is False
    assert assert_object(packet["ownership"]["candidate"])["path"] == "shop/pricing.py"
    assert action["owner_basis"] == "structural-owner"
    assert (
        assert_object(action["ownership_resolution"])["authority_admissible"] is False
    )

    relevance = packet["verification"]["relevance"]
    assert relevance["selection_reason"] == "canonical-verification-without-edit-owner"
    assert relevance["selection_changed"] is False
    assert relevance.get("negative_evidence_admissible") is False
    assert (
        assert_object(relevance["selected"])["path"] == "tests/test_checkout_amount.py"
    )
    assert assert_object(relevance["selected"])["reference_symbols"] == []
    plan = assert_object(packet["verification"]["plan"])
    assert plan["available"] is True
    assert plan["path"] == "tests/test_checkout_amount.py"
    assert plan["scope"] != "test-node"
    assert any(
        row["path"] == "tests/test_checkout_currency.py"
        and row.get("verification_selection_authority") is False
        for row in assert_records(relevance["candidates"])
    )


def test_qualified_currency_owner_retains_its_direct_verifier(
    tmp_path: Path,
) -> None:
    _fixture(tmp_path)
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        packet = cm.tasks.evidence(
            "Change shop.pricing.currency behavior and verify",
            limit=8,
            per_role=3,
            token_budget=1200,
        )
    assert packet["ownership"]["basis"] == "qualified-symbol"
    assert packet["ownership"]["proof_scope_complete"] is True
    plan = assert_object(packet["verification"]["plan"])
    assert plan["available"] is True
    assert plan["path"] == "tests/test_checkout_currency.py"
    assert plan["scope"] == "test-node"
    assert plan["test_symbol"] == "test_currency"


def test_unqualified_structural_file_cannot_narrow_to_a_wrong_node(
    tmp_path: Path,
) -> None:
    _fixture(tmp_path)
    (tmp_path / "tests/test_checkout_amount.py").unlink()
    (tmp_path / "tests/test_checkout_currency.py").unlink()
    (tmp_path / "tests/test_checkout.py").write_text(
        "from shop.checkout import calculate_amount, currency\n\n"
        "def test_currency():\n    assert currency() == 'SEK'\n\n"
        "def test_shipping_is_included():\n"
        "    assert calculate_amount(10, 3) == 13\n",
        encoding="utf-8",
    )
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        packet = cm.tasks.evidence(_TASK, limit=8, per_role=3, token_budget=1200)
    assert packet["ownership"]["owner"] is None
    relevance = packet["verification"]["relevance"]
    selected = assert_object(relevance["selected"])
    assert selected["path"] == "tests/test_checkout.py"
    assert selected["test_symbol"] is None
    assert selected["verification_selection_authority"] is False
    assert selected["edit_relationship"] == "unestablished"
    plan = assert_object(packet["verification"]["plan"])
    assert plan["available"] is True
    assert plan["scope"] == "test-file"
    focused = assert_object(
        assert_object(task_first_look(packet)["verification_relevance"])["selected"]
    )
    assert focused["edit_relationship"] == "unestablished"
    assert focused["verification_selection_authority"] is False
    assert focused["negative_evidence_admissible"] is False
    assert assert_object(focused["reference_symbols"])["shown"] == ["currency"]
    assert "test_symbol" not in focused
    # The observed currency reference is still useful as a navigation fact.
    assert any(
        row["path"] == "tests/test_checkout.py"
        and "currency" in assert_array(row.get("reference_symbols", []))
        for row in assert_records(relevance["candidates"])
    )
