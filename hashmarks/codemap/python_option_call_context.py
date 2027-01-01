"""Direct Python string-argument syntax for already captured option occurrences.

This is source syntax only: a call named option/add_argument is not a
claim that an imported framework binding or runtime CLI registration exists.
"""

from __future__ import annotations

import ast
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from hashmarks.python_ast_cache import parse_python_ast

from .option_literals import (
    PYTHON_OPTION_CALL_NAMES,
    option_argument_spellings,
)
from .providers import source_grammar
from .python_exports import PythonExportBindings, python_import_alias_targets
from .repository_domains import is_test_path
from .source_coordinates import literal_source_lines

_Position = tuple[int, int]


@dataclass(frozen=True)
class _ArgumentSpan:
    start: _Position
    end: _Position
    context: dict[str, object]
    spellings: tuple[str, ...]


def _callee_name(node: ast.expr) -> str | None:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    return None


def _argument_span(
    callee: str, index: int, arg: ast.expr, alias: Mapping[str, object] | None
) -> _ArgumentSpan | None:
    if not isinstance(arg, ast.Constant) or not isinstance(arg.value, str):
        return None
    spellings = option_argument_spellings(arg.value)
    if not spellings or arg.end_lineno is None or arg.end_col_offset is None:
        return None
    return _ArgumentSpan(
        (arg.lineno, arg.col_offset),
        (arg.end_lineno, arg.end_col_offset),
        {
            "basis": "python-ast-direct-string-argument",
            "callee_name": callee,
            "argument_index": index,
            "argument_value": arg.value,
            "option_spellings": list(spellings),
            "argument_syntax_range": {
                "start_line": arg.lineno,
                "start_utf8_byte_column": arg.col_offset,
                "end_line": arg.end_lineno,
                "end_utf8_byte_column": arg.end_col_offset,
            },
            **({"direct_import_alias": dict(alias)} if alias is not None else {}),
            "runtime_binding": "unestablished",
        },
        spellings,
    )


def _module_evaluation(node: ast.AST, parents: Mapping[ast.AST, ast.AST]) -> bool:
    """Do not resolve module aliases through a potentially shadowing local scope."""
    current = node
    while (parent := parents.get(current)) is not None:
        if isinstance(parent, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            if current in parent.body:
                return False
        if isinstance(
            parent,
            (ast.Lambda, ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp),
        ):
            return False
        current = parent
    return True


def _module_alias_candidates(tree: ast.Module) -> dict[str, set[str]]:
    candidates: dict[str, set[str]] = {}
    for name in sorted(PYTHON_OPTION_CALL_NAMES):
        for local, target in python_import_alias_targets(tree, name):
            if local != name:
                candidates.setdefault(local, set()).add(target)
    return candidates


def _alias_context(
    call: ast.Call,
    local: str,
    aliases: Mapping[str, set[str]],
    parents: Mapping[ast.AST, ast.AST],
    bindings: PythonExportBindings,
) -> tuple[str, dict[str, object]] | None:
    if (
        not isinstance(call.func, ast.Name)
        or local not in aliases
        or not _module_evaluation(call, parents)
    ):
        return None
    binding = bindings.binding(local, before_line=call.lineno)
    if (
        binding.kind != "reexport"
        or len(binding.targets) != 1
        or binding.targets[0] not in aliases[local]
    ):
        return None
    target = binding.targets[0]
    name = target.rsplit(".", 1)[-1]
    if name not in PYTHON_OPTION_CALL_NAMES:
        return None
    return name, {
        "local_spelling": local,
        "import_target": target,
        "basis": "ordered-source-module-import-syntax",
    }


def _argument_spans(tree: ast.Module) -> list[_ArgumentSpan]:
    spans = []
    aliases = _module_alias_candidates(tree)
    parents = (
        {child: node for node in ast.walk(tree) for child in ast.iter_child_nodes(node)}
        if aliases
        else {}
    )
    bindings = PythonExportBindings(tuple(tree.body)) if aliases else None
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call) or not (callee := _callee_name(node.func)):
            continue
        alias = None
        if callee not in PYTHON_OPTION_CALL_NAMES:
            resolved = (
                _alias_context(node, callee, aliases, parents, bindings)
                if bindings is not None
                else None
            )
            if resolved is None:
                continue
            callee, alias = resolved
        for index, arg in enumerate(node.args):
            span = _argument_span(callee, index, arg, alias)
            if span is not None:
                spans.append(span)
    return spans


def _occurrence_syntax_span(
    row: Mapping[str, object],
    lines: Mapping[int, Sequence[tuple[int, int, str]]],
) -> tuple[_Position, _Position] | None:
    literal, column, physical = row.get("literal"), row.get("column"), row.get("line")
    if (
        not isinstance(literal, str)
        or type(column) is not int
        or type(physical) is not int
    ):
        return None
    for syntax, offset, text in lines.get(physical, ()):
        start = column - 1 - offset
        if start < 0 or text[start : start + len(literal)] != literal:
            continue
        left = len(text[:start].encode("utf-8"))
        return (syntax, left), (syntax, left + len(literal.encode("utf-8")))
    return None


def _may_contain_option_call(path: str, text: str) -> bool:
    # ASCII source must spell a recognized callee/import name. Python may
    # normalize non-ASCII names, so keep those sources conservative.
    return (
        source_grammar(path) == "python"
        and not is_test_path(path)
        and (
            not text.isascii() or any(name in text for name in PYTHON_OPTION_CALL_NAMES)
        )
    )


def attach_option_call_context(
    path: str, raw: bytes, text: str, hits: Sequence[dict[str, object]]
) -> None:
    """Attach syntax only to an exact raw occurrence inside one direct argument."""
    eligible = [row for row in hits if row.get("occurrence_kind") == "string-literal"]
    if not eligible or not _may_contain_option_call(path, text):
        return
    try:
        tree = parse_python_ast(raw, filename=path)
    except (SyntaxError, ValueError, UnicodeError, RecursionError):
        return
    spans = _argument_spans(tree)
    if not spans:
        return
    lines: dict[int, list[tuple[int, int, str]]] = {}
    for syntax, physical, offset, line in literal_source_lines(text, True):
        lines.setdefault(physical, []).append((syntax, offset, line))
    for row in eligible:
        location = _occurrence_syntax_span(row, lines)
        if location is None:
            continue
        start, end = location
        matches = [
            span
            for span in spans
            if row["literal"] in span.spellings
            and span.start <= start
            and end <= span.end
        ]
        if len(matches) == 1:
            row["option_call_context"] = matches[0].context
