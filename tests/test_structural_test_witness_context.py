"""One exact physical line witness from already admitted oversized test bytes."""

from __future__ import annotations

from contract_assertions import assert_object, assert_records

from hashmarks.codemap.source_line_correspondence import source_line_anchors
from hashmarks.codemap.structural_test_witness_context import (
    attach_test_witness_context,
)


def _definition(line: int, first: int, last: int) -> dict[str, object]:
    return {
        "witness_line": line,
        "lines": [first, last],
        "content_omitted": "source-token-bound",
        "content_complete": False,
    }


def test_witness_context_uses_canonical_physical_anchor_and_clips_to_declaration() -> (
    None
):
    raw = b"def unrelated():\r\n    pass\r\ndef test_total():\r\n    assert total(2) == 3\r\nother = 1\r\n"
    member = {"path": "tests/test_core.py", "member_revision": "revision"}
    definition = _definition(4, 3, 4)
    attach_test_witness_context(raw, member, definition)
    context = assert_object(definition["witness_excerpt"])
    canonical, coverage = source_line_anchors(raw, requested=[4], member=member)
    assert coverage == "complete"
    assert context["line_anchor"] == canonical[0]
    rows = assert_records(context["context_excerpt"])
    assert [row["line"] for row in rows] == [3, 4]
    assert rows[-1]["text"] == "    assert total(2) == 3"
    assert definition["content_complete"] is False
    assert context["execution_authority"] is False


def test_witness_context_refuses_incompatible_or_unsupported_lines() -> None:
    member = {"path": "tests/test_core.py", "member_revision": "revision"}
    for raw, reason in (
        (
            b"def test_total():\r    assert total(2) == 3\r",
            "incompatible-witness-line-basis",
        ),
        (b"def test_total():\n    assert total(\xff)\n", "invalid-utf8"),
        (b"def test_total():\n  \x00\n", "null-byte-text"),
        (b"def test_total():\n  \n", "line-unavailable-or-blank"),
    ):
        definition = _definition(2, 1, 2)
        attach_test_witness_context(raw, member, definition)
        context = assert_object(definition["witness_excerpt"])
        assert context["state"] == "unavailable"
        assert context["reason"] == reason
        assert "context_excerpt" not in context


def test_witness_context_truncation_cannot_claim_complete_source() -> None:
    raw = b"def test_total():\n    " + b"a" * 400 + b" + total(2)\n"
    member = {"path": "tests/test_core.py", "member_revision": "revision"}
    definition = _definition(2, 1, 2)
    attach_test_witness_context(raw, member, definition)
    context = assert_object(definition["witness_excerpt"])
    rows = assert_records(context["context_excerpt"])
    assert rows[-1]["truncated_right"] is True
    assert "total(2)" not in str(rows[-1]["text"])
    assert context["negative_evidence_admissible"] is False
    assert definition["content_complete"] is False
    from hashmarks.codemap.structural_source_tests import _focused_witness_excerpt

    focused = _focused_witness_excerpt(context)
    assert focused["exact_line_receipt_omitted"] is True
    assert assert_records(focused["context_excerpt"])[-1]["truncated_right"] is True
    assert (
        focused["matching_physical_lines"]
        == assert_object(context["line_anchor"])["matching_physical_lines"]
    )
    complete: dict[str, object] = {"content_complete": True}
    attach_test_witness_context(raw, member, complete)
    assert "witness_excerpt" not in complete
