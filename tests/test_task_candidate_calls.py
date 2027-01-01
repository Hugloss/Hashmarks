"""One unresolved candidate can expose bounded qualified direct-call locators."""

from __future__ import annotations

import os
from copy import deepcopy
from typing import TYPE_CHECKING

import pytest
from contract_assertions import assert_object, assert_records

from hashmarks import CodeMap
from hashmarks.codemap.task_candidate_call_contract import (
    validate_candidate_call_witnesses,
)
from hashmarks.codemap.task_candidate_calls import candidate_call_witnesses

if TYPE_CHECKING:
    from pathlib import Path


def _fixture(root: Path) -> None:
    for folder in ("retail", "legacy", "tests"):
        (root / folder).mkdir(parents=True)
    (root / "retail/pricing.py").write_text(
        "def amount(quantity, unit_cents):\n    return quantity * unit_cents\n"
    )
    (root / "retail/api.py").write_text(
        "from .pricing import amount as charge\n"
        "def line_total(quantity, unit_cents):\n"
        "    return charge(quantity, unit_cents)\n"
    )
    (root / "legacy/pricing.py").write_text(
        "def amount(quantity, unit_cents):\n    return quantity * unit_cents\n"
    )
    (root / "tests/test_invoice.py").write_text(
        "from retail.api import line_total\n"
        "def test_invoice_total():\n    assert line_total(2, 5) == 10\n"
    )


def _ownership() -> dict[str, object]:
    return {
        "owner": None,
        "candidate_basis": "structural-owner",
        "candidate": {
            "path": "retail/api.py",
            "qualname": "line_total",
            "start_line": 2,
            "end_line": 3,
        },
    }


def _observe(code: CodeMap, ownership: dict[str, object]) -> dict[str, object] | None:
    with code.tasks.reads.session(), code.tasks.imports._observe_call_inputs():
        return candidate_call_witnesses(code.tasks, ownership)


def test_candidate_cross_file_alias_does_not_promote_owner_or_decoy(
    tmp_path: Path,
) -> None:
    root = tmp_path / "repo"
    _fixture(root)
    with CodeMap(root, state_dir=tmp_path / "state") as code:
        code.index.sync()
        owner = _ownership()
        packet = assert_object(_observe(code, owner))
        assert _observe(code, {**owner, "owner": owner["candidate"]}) is None
        assert _observe(code, {**owner, "candidate_basis": "lexical"}) is None
        assert (
            _observe(
                code,
                {
                    **owner,
                    "candidate": {**assert_object(owner["candidate"]), "start_line": 1},
                },
            )
            is None
        )
    rows = assert_records(packet["shown"])
    assert len(rows) == 1
    assert (rows[0]["path"], rows[0]["symbol"], rows[0]["call_line"]) == (
        "retail/pricing.py",
        "amount",
        3,
    )
    assert rows[0]["call_spelling"] == "charge"
    assert packet["observed_qualified_call_rows"] == 1
    assert packet["runtime_binding"] == "unestablished"
    assert (
        packet["ownership_authority"]
        is packet["test_selection_authority"]
        is packet["negative_evidence_admissible"]
        is False
    )
    for key, bad in (
        ("runtime_binding", "confirmed"),
        ("ownership_authority", True),
        ("execution_authority", True),
        ("negative_evidence_admissible", True),
        ("observed_qualified_call_rows", 2),
    ):
        with pytest.raises(RuntimeError, match="candidate call witness"):
            validate_candidate_call_witnesses({**packet, key: bad})
    from hashmarks.evidence_inspection import _brief_candidate_calls

    wide = {
        **packet,
        "shown": [rows[0], {**rows[0], "path": "x" * 1500}],
        "observed_indexed_calls": 2,
        "examined_calls": 2,
        "observed_qualified_call_rows": 2,
    }
    projected = _brief_candidate_calls(wide)
    validate_candidate_call_witnesses(projected)
    assert projected["shown"] == rows
    assert projected["omitted_qualified_call_rows"] == 1

    bad_call = deepcopy(packet)
    assert_records(bad_call["shown"])[0]["path"] = "retail/api.py"
    with pytest.raises(RuntimeError, match="cross-file candidate call scope"):
        validate_candidate_call_witnesses(bad_call)


