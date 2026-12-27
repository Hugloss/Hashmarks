"""Cold parsing can share exact spellings within a member, never its line facts."""

import re
from unittest.mock import patch

import pytest

from hashmarks.codemap import python_ast
from hashmarks.codemap.model import LexicalRecord


def _per_occurrence(source: str) -> tuple[LexicalRecord, ...]:
    records: list[LexicalRecord] = []
    for number, line in enumerate(source.split("\n"), 1):
        terms = {
            term
            for name in re.findall(r"[A-Za-z_][A-Za-z0-9_]{1,}", line)
            for term in python_ast.identifier_terms(name)
        }
        records.extend(LexicalRecord(token=term, line=number) for term in sorted(terms))
    return tuple(records)


@pytest.mark.parametrize(
    "source",
    [
        "",
        "x 12 __ __init__ 1x FastHTTP2Parser\nFastHTTP2Parser _x _x",
        "path_name: repeated-name; path_name\r\n\nPATH_NAME repeated-name\r",
        "Δvalue Café\u2028next ΣHTTPClient HTTPClient\nHTTPClient",
        "PlanResolver planResolver planresolver\nplanresolver\nPlanResolver",
    ],
)
def test_lexical_reuse_preserves_order_and_per_line_deduplication(source: str) -> None:
    assert python_ast.lexical_records(source) == _per_occurrence(source)


def test_reuse_distinguishes_original_spelling_and_ends_with_the_member() -> None:
    source = "PlanResolver PlanResolver\nplanresolver\nPlanResolver"
    expected = _per_occurrence(source)
    with patch.object(
        python_ast, "identifier_terms", wraps=python_ast.identifier_terms
    ) as terms:
        assert python_ast.lexical_records(source) == expected
        assert python_ast.lexical_records(source) == expected
    assert [call.args[0] for call in terms.call_args_list] == [
        "PlanResolver",
        "planresolver",
    ] * 2
    assert LexicalRecord("resolver", 1) in expected
    assert LexicalRecord("resolver", 2) not in expected


def test_excess_and_overlong_identifiers_remain_searchable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(python_ast, "_MAX_RETAINED_SPELLINGS", 1)
    long = "A" * (python_ast._MAX_RETAINED_SPELLING_LENGTH + 1)
    source = f"{long} FirstName SecondName\nSecondName {long} FirstName"
    expected = _per_occurrence(source)
    with patch.object(
        python_ast, "identifier_terms", wraps=python_ast.identifier_terms
    ) as terms:
        assert python_ast.lexical_records(source) == expected
    assert [call.args[0] for call in terms.call_args_list] == [
        long,
        "FirstName",
        "SecondName",
        "SecondName",
        long,
    ]
    assert LexicalRecord(long.lower(), 2) in expected
    assert LexicalRecord("second", 2) in expected


def test_shared_cache_skips_oversized_spellings() -> None:
    cache = python_ast._cached_identifier_terms
    long = "X" * (python_ast._MAX_RETAINED_SPELLING_LENGTH + 1)
    before = cache.cache_info()
    assert python_ast.identifier_terms(long) == (long.lower(),)
    assert cache.cache_info() == before
    python_ast.lexical_records("SharedSpelling")
    hits = cache.cache_info().hits
    assert LexicalRecord("spelling", 2) in python_ast.lexical_records(
        "\nSharedSpelling"
    )
    assert cache.cache_info().hits == hits + 1
