"""Shared Make/shell word facts for declarations and static binding analysis.

This owner knows only lexical word shapes: quoting, references and literal
decoding. It imports neither declaration collection nor binding analysis.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import NotRequired, TypedDict

MAX_STATEMENT_WORDS = 256
_NAME = r"[A-Za-z_][A-Za-z_0-9]*"
_MAKE_NAME = r"[A-Za-z_.][A-Za-z_0-9.-]*"
_FRAGMENT = re.compile(r"'[^']*'|\"(?:\\.|[^\"\\])*\"|\\.|[^'\"\\]+", re.DOTALL)
_SHELL_REFERENCE = re.compile(
    rf"(?<!\$)\$(?:\{{({_NAME}|[0-9]+|[@*])(?:\[[@*]\]|(?::?-)[^}}]*)?\}}|({_NAME}|[0-9]|[@*]))"
)
_MAKE_REFERENCE = re.compile(rf"(?<!\$)\$(?:\{{({_MAKE_NAME})\}}|\(({_MAKE_NAME})\))")


@dataclass(frozen=True, slots=True)
class _Line:
    start: int
    end: int
    text: str
    offset: int = 0
    byte_span: tuple[int, int] | None = None


@dataclass(slots=True)
class _Fact:
    kind: str
    line: _Line
    context: tuple[str, ...]
    value: dict[str, object]
    references: tuple[str, ...] = ()
    language: str = "shell"


class _Word(TypedDict):
    expression: str
    state: str
    literal: str | None
    reference_names: list[str]
    reference: NotRequired[dict[str, object]]


def _active_fragments(expression: str, *, language: str) -> tuple[str, str]:
    active: list[str] = []
    unquoted: list[str] = []
    for match in _FRAGMENT.finditer(expression):
        part = match.group()
        if part.startswith("'"):
            if language == "make":
                active.append(part[1:-1])
        elif part.startswith('"'):
            inner = part[1:-1]
            active.append(inner if language == "make" else re.sub(r"\\.", "", inner))
        elif part.startswith("\\"):
            if language == "make":
                active.append(part)
        else:
            active.append(part)
            unquoted.append(part)
    return " ".join(active), " ".join(unquoted)


def _literal_word(expression: str) -> str:
    """Decode the supported quote/escape subset without evaluating expansions."""
    parts: list[str] = []
    for match in _FRAGMENT.finditer(expression):
        part = match.group()
        if part.startswith("'"):
            parts.append(part[1:-1])
        elif part.startswith('"'):
            parts.append(re.sub(r'\\([$`"\\])', r"\1", part[1:-1]))
        elif part.startswith("\\"):
            parts.append(part[1:])
        else:
            parts.append(part)
    return "".join(parts)


def _word(expression: str, *, language: str) -> _Word:
    active, unquoted = _active_fragments(expression, language=language)
    reference_pattern = _MAKE_REFERENCE if language == "make" else _SHELL_REFERENCE
    references = tuple(
        dict.fromkeys(
            match.group(1) or match.group(2)
            for match in reference_pattern.finditer(active)
        )
    )
    unresolved = (
        "$" in active or "`" in active or bool(re.search(r"[*?\[\]{}~]", unquoted))
    )
    result: _Word = {
        "expression": expression,
        "state": "unresolved-expansion" if unresolved else "literal",
        "literal": None if unresolved else _literal_word(expression),
        "reference_names": list(references),
    }
    if language == "shell":
        quoted = expression.startswith('"') and expression.endswith('"')
        selected = expression[1:-1] if quoted else expression
        match = re.fullmatch(
            rf"\$(?:\{{({_NAME}|[0-9]+|[@*])(\[[@*]\])?(?:(:?)-(.*))?\}}|({_NAME}|[0-9]|[@*]))",
            selected,
            re.DOTALL,
        )
        if match is not None:
            name, array, colon, fallback, simple = match.groups()
            name = name or simple
            result["reference"] = {
                "name": name,
                "kind": "array-elements"
                if array
                else "positional"
                if name.isdigit() or name in {"@", "*"}
                else "scalar",
                "quoted": quoted,
                "element_mode": array[1] if array else None,
                "operator": ":-"
                if colon == ":"
                else "-"
                if fallback is not None
                else None,
                "fallback_expression": fallback,
                "effective_value": "not-established",
            }
    else:
        quoted = expression[:1] in {"'", '"'} and expression[-1:] == expression[:1]
        selected = expression[1:-1] if quoted else expression
        match = _MAKE_REFERENCE.fullmatch(selected)
        if match is not None:
            result["reference"] = {
                "name": match.group(1) or match.group(2),
                "kind": "make-variable",
                "quoted": quoted,
                "effective_value": "not-established",
            }
    return result
