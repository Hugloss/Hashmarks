"""Bounded local receiver checks over a single indexed function."""

from __future__ import annotations

import ast
from typing import TYPE_CHECKING, Literal

from hashmarks.python_ast_cache import (
    note_receiver,
    observe_parse_origin,
    parse_python_ast,
)

from .python_exports import _arguments_bind, _binding_writes, python_body_call_scope

if TYPE_CHECKING:
    from hashmarks.python_ast_cache import PythonSourceSnapshot

    from .import_resolution import RepositoryImports


def note_module_receiver(kind: str, *, local: bool = False) -> None:
    if kind == "module":
        note_receiver("imported_module")
    elif kind == "reexport":
        note_receiver("imported_member")
    elif kind == "local":
        note_receiver("module_binding")
    elif kind in {"star", "ambiguous"}:
        note_receiver("ambiguous")
    else:
        note_receiver("local_binding" if local else "unresolved")


def note_scope(target: str, scope: str) -> None:
    root, sep, _ = target.partition(".")
    if not sep:
        note_receiver("bare")
    elif root == "self":
        note_receiver("self")
    elif root == "cls":
        note_receiver("cls")
    elif scope == "local":
        note_receiver("expression_local")
    elif scope == "uncertain":
        note_receiver("ambiguous")


def receiver_function(
    imports: RepositoryImports,
    path: str,
    source: PythonSourceSnapshot,
    owner: str,
    line: int,
    root: str,
) -> tuple[ast.FunctionDef | ast.AsyncFunctionDef, int] | None:
    rows = imports.store.visible_symbol_candidates(owner, path=path, limit=2)
    if len(rows) != 1 or rows[0]["qualname"] != owner or rows[0]["kind"] != "function":
        return None
    start, end = rows[0]["start_line"], rows[0]["end_line"]
    text = source.function_source(start, end) if start <= line <= end else None
    # These spelling checks only decline the optimization. Successful
    # local evidence always requires the complete native function AST.
    if (
        not text
        or "import" in text
        or text.count(root) < 2
        or not text.startswith(("def ", "async def "))
    ):
        return None
    fn = _parse_function(text)
    if fn is None:
        return None
    if fn.name != owner or fn.lineno != 1 or fn.end_lineno != end - start + 1:
        return None
    return fn, line - start + 1


def _parse_function(text: str) -> ast.FunctionDef | ast.AsyncFunctionDef | None:
    try:
        with observe_parse_origin("receiver_function"):
            tree = parse_python_ast(text, retain_on_miss=False)
    except (SyntaxError, ValueError, RecursionError):
        return None
    if len(tree.body) == 1 and isinstance(
        tree.body[0], (ast.FunctionDef, ast.AsyncFunctionDef)
    ):
        return tree.body[0]
    return None


def local_receiver(
    imports: RepositoryImports,
    path: str,
    source: PythonSourceSnapshot,
    owner: str,
    target: str,
    line: int,
) -> Literal["local_binding", "parameter"] | None:
    root, sep, _ = target.partition(".")
    if (
        not sep
        or not owner.isidentifier()
        or root in {"self", "cls"}
        or not root.isidentifier()
    ):
        return None
    if not path.endswith(".py") or not imports._indexed_python_source(path, source):
        return None
    result = receiver_function(imports, path, source, owner, line, root)
    if result is None:
        return None
    fn, relative = result
    return _local_binding(fn, root, relative)


def _local_binding(
    fn: ast.FunctionDef | ast.AsyncFunctionDef, root: str, relative: int
) -> Literal["local_binding", "parameter"] | None:
    # Match the ordinary expression-scope and function-import owners. Only
    # prove local shadowing, never infer a binding from a missing write.
    if any(isinstance(n, (ast.Import, ast.ImportFrom)) for n in fn.body):
        return None
    if python_body_call_scope(fn.body, root, relative) != "outer":
        return None
    if _arguments_bind(fn.args, root):
        return "parameter"
    if any(root in _binding_writes(stmt) for stmt in fn.body):
        return "local_binding"
    return None
