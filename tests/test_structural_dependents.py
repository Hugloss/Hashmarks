"""One incoming-evidence response is useful without claiming all references."""

from pathlib import Path

import pytest
from contract_assertions import assert_object, assert_records

from hashmarks import CodeMap


def _write(root: Path, path: str, source: str) -> None:
    target = root / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(source, encoding="utf-8")


def _fixture(root: Path) -> None:
    _write(root, "pricing.py", "def price(x):\n    return x + 1\n")
    _write(
        root,
        "decoy.py",
        "def price(x):\n    return x - 1\ndef use(): return price(1)\n",
    )
    _write(
        root,
        "usage.py",
        "from pricing import price as adjust\nimport pricing\n"
        "def direct(xs): return adjust(xs[0])\n"
        "def callback(xs): return list(map(adjust, xs))\n"
        'def dynamic(xs): return getattr(pricing, "price")(xs[0])\n'
        'def same_line(xs): return adjust(xs[0]), "price"\n',
    )
    _write(root, "tests/test_usage.py", "from usage import callback\n")


def test_dependents_qualifies_calls_but_not_callback_or_string_mentions(
    tmp_path: Path,
) -> None:
    _fixture(tmp_path)
    with CodeMap(tmp_path) as cm:
        packet = cm.structure.locality("pricing.py::price", result_mode="dependents")
        full = cm.structure.locality("pricing.py::price")
    assert packet["schema"] == "hashmarks.structural-dependents.v1"
    assert packet["negative_evidence_admissible"] is False
    nodes = assert_records(full["nodes"])
    caller_rows = assert_records(assert_object(packet["exact_callers"])["shown"])
    assert caller_rows == nodes[0]["exact_callers"]
    assert {row["source"] for row in caller_rows} == {"direct", "same_line"}
    assert all(row["path"] == "usage.py" for row in caller_rows)
    mentions = assert_object(packet["possible_references"])
    shown = assert_records(mentions["shown"])
    # An aliased callback and a literal getter remain observable independently
    # without becoming calls or proving the runtime value of their names.
    assert any(
        row["line"] == 4 and row.get("import_spelling") == "adjust" for row in shown
    )
    assert any(row["line"] == 5 and row["kind"] == "string-literal" for row in shown)
    assert isinstance(mentions["omitted"], int) and mentions["omitted"] > 0
    tests = assert_records(assert_object(packet["related_tests"])["shown"])
    assert tests == [{"path": "tests/test_usage.py", "basis": ["file-impact"]}]
    assert (
        packet["indexed_call_candidate_bound_complete"]
        == nodes[0]["caller_reference_bound_complete"]
    )


def test_same_line_string_is_not_discarded_as_confirmed_call(tmp_path: Path) -> None:
    _write(tmp_path, "pricing.py", "def price(x): return x\n")
    _write(
        tmp_path,
        "use.py",
        'from pricing import price as adjust\ndef f(): return adjust(1), "price"\n',
    )
    with CodeMap(tmp_path) as cm:
        packet = cm.structure.locality("pricing.py::price", result_mode="dependents")
    shown = assert_records(assert_object(packet["possible_references"])["shown"])
    assert any(
        row["path"] == "use.py"
        and row["line"] == 2
        and row["kind"] == "string-literal"
        and row["location_relation"] == "shares-confirmed-call-line"
        for row in shown
    )


def test_literal_scope_is_bounded_and_no_negative_claim(tmp_path: Path) -> None:
    _write(tmp_path, "pricing.py", "def price(x): return x\n")
    for idx in range(20):
        _write(tmp_path, f"note{idx:02d}.txt", "price\n" * 100)
    with CodeMap(tmp_path) as cm:
        packet = cm.structure.locality(
            "pricing.py::price", result_mode="dependents", ref_limit_per_symbol=1
        )
    mentions = assert_object(packet["possible_references"])
    assert mentions["candidate_bound_reached"] is True
    assert (
        isinstance(mentions["candidate_path_count"], int)
        and mentions["candidate_path_count"] <= 12
    )
    assert (
        isinstance(mentions["source_occurrences_not_examined"], int)
        and mentions["source_occurrences_not_examined"] > 0
    )
    assert packet["negative_evidence_admissible"] is False
    assert len(assert_records(mentions["shown"])) <= 4


def test_alias_reroute_drops_unrelated_import_spelling(tmp_path: Path) -> None:
    _fixture(tmp_path)
    with CodeMap(tmp_path) as cm:
        before = cm.structure.locality("pricing.py::price", result_mode="dependents")
        use = tmp_path / "usage.py"
        use.write_text(
            use.read_text().replace("from pricing import", "from decoy import")
        )
        after = cm.structure.locality("pricing.py::price", result_mode="dependents")
    assert before["evidence_identity"] != after["evidence_identity"]
    assert not assert_records(assert_object(after["exact_callers"])["shown"])
    shown = assert_records(assert_object(after["possible_references"])["shown"])
    assert not any(row.get("import_spelling") == "adjust" for row in shown)
    assert any(row["kind"] == "string-literal" and row["line"] == 5 for row in shown)


def test_dependents_rejects_unknown_mode_and_does_not_change_default(
    tmp_path: Path,
) -> None:
    _fixture(tmp_path)
    with CodeMap(tmp_path) as cm:
        with pytest.raises(ValueError, match="result_mode"):
            cm.structure.locality("pricing.py::price", result_mode="unknown")
        assert (
            cm.structure.locality("pricing.py::price")["schema"]
            == "hashmarks.structural-locality.v1"
        )


def test_denied_or_outline_only_members_do_not_leak_mentions(tmp_path: Path) -> None:
    _write(tmp_path, "pricing.py", "def price(x): return x\n")
    for path in ("protected.py", "outline.py"):
        _write(tmp_path, path, 'def secret(): return "price"\n')
    _write(
        tmp_path,
        ".hashmarks-context.toml",
        '[[rule]]\npattern="protected.py"\nvisibility="deny"\n[[rule]]\npattern="outline.py"\nvisibility="outline"\n',
    )
    with CodeMap(tmp_path) as cm:
        packet = cm.structure.locality("pricing.py::price", result_mode="dependents")
    shown = assert_records(assert_object(packet["possible_references"])["shown"])
    assert not any(row["path"] in ("protected.py", "outline.py") for row in shown)
    assert packet["negative_evidence_admissible"] is False


def test_too_short_name_is_not_negative_evidence(tmp_path: Path) -> None:
    _write(tmp_path, "pricing.py", "def f(x): return x\n")
    with CodeMap(tmp_path) as cm:
        packet = cm.structure.locality("pricing.py::f", result_mode="dependents")
    assert (
        assert_object(packet["possible_references"])["scope"]
        == "unsupported-name-nomination"
    )
    assert packet["negative_evidence_admissible"] is False
