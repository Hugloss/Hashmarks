from __future__ import annotations

import ast

import pytest

from hashmarks.codemap.asset_reference_syntax import asset_references
from hashmarks.codemap.verification_defaults import VERIFICATION_RELEVANCE_DEFAULTS

_READER = "pkg/reader.py"
_TARGET = "pkg/table.bin"
_PATH = "P(__file__).with_name('table.bin')"
_IMPORT = "from pathlib import Path as P\n"


@pytest.mark.parametrize(
    "statement",
    [
        "location = " + _PATH,
        "location: P = " + _PATH,
        "def locate(): return " + _PATH,
        "def load(): return native_reader(" + _PATH + ")",
        "def load(): return native_reader('λ', settings=" + _PATH + ")",
    ],
)
def test_complete_asset_path_value_has_its_own_byte_span(statement: str) -> None:
    rows, _ = asset_references(
        _IMPORT + statement, _READER, _TARGET, python_import_qualified=True
    )
    (row,) = rows
    start = len(statement.split(_PATH)[0].encode("utf-8"))
    assert row == {
        "source_path": _TARGET,
        "line": 2,
        "end_line": 2,
        "start_byte_column": start,
        "end_byte_column": start + len(_PATH),
        "relation_kind": "python-module-relative-path",
        "qualification": "syntax-qualified",
    }


def test_path_constant_declaration_argument_and_read_stay_separate() -> None:
    source = (
        _IMPORT
        + f"RESOURCE = {_PATH}\n"
        + "def inspect():\n"
        + "    native_reader(RESOURCE)\n"
        + "    return P(RESOURCE).read_bytes()\n"
    )
    rows, _ = asset_references(source, _READER, _TARGET, python_import_qualified=True)
    assert [(row["line"], row["relation_kind"]) for row in rows] == [
        (5, "python-literal-file-read"),
        (2, "python-module-relative-path"),
        (4, "python-module-relative-path"),
    ]


@pytest.mark.parametrize(
    ("statement", "reader", "qualified"),
    [
        ("location = " + _PATH, "other/reader.py", True),
        ("def consume(P): return sink(" + _PATH + ")", _READER, True),
        ("location = P(__file__).with_name(dynamic)", _READER, True),
        ("location = " + _PATH, _READER, False),
        (
            "def consume():\n    if condition:\n        sink(" + _PATH + ")",
            _READER,
            True,
        ),
    ],
)
def test_unqualified_paths_cannot_gain_structural_asset_evidence(
    statement: str, reader: str, qualified: bool
) -> None:
    rows, _ = asset_references(
        _IMPORT + statement, reader, _TARGET, python_import_qualified=qualified
    )
    assert all(row["qualification"] == "literal-only" for row in rows)


def test_asset_path_bound_retains_overflow_and_does_not_hide_a_proven_read() -> None:
    bound = VERIFICATION_RELEVANCE_DEFAULTS.literal_file_read_sites
    source = (
        _IMPORT + f"sink({_PATH})\n" * (bound + 4) + f"value = {_PATH}.read_bytes()\n"
    )
    rows, _ = asset_references(source, _READER, _TARGET, python_import_qualified=True)
    assert len(rows) == bound + 1
    assert rows[0]["relation_kind"] == "python-literal-file-read"
    assert all(
        row["relation_kind"] == "python-module-relative-path" for row in rows[1:]
    )


@pytest.mark.parametrize(
    "statement",
    [
        "paths = [other, " + _PATH + "]",
        "paths: tuple = (other, " + _PATH + ")",
        "paths += [other, " + _PATH + "]",
        "paths += (other, " + _PATH + ")",
    ],
)
def test_literal_collection_records_the_qualified_element_only(statement: str) -> None:
    source = _IMPORT + "paths = []\n" + statement + "\n"
    rows, _ = asset_references(source, _READER, _TARGET, python_import_qualified=True)
    (row,) = rows
    start = len(statement.split(_PATH)[0].encode("utf-8"))
    assert row == {
        "source_path": _TARGET,
        "line": 3,
        "end_line": 3,
        "start_byte_column": start,
        "end_byte_column": start + len(_PATH),
        "relation_kind": "python-module-relative-path",
        "qualification": "syntax-qualified",
    }


def test_overbound_collection_does_not_establish_a_structural_reference() -> None:
    limit = VERIFICATION_RELEVANCE_DEFAULTS.literal_file_read_sites
    source = _IMPORT + f"paths = [{_PATH}, " + ", ".join(["other"] * limit) + "]\n"
    rows, _ = asset_references(source, _READER, _TARGET, python_import_qualified=True)
    assert [row["qualification"] for row in rows] == ["literal-only"]


@pytest.mark.skipif(
    not hasattr(ast, "type_param"), reason="PEP 695 requires Python 3.12"
)
@pytest.mark.parametrize("param", ["P", "**P", "*P"])
def test_type_parameter_hides_path_constructor_for_declarations_and_reads(
    param: str,
) -> None:
    def relations(parameter: str) -> list[object]:
        source = (
            _IMPORT
            + f"def locate[{parameter}]():\n    emit({_PATH})\n    return {_PATH}.read_bytes()\n"
        )
        rows, _ = asset_references(
            source, _READER, _TARGET, python_import_qualified=True
        )
        return [row["relation_kind"] for row in rows]

    assert relations("T") == ["python-literal-file-read", "python-module-relative-path"]
    assert relations(param) == ["literal-reference", "literal-reference"]


def test_deferred_root_wrapper_keeps_single_confirmed_read_site() -> None:
    source = (
        "def load(): return P(ROOT / 'pkg/table.bin').read_bytes()\n"
        "from pathlib import Path as P\n"
        "ROOT = P(__file__).resolve().parents[1]\n"
    )
    rows, _ = asset_references(source, _READER, _TARGET, python_import_qualified=True)
    assert [row["relation_kind"] for row in rows] == ["python-literal-file-read"]
