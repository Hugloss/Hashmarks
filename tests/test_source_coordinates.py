from __future__ import annotations

import pytest

from hashmarks.codemap.source_coordinates import validated_position, validated_range


def test_valid_position_and_range_round_trip() -> None:
    assert validated_position({"line": 0, "character": 3}) == {
        "line": 0,
        "character": 3,
    }
    assert validated_range(
        {"start": {"line": 1, "character": 0}, "end": {"line": 1, "character": 5}}
    ) == {
        "start": {"line": 1, "character": 0},
        "end": {"line": 1, "character": 5},
    }


@pytest.mark.parametrize(
    "value",
    [
        {},
        {"line": 1},
        {"line": 1, "character": 0, "extra": 1},
        {"line": -1, "character": 0},
        {"line": True, "character": 0},
        {"line": 1.0, "character": 0},
        "1:0",
        None,
    ],
)
def test_malformed_positions_are_rejected(value: object) -> None:
    with pytest.raises(ValueError, match="relationship position"):
        validated_position(value)


@pytest.mark.parametrize(
    "value",
    [
        {},
        {"start": {"line": 0, "character": 0}},
        {"start": {"line": 2, "character": 0}, "end": {"line": 1, "character": 0}},
        {"start": {"line": 1, "character": 5}, "end": {"line": 1, "character": 4}},
        {
            "start": {"line": 0, "character": 0},
            "end": {"line": 0, "character": 0},
            "x": 1,
        },
    ],
)
def test_malformed_or_reversed_ranges_are_rejected(value: object) -> None:
    with pytest.raises(ValueError, match="relationship range"):
        validated_range(value)


@pytest.mark.parametrize(
    ("raw", "parsed", "fallback"),
    [
        (b"", 0, 0),
        (b"\r", 1, 1),
        (b"\n", 1, 1),
        (b"\r\n", 1, 1),
        (b"one\rtwo\r", 2, 1),
        (b"one\rtwo\nthree\r\n", 3, 2),
        ("λ\r\n漢\rπ".encode(), 3, 2),
    ],
)
def test_indexed_rows_retain_their_parser_line_basis(
    raw: bytes, parsed: int, fallback: int
) -> None:
    from hashmarks.codemap.source_coordinates import (
        indexed_line_count,
        indexed_python_line_basis,
    )

    for error, expected in ((None, parsed), ("unparsed", fallback)):
        basis = indexed_python_line_basis({"language": "python", "parse_error": error})
        assert basis is not None
        assert indexed_line_count(raw, line_basis=basis) == expected
    assert indexed_python_line_basis(None) is None
    assert indexed_python_line_basis({"language": "java"}) is None


def test_binding_and_coordinate_reads_do_not_load_source_orchestration() -> None:
    import subprocess
    import sys

    subprocess.run(
        [
            sys.executable,
            "-c",
            "import sys; from hashmarks.codemap import repository_evidence_bindings as b, source_coordinates as c; "
            "assert b.indexed_line_count is c.indexed_line_count; "
            "assert b.indexed_python_line_basis is c.indexed_python_line_basis; "
            "assert 'hashmarks.codemap.repository_source' not in sys.modules",
        ],
        check=True,
    )
