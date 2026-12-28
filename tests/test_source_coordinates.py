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
