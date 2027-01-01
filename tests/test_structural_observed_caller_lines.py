"""Grouped callers retain the observed line locators, not invocation counts."""

from __future__ import annotations

from typing import TYPE_CHECKING

from contract_assertions import assert_array, assert_object, assert_records

from hashmarks import CodeMap
from hashmarks.codemap.structural_caller_preview import ObservedCallerRows

if TYPE_CHECKING:
    from pathlib import Path


def _write(root: Path, path: str, text: str) -> None:
    member = root / path
    member.parent.mkdir(parents=True, exist_ok=True)
    member.write_text(text)


def test_same_caller_multiple_lines_preserved_across_native_modes(
    tmp_path: Path,
) -> None:
    _write(tmp_path, "core.py", "def render(x): return x\n")
    _write(
        tmp_path,
        "view.py",
        "from core import render as draw\ndef show():\n    a = draw(1)\n    b = draw(2) + draw(3)\n    return draw(a + b)\n",
    )
    with CodeMap(tmp_path) as cm:
        full = cm.structure.locality("core.py::render", max_depth=0)
        dependents = cm.structure.locality("core.py::render", result_mode="dependents")
        member = cm.structure.locality("core.py::render", result_mode="member-brief")
        by_name = cm.context.find_member_brief("render", limit=20)
    rows = assert_records(assert_records(full["nodes"])[0]["exact_callers"])
    assert len(rows) == 1
    row = rows[0]
    assert row["path"] == "view.py" and row["source"] == "show"
    assert row["observed_call_lines"] == [3, 4, 5]
    assert row["observed_call_line_count"] == 3  # four calls, three distinct lines
    assert row["omitted_call_lines"] == 0
    assert "observed_call_count" not in row
    for p in (member, assert_object(by_name["member_brief"])):
        assert assert_object(p["exact_callers"])["shown"] == rows
    displayed = assert_records(assert_object(dependents["exact_callers"])["shown"])
    assert [
        {k: v for k, v in r.items() if k != "line_context"} for r in displayed
    ] == rows
    assert "line_context" not in rows[0]


def test_caller_line_list_is_bounded_and_preserves_legacy_representative() -> None:
    rows = ObservedCallerRows()
    for line in range(1, 21):
        rows.add(
            {
                "path": "view.py",
                "source": "show",
                "line": line,
                "confidence": "static-name",
            }
        )
    rows.add(
        {"path": "view.py", "source": "show", "line": 20, "confidence": "static-name"}
    )
    (row,) = rows.result()
    assert row["line"] == 20
    assert row["observed_call_lines"] == [1, 2, 3, 4, 5, 6, 7, 20]
    assert row["observed_call_line_count"] == 20
    assert row["omitted_call_lines"] == 12


def test_caller_line_locator_does_not_promote_unresolved_rebinding(
    tmp_path: Path,
) -> None:
    _write(tmp_path, "core.py", "def render(x): return x\n")
    _write(
        tmp_path,
        "view.py",
        "from core import render as draw\ndef show():\n    a = draw(1)\n    draw = other\n    return draw(2)\n",
    )
    with CodeMap(tmp_path) as cm:
        packet = cm.structure.locality("core.py::render", result_mode="dependents")
    exact = assert_records(assert_object(packet["exact_callers"])["shown"])
    unresolved = assert_records(
        assert_object(packet["unresolved_caller_candidates"])["shown"]
    )
    assert all(r["line"] != 5 for r in exact)
    assert all(5 not in assert_array(r.get("observed_call_lines", [])) for r in exact)
    assert all("observed_call_lines" not in r for r in unresolved)
    assert packet["negative_evidence_admissible"] is False


