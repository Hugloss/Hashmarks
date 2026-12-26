"""Preserve physical LF positions while excluding comments and literals from outlines."""

from __future__ import annotations

import re
from collections.abc import Iterator

_JAVA_OPEN = re.compile(r'''//|/\*|"""|["']''')
_SQL_OPEN = re.compile(r"""--|/\*|["'`]|\$(?:[a-zA-Z_]\w*)?\$""")
_SQL_COMMENT = re.compile(r"/\*|\*/")


def _block_end(source: str, start: int, *, nested: bool) -> int:
    depth = 1
    for marker in _SQL_COMMENT.finditer(source, start):
        if marker[0] == "*/":
            depth -= 1
            if depth == 0:
                return marker.end()
        elif nested:
            depth += 1
    return len(source)


def _literal_end(source: str, start: int, delimiter: str, *, sql: bool) -> int:
    while (end := source.find(delimiter, start)) >= 0:
        after = end + len(delimiter)
        if delimiter.startswith("$"):
            return after
        if sql and source.startswith(delimiter, after):
            start = after + 1
            continue
        slash = end
        while slash > start and source[slash - 1] == "\\":
            slash -= 1
        if (end - slash) % 2 == 0:
            return after
        start = end + 1
    return len(source)


def _masked_span(source: str, match: re.Match[str], *, sql: bool) -> tuple[int, str]:
    marker = match[0]
    if marker in {"//", "--"}:
        end = source.find("\n", match.end())
        return (len(source) if end < 0 else end), " "
    if marker == "/*":
        return _block_end(source, match.end(), nested=sql), " "
    end = _literal_end(source, match.end(), marker, sql=sql)
    if sql and marker == '"':
        # Keep simple delimited identifiers whole. Never accept a prefix of
        # an unsupported identifier as a different name.
        quoted = source[match.start() : end]
        if re.fullmatch(r'"[a-zA-Z_][\w$]*"', quoted):
            return end, quoted
    return end, "?"


def outline_lines(source: str, *, sql: bool) -> Iterator[tuple[int, str]]:
    """One linear scan. Unterminated comments or literals hide the remaining text."""
    opening = _SQL_OPEN if sql else _JAVA_OPEN
    parts: list[str] = []
    pos = 0
    while match := opening.search(source, pos):
        parts.append(source[pos : match.start()])
        pos, replacement = _masked_span(source, match, sql=sql)
        parts.append(replacement)
        parts.append("\n" * source.count("\n", match.start(), pos))
    parts.append(source[pos:])
    for number, line in enumerate("".join(parts).split("\n"), 1):
        yield number, line.strip()
