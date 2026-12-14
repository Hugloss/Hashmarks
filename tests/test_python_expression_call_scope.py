"""Expression-local receivers cannot establish a repository call or its reverse."""

from pathlib import Path

import pytest
from contract_assertions import assert_object, assert_records

from hashmarks import CodeMap
from hashmarks.codemap.python_exports import python_expression_call_scope
from hashmarks.python_ast_cache import read_python_ast

_TARGET = "provider.py::Reader.fetch"


def _write_calls(root: Path, expression: str) -> None:
    (root / "provider.py").write_text(
        "class Reader:\n    @staticmethod\n    def fetch(): return []\n"
    )
    (root / "consumer.py").write_text(
        f"from provider import Reader\ndef use(rows):\n    return {expression}\n"
    )


def _reverse(cm: CodeMap, target: str = _TARGET) -> dict[str, object]:
    packet = cm.structure.locality(target, max_depth=0)
    return assert_records(packet["nodes"])[0]


@pytest.mark.parametrize(
    "expression",
    [
        "[Reader.fetch() for Reader in rows]",
        "[(Reader.fetch(), Reader.fetch()) for Reader in rows]",
        "{Reader.fetch() for _, Reader in rows}",
        "{Reader.fetch(): value for Reader, value in rows}",
        "(Reader for Reader in rows if Reader.fetch())",
        "[item for Reader in rows for item in Reader.fetch()]",
        "lambda Reader: Reader.fetch()",
        "lambda *, Reader: Reader.fetch()",
        "[lambda: Reader.fetch() for Reader in rows]",
        "lambda Reader: [row for row in Reader.fetch()]",
        "lambda Reader: (lambda x=Reader.fetch(): x)",
    ],
)
def test_expression_local_receiver_keeps_namesakes_without_ambiguity(
    tmp_path: Path, expression: str
) -> None:
    _write_calls(tmp_path, expression)
    (tmp_path / "other.py").write_text("def fetch(): return []\n")
    with CodeMap(tmp_path) as cm:
        packet = cm.structure.locality("consumer.py::use", max_depth=1)
        for target in (_TARGET, "other.py::fetch"):
            reverse = _reverse(cm, target)
            assert reverse["exact_callers"] == []
            assert reverse["unresolved_caller_candidates"] == []
    assert packet["unresolved_calls"] == []
    assert [row["symbol_id"] for row in assert_records(packet["nodes"])] == [
        "consumer.py::use"
    ]
    external = assert_records(packet["external_or_unindexed_calls"])
    assert len(external) == expression.count("Reader.fetch()")
    for edge in external:
        assert edge["target_text"] == "Reader.fetch"
        assert edge["resolved_symbol_id"] is None
        assert edge["candidate_symbol_ids"] == ["other.py::fetch", _TARGET]
        assert assert_object(edge["candidate_search"])["completeness"] == "complete"


@pytest.mark.parametrize(
    "expression",
    [
        "[Reader.fetch() for Reader in\n        Reader.fetch()]",
        "(lambda Reader=Reader.fetch():\n        Reader.fetch())",
    ],
)
def test_first_iterable_and_lambda_default_keep_the_outer_import(
    tmp_path: Path, expression: str
) -> None:
    _write_calls(tmp_path, expression)
    with CodeMap(tmp_path) as cm:
        packet = cm.structure.locality("consumer.py::use", max_depth=1)
        reverse = _reverse(cm)
    (caller,) = assert_records(reverse["exact_callers"])
    assert caller["source"] == "use"
    assert reverse["unresolved_caller_candidates"] == []
    assert packet["unresolved_calls"] == []
    (local,) = assert_records(packet["external_or_unindexed_calls"])
    assert local["resolved_symbol_id"] is None
    assert local["line"] != caller["line"]
    assert {
        row["line"]: row["resolved_symbol_id"]
        for row in assert_records(packet["edges"])
    } == {caller["line"]: _TARGET, local["line"]: None}