def test_candidate_call_target_policy_and_restored_mtime_drift(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    _fixture(root)
    path = root / "retail/pricing.py"
    with CodeMap(root, state_dir=tmp_path / "state") as code:
        code.index.sync()
        before = assert_object(_observe(code, _ownership()))
        stat = path.stat()
        path.write_text(
            path.read_text().replace("quantity * unit_cents", "quantity + unit_cents")
        )
        assert path.stat().st_size == stat.st_size
        os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns))
        from hashmarks.codemap.decision_session import DecisionRefreshRequired

        with pytest.raises(DecisionRefreshRequired):
            _observe(code, _ownership())
        code.index.sync()
        after = assert_object(_observe(code, _ownership()))
        assert (
            assert_records(before["shown"])[0]["member_revision"]
            != assert_records(after["shown"])[0]["member_revision"]
        )
    (root / ".hashmarks-context.toml").write_text(
        '[[rule]]\npattern = "retail/pricing.py"\nvisibility = "deny"\n'
    )
    with CodeMap(root, state_dir=tmp_path / "denied-state") as code:
        code.index.sync()
        assert _observe(code, _ownership()) is None


def test_candidate_call_observation_bounds_preserve_omission_counts(
    tmp_path: Path,
) -> None:
    root = tmp_path / "repo"
    _fixture(root)
    (root / "retail/api.py").write_text(
        "from .pricing import amount as charge\n"
        "def line_total(quantity, unit_cents):\n"
        + "".join("    charge(quantity, unit_cents)\n" for _ in range(5))
    )
    owner = _ownership()
    assert_object(owner["candidate"])["end_line"] = 7
    with CodeMap(root, state_dir=tmp_path / "state") as code:
        code.index.sync()
        packet = assert_object(_observe(code, owner))
    assert packet["observed_indexed_calls"] == 5
    assert packet["examined_calls"] == 4
    assert packet["observed_qualified_call_rows"] == 4
    assert packet["omitted_qualified_call_rows"] == 2
    assert len(assert_records(packet["shown"])) == 2