def test_dependents_context_reuses_admitted_external_member_and_bounds_lines(
    tmp_path: Path,
) -> None:
    from unittest.mock import patch

    _write(tmp_path, "core.py", "def render(x): return x\n")
    _write(
        tmp_path,
        "view.py",
        "from core import render as draw\ndef show():\n"
        + "".join(f"    draw({i})\n" for i in range(6)),
    )
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        with patch.object(cm.source, "member", wraps=cm.source.member) as reads:
            result = cm.structure.locality(
                "core.py::render", result_mode="dependents-context"
            )
        byte_reads = [
            c
            for c in reads.call_args_list
            if c.args == ("view.py",) and c.kwargs.get("include_bytes")
        ]
        assert len(byte_reads) == 1
        canonical = cm.source.observe(
            "view.py", lines=[3, 4, 5, 6], anchor_context_lines=1
        )
    group = assert_object(result["exact_callers"])
    context = assert_object(group["external_line_context"])
    assert context["observed_external_caller_rows"] == 1
    assert context["negative_evidence_admissible"] is False
    (row,) = assert_records(group["shown"])
    entry = assert_object(row["line_context"])
    assert row["path"] == "view.py" and row["source"] == "show"
    assert row["observed_call_line_count"] == 6 and entry["omitted_line_count"] == 2
    assert (
        entry["member_revision"]
        == assert_object(canonical["member"])["member_revision"]
    )
    expected = [
        next(
            row
            for row in assert_records(anchor["context_excerpt"])
            if row["role"] == "anchor"
        )
        for anchor in assert_records(canonical["line_anchors"])
    ]
    assert [(r["line"], r["text"]) for r in assert_records(entry["lines"])] == [
        (r["line"], r["text"]) for r in expected
    ]


def test_external_line_context_is_not_added_to_source_test_focus(
    tmp_path: Path,
) -> None:
    _write(tmp_path, "core.py", "def render(x): return x\n")
    _write(
        tmp_path,
        "view.py",
        "from core import render as draw\ndef show(): return draw(1)\n",
    )
    with CodeMap(tmp_path) as cm:
        member = cm.structure.locality("core.py::render", result_mode="member-brief")
        focus = cm.structure.locality("core.py::render", result_mode="source-tests")
    assert "external_line_context" not in assert_object(member["exact_callers"])
    assert focus["source_evidence_identity"] == member["source_evidence_identity"]


def test_external_line_context_truncation_not_full_call(tmp_path: Path) -> None:
    _write(tmp_path, "core.py", "def render(x): return x\n")
    _write(
        tmp_path,
        "view.py",
        "from core import render as draw\ndef show():\n    draw('"
        + "x" * 500
        + "')\n    return draw(2)\n",
    )
    with CodeMap(tmp_path) as cm:
        packet = cm.structure.locality(
            "core.py::render", result_mode="dependents-context"
        )
    context = assert_object(
        assert_object(packet["exact_callers"])["external_line_context"]
    )
    (row,) = assert_records(assert_object(packet["exact_callers"])["shown"])
    entry = assert_object(row["line_context"])
    line = assert_records(entry["lines"])[0]
    assert line["truncated_right"] is True
    assert context["negative_evidence_admissible"] is False


def test_external_line_budget_reserves_space_for_another_observed_file(
    tmp_path: Path,
) -> None:
    _write(tmp_path, "core.py", "def render(x): return x\n")
    for path in ("a.py", "b.py"):
        _write(
            tmp_path,
            path,
            "from core import render as draw\ndef show():\n"
            + "".join(f"    draw({i})\n" for i in range(6)),
        )
    with CodeMap(tmp_path) as cm:
        result = cm.structure.locality(
            "core.py::render", result_mode="dependents-context"
        )
    context = assert_object(
        assert_object(result["exact_callers"])["external_line_context"]
    )
    rows = assert_records(assert_object(result["exact_callers"])["shown"])
    assert [row["path"] for row in rows] == ["a.py", "b.py"]
    entries = [assert_object(row["line_context"]) for row in rows]
    assert [len(assert_records(entry["lines"])) for entry in entries] == [3, 1]
    assert [entry["omitted_line_count"] for entry in entries] == [3, 5]
    assert context["unshown_caller_rows"] == 0


def test_single_line_caller_keeps_small_preview_without_source_context(
    tmp_path: Path,
) -> None:
    _write(tmp_path, "core.py", "def render(x): return x\n")
    _write(
        tmp_path,
        "view.py",
        "from core import render as draw\ndef show(): return draw(1)\n",
    )
    with CodeMap(tmp_path) as cm:
        p = cm.structure.locality("core.py::render", result_mode="dependents")
    group = assert_object(p["exact_callers"])
    assert "external_line_context" not in group
    assert "observed_call_lines" not in assert_records(group["shown"])[0]