@pytest.mark.parametrize(
    "expression",
    [
        "[Reader.fetch() for Reader in Reader.fetch()]",
        "lambda Reader=Reader.fetch(): Reader.fetch()",
    ],
)
def test_same_line_outer_and_local_receivers_remain_uncertain(
    tmp_path: Path, expression: str
) -> None:
    _write_calls(tmp_path, expression)
    with CodeMap(tmp_path) as cm:
        packet = cm.structure.locality("consumer.py::use", max_depth=1)
        reverse = _reverse(cm)
    assert packet["external_or_unindexed_calls"] == []
    calls = assert_records(packet["unresolved_calls"])
    assert calls and all(row["candidate_symbol_ids"] == [_TARGET] for row in calls)
    assert reverse["exact_callers"] == []
    assert {
        row["source"] for row in assert_records(reverse["unresolved_caller_candidates"])
    } == {"use"}


def test_truncated_receiver_candidate_search_preserves_uncertainty(
    tmp_path: Path,
) -> None:
    _write_calls(tmp_path, "[Reader.fetch() for Reader in rows]")
    (tmp_path / "other.py").write_text(
        "".join(f"class C{i}:\n    def fetch(self): pass\n" for i in range(65))
    )
    with CodeMap(tmp_path) as cm:
        packet = cm.structure.locality("consumer.py::use", max_depth=1)
        reverse = _reverse(cm)
    assert packet["external_or_unindexed_calls"] == []
    (edge,) = assert_records(packet["unresolved_calls"])
    assert assert_object(edge["candidate_search"])["truncation"] == "truncated"
    assert reverse["exact_callers"] == []
    (caller,) = assert_records(reverse["unresolved_caller_candidates"])
    assert caller["source"] == "use"
    assert assert_object(caller["candidate_search"])["truncation"] == "truncated"


def test_plain_expression_local_call_keeps_existing_unresolved_evidence(
    tmp_path: Path,
) -> None:
    (tmp_path / "consumer.py").write_text(
        "def build(): return []\ndef use(rows): return [build() for build in rows]\n"
    )
    with CodeMap(tmp_path) as cm:
        packet = cm.structure.locality("consumer.py::use", max_depth=1)
        reverse = _reverse(cm, "consumer.py::build")
    (edge,) = assert_records(packet["unresolved_calls"])
    assert edge["candidate_symbol_ids"] == ["consumer.py::build"]
    assert edge["resolved_symbol_id"] is None
    assert reverse["exact_callers"] == []
    (caller,) = assert_records(reverse["unresolved_caller_candidates"])
    assert caller["source"] == "use"


def test_unknown_source_and_self_named_headers_cannot_prove_an_expression_local(
    tmp_path: Path,
) -> None:
    path = tmp_path / "consumer.py"
    path.write_text(
        "@Reader.fetch()\n"
        "def Reader(): pass\n"
        "def use(rows): return Reader.fetch()\n"
        "def use(rows): return [Reader.fetch() for Reader in rows]\n"
    )
    snapshot = read_python_ast(path)
    assert python_expression_call_scope(snapshot, "", "Reader", 1) == "uncertain"
    assert python_expression_call_scope(snapshot, "missing", "Reader", 4) == "uncertain"
    assert python_expression_call_scope(snapshot, "use", "Reader", 4) == "uncertain"
    assert python_expression_call_scope(snapshot, "use@L4", "Reader", 4) == "local"


@pytest.mark.parametrize(
    "expression",
    [
        "lambda: ((Reader := rows[0]), Reader.fetch())",
        "lambda: (Reader.fetch(), (Reader := rows[0]))",
    ],
)
def test_lambda_assignment_shadows_outer_import_without_proving_a_parameter(
    tmp_path: Path, expression: str
) -> None:
    _write_calls(tmp_path, expression)
    with CodeMap(tmp_path) as cm:
        packet = cm.structure.locality("consumer.py::use", max_depth=1)
        reverse = _reverse(cm)
    (edge,) = assert_records(packet["unresolved_calls"])
    assert edge["candidate_symbol_ids"] == [_TARGET]
    assert edge["resolved_symbol_id"] is None
    assert reverse["exact_callers"] == []
