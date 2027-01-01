"""Source coordinates shared by indexing, source evidence and LSP readers.

Indexed line counts use the parser’s newline convention. LSP ranges
retain their producer coordinates. Neither operation reads source files.
"""

from __future__ import annotations

import io
from collections.abc import Iterator, Mapping
from typing import Any, Literal


def indexed_python_line_basis(
    row: Mapping[str, object] | None,
) -> Literal["python-universal", "physical-lf"] | None:
    """Return the coordinate convention of indexed Python symbol rows."""
    if row is None or row.get("language") != "python":
        return None
    return "python-universal" if row["parse_error"] is None else "physical-lf"


def indexed_line_count(
    raw: bytes, *, line_basis: Literal["python-universal", "physical-lf"]
) -> int:
    """Count source lines in the indexed coordinates, excluding a final empty row."""
    breaks = raw.count(b"\n")
    endings = (b"\n",)
    if line_basis == "python-universal":
        breaks += raw.count(b"\r") - raw.count(b"\r\n")
        endings = (b"\n", b"\r")
    return breaks + int(bool(raw) and not raw.endswith(endings))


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


def literal_source_lines(
    text: str, python: bool
) -> Iterator[tuple[int, int, int, str]]:
    """Yield syntax lines with their physical LF line and codepoint offset."""
    physical_line, offset = 1, 0
    for syntax_line, raw in enumerate(
        io.StringIO(text, newline="" if python else "\n"), 1
    ):
        line = raw.removesuffix("\n")
        yield (
            syntax_line,
            physical_line,
            offset,
            line.removesuffix("\r") if python else line,
        )
        if raw.endswith("\n"):
            physical_line += 1
            offset = 0
        else:
            offset += len(raw)
