"""Bounded directly attached Python decorator expressions from admitted bytes."""

from __future__ import annotations

import ast
from collections.abc import Mapping, Sequence
from typing import TYPE_CHECKING

from hashmarks.python_ast_cache import parse_python_ast

from .providers import source_grammar
from .source_member_reuse import source_member_once

if TYPE_CHECKING:
    from .structural_locality import RepositoryStructure

_MAX_MEMBER_BYTES = 262144
_MAX_DECORATORS = 4
_MAX_EXPRESSION_BYTES = 768
_MAX_GROUP_SOURCE_BYTES = 1536


def _declaration(
    tree: ast.Module, name: str, lines: Sequence[object]
) -> ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef | None:
    matches = [
        node
        for node in ast.walk(tree)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
        and node.name == name
        and [node.lineno, node.end_lineno] == list(lines)
    ]
    return matches[0] if len(matches) == 1 else None


def _decorator_expression(
    node: ast.expr, text: str, remaining: int
) -> tuple[dict[str, object], int]:
    row: dict[str, object] = {
        "start_line": node.lineno,
        "end_line": node.end_lineno,
        "start_utf8_byte_column": node.col_offset,
        "end_utf8_byte_column": node.end_col_offset,
    }
    source = ast.get_source_segment(text, node)
    if source is None:
        return {**row, "expression_omitted": "source-coordinate-unavailable"}, 0
    size = len(source.encode("utf-8"))
    if size > min(_MAX_EXPRESSION_BYTES, remaining):
        return {**row, "expression_omitted": "source-byte-bound"}, 0
    return {**row, "expression_source": source}, size


def member_decorator_context(
    structure: RepositoryStructure,
    path: str,
    qualname: str,
    lines: Sequence[object],
    *,
    raw: bytes | None = None,
) -> dict[str, object] | None:
    """Add source syntax outside the indexed body, never runtime binding."""
    if source_grammar(path) != "python":
        return None
    row = structure.store.symbol_at(path, qualname)
    if row is None or row.get("kind") not in {"function", "method", "class"}:
        return None
    if raw is None:
        _, raw = source_member_once(structure.source, path, max_bytes=_MAX_MEMBER_BYTES)
    if raw is None or len(raw) > _MAX_MEMBER_BYTES or b"@" not in raw:
        return None
    try:
        # AST coordinates are Python universal-newline UTF-8 byte columns.
        text = raw.decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")
        tree = parse_python_ast(raw, filename=path)
    except (SyntaxError, ValueError, UnicodeError, RecursionError):
        return None
    declaration = _declaration(tree, str(row["name"]), lines)
    if declaration is None or not declaration.decorator_list:
        return None
    return _decorator_group(declaration.decorator_list, text)


def _decorator_group(nodes: Sequence[ast.expr], text: str) -> dict[str, object]:
    shown = []
    remaining = _MAX_GROUP_SOURCE_BYTES
    for node in nodes[:_MAX_DECORATORS]:
        row, size = _decorator_expression(node, text, remaining)
        shown.append(row)
        remaining -= size
    return {
        "coverage": "bounded-direct-python-decorator-source-expressions",
        "coordinate_basis": "python-universal-lines-and-utf8-byte-columns",
        "runtime_binding": "unestablished",
        "negative_evidence_admissible": False,
        "observed_decorator_count": len(nodes),
        "shown": shown,
        "omitted_decorators": max(0, len(nodes) - len(shown)),
        "expression_byte_limit": _MAX_EXPRESSION_BYTES,
        "group_source_byte_limit": _MAX_GROUP_SOURCE_BYTES,
        "member_byte_limit": _MAX_MEMBER_BYTES,
    }


def attach_member_decorators(
    result: dict[str, object], context: Mapping[str, object] | None
) -> None:
    if context is not None:
        result.update(
            content_scope="indexed-declaration-span",
            decorator_context=dict(context),
        )
