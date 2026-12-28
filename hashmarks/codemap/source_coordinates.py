"""LSP source-coordinate validation shared by hover and relationship code.

This owner knows only position/range shapes. It imports neither hover
capture nor relationship validation.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any


def validated_position(value: object) -> dict[str, int]:
    if not isinstance(value, Mapping) or set(value) != {"line", "character"}:
        raise ValueError("relationship position requires line and character")
    if any(type(value[key]) is not int or not 0 <= value[key] < 2**31 for key in value):
        raise ValueError("relationship positions must be nonnegative LSP integers")
    return dict(value)


def validated_range(value: object) -> dict[str, Any]:
    if not isinstance(value, Mapping) or set(value) != {"start", "end"}:
        raise ValueError("relationship range requires start and end")
    start, end = validated_position(value["start"]), validated_position(value["end"])
    if (start["line"], start["character"]) > (end["line"], end["character"]):
        raise ValueError("relationship range is reversed")
    return {"start": start, "end": end}