def _invoice_trial_fixture(root: Path) -> None:
    sources = {
        "README.md": "# Invoice examples\nRetail invoices, signed inventory adjustments, and historical refunds are\nseparate. Their same-named pricing routines have distinct callers.\n",
        "legacy/__init__.py": "",
        "legacy/pricing.py": '"""Historic signed purchase and refund line amounts."""\ndef amount(quantity: int, unit_cents: int) -> int:\n    return quantity * unit_cents\n',
        "legacy/refunds.py": "from .pricing import amount as signed_line\ndef refund(quantity: int, unit_cents: int) -> int:\n    return signed_line(-quantity, unit_cents)\n",
        "retail/__init__.py": "",
        "retail/api.py": "from .pricing import amount as calculate_line\ndef line_total(quantity: int, unit_cents: int) -> int:\n    return calculate_line(quantity, unit_cents)\n",
        "retail/batch.py": "from functools import partial\nfrom .pricing import amount as calculate\ndef batch_totals(quantities: list[int], unit_cents: int) -> list[int]:\n    return list(map(partial(calculate, unit_cents=unit_cents), quantities))\n",
        "retail/checkout.py": "from .api import line_total\ndef invoice_total(lines: list[tuple[int, int]]) -> int:\n    return sum(line_total(*line) for line in lines)\n",
        "retail/dispatch.py": 'from . import pricing\ndef quote_named(quantity: int, unit_cents: int) -> int:\n    return getattr(pricing, "amount")(quantity, unit_cents)\n',
        "retail/pricing.py": '"""Price calculation for current retail invoices."""\ndef amount(quantity: int, unit_cents: int) -> int:\n    return quantity * unit_cents\n',
        "retail/reporting.py": 'from .checkout import invoice_total\ndef report_total(lines: list[tuple[int, int]]) -> str:\n    return f"{invoice_total(lines)} cents"\n',
        "tests/test_batch.py": "from retail.batch import batch_totals\ndef test_batch_totals():\n    assert batch_totals([1, 2, 0], 50) == [50, 100, 0]\n",
        "tests/test_checkout.py": "from retail.checkout import invoice_total\ndef test_invoice_total():\n    assert invoice_total([(2, 130), (1, 200)]) == 460\ndef test_empty_invoice():\n    assert invoice_total([]) == 0\n",
        "tests/test_dispatch.py": "from retail.dispatch import quote_named\ndef test_quote_named():\n    assert quote_named(3, 70) == 210\n",
        "tests/test_import_only.py": 'import retail.pricing\ndef test_package_loaded():\n    assert retail.pricing.__name__ == "retail.pricing"\n',
        "tests/test_refunds.py": "from legacy.refunds import refund\ndef test_refund():\n    assert refund(3, 70) == -210\n",
        "tests/test_reporting.py": 'from retail.reporting import report_total\ndef test_report_total():\n    assert report_total([(1, 99)]) == "99 cents"\n',
        "tests/test_warehouse.py": "from warehouse.api import stock_adjustment\ndef test_stock_reduction():\n    assert stock_adjustment(-3, 70) == -210\n",
        "warehouse/__init__.py": "",
        "warehouse/api.py": "from .pricing import amount as adjustment\ndef stock_adjustment(quantity: int, unit_cents: int) -> int:\n    return adjustment(quantity, unit_cents)\n",
        "warehouse/pricing.py": '"""Signed inventory adjustments; negative changes are intentional."""\ndef amount(quantity: int, unit_cents: int) -> int:\n    return quantity * unit_cents\n',
    }
    for rel, content in sources.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)


def test_native_first_response_exposes_exact_cross_file_owner_lead(
    tmp_path: Path,
) -> None:
    from hashmarks.evidence_inspection import task_brief_projection, task_first_look
    from hashmarks.evidence_presentation_response import presentation_response

    root = tmp_path / "repo"
    _invoice_trial_fixture(root)
    task = (
        "retail invoice line quantities must be non-negative; negative retail "
        "quantities raise ValueError quantity must be non-negative; signed inventory "
        "and historical refunds unchanged"
    )
    with CodeMap(root, state_dir=tmp_path / "state") as code:
        full = code.tasks.evidence(task)
        initial = code.tasks.evidence(task, result_mode="initial")
    assert full["ownership"]["owner"] is None
    assert "candidate_call_witnesses" in full["retrieval"]
    group = assert_object(full["retrieval"]["candidate_call_witnesses"])
    rows = assert_records(group["shown"])
    assert assert_object(group["root"])["path"] == "retail/api.py"
    assert (rows[0]["path"], rows[0]["symbol"], rows[0]["call_spelling"]) == (
        "retail/pricing.py",
        "amount",
        "calculate_line",
    )
    projected = task_brief_projection(full)
    brief = assert_object(projected["details"])
    assert brief["candidate_call_witnesses"] == group
    assert "candidate_call_witnesses" not in assert_object(projected["view"])
    assert task_first_look(full)["candidate_call_witnesses"] == group
    assert task_first_look(initial)["candidate_call_witnesses"] == group
    text = str(
        assert_object(
            presentation_response(
                "task_evidence", initial, result_mode="initial", format="text"
            )["presentation"]
        )["text"]
    )
    assert "Owner unresolved" in text
    assert "Qualified cross-file call target:" in text
    assert "retail/pricing.py" in text and "calculate_line" in text
    assert "no edit, runtime, test or absence authority" in text
