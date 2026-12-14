"""Function lookup belongs to the same stable source snapshot as the parsed tree."""

from __future__ import annotations

import ast
import os
from pathlib import Path
from unittest.mock import patch

from hashmarks.python_ast_cache import (
    PythonAstSnapshot,
    iter_python_statement_contexts,
    read_python_ast,
)


def test_function_index_retains_all_duplicate_and_nested_declarations(
    tmp_path: Path,
) -> None:
    source = tmp_path / "module.py"
    source.write_text(
        "class First:\n"
        "    def run(self): return 1\n"
        "class Second:\n"
        "    async def run(self): return 2\n"
        "def outer():\n"
        "    def run(): return 3\n"
        "    return run()\n"
    )
    snapshot = read_python_ast(source)
    functions = snapshot.function_definitions_by_name
    assert sorted(functions) == ["outer", "run"]
    assert sorted(node.lineno for node in functions["run"]) == [2, 4, 6]
    assert [node.lineno for node in functions["outer"]] == [5]
    assert snapshot.source.startswith("class First:")


def test_function_index_follows_same_size_source_changes_and_keeps_old_snapshot(
    tmp_path: Path,
) -> None:
    source = tmp_path / "module.py"
    source.write_text("def first(): return 1\n")
    original = source.stat()
    before = read_python_ast(source)
    assert set(before.function_definitions_by_name) == {"first"}
    source.write_text("def other(): return 2\n")
    assert source.stat().st_size == original.st_size
    os.utime(source, ns=(original.st_atime_ns, original.st_mtime_ns))
    after = read_python_ast(source)
    assert after.identity != before.identity
    assert set(after.function_definitions_by_name) == {"other"}
    assert set(before.function_definitions_by_name) == {"first"}


def test_public_statement_contexts_preserve_frozen_bfs_function_index() -> None:
    source = (
        "def first():\n"
        "    def repeated(): return 1\n"
        "    if True:\n"
        "        def repeated(): return 2\n"
        "    try:\n"
        "        raise ValueError()\n"
        "    except ValueError:\n"
        "        def repeated(): return 3\n"
        "    match 1:\n"
        "        case 1:\n"
        "            async def repeated(): return 4\n"
        "    return repeated()\n"
        "class Holder:\n"
        "    def repeated(self): return 5\n"
    )
    tree = ast.parse(source)
    snapshot = PythonAstSnapshot(source, tree, (0, 0, len(source), 0, 0))
    expected: dict[str, list[ast.FunctionDef | ast.AsyncFunctionDef]] = {}
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            expected.setdefault(node.name, []).append(node)

    # Building the same cached public index must never expand full AST trees.
    with patch.object(ast, "walk", side_effect=AssertionError("full AST walk")):
        actual = snapshot.function_definitions_by_name
    assert actual == {name: tuple(nodes) for name, nodes in expected.items()}
    assert snapshot.function_definitions_by_name is actual
    lexical = [
        owner
        for node, owner in iter_python_statement_contexts(tree)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    ]
    assert "first.repeated" in lexical
    assert "Holder.repeated" in lexical
    assert lexical.count("first.repeated") == 4


def test_public_qualified_index_prunes_leaves_without_changing_dfs_order() -> None:
    source = (
        "class Parent:\n"
        "    def outer(self):\n"
        "        def repeated(): return 1\n"
        "        if True:\n"
        "            def repeated(): return 2\n"
        "        try:\n"
        "            return repeated()\n"
        "        except ValueError:\n"
        "            def repeated(): return 3\n"
        "        match 1:\n"
        "            case 1:\n"
        "                async def repeated(): return 4\n"
        "        return repeated()\n"
        "    def outer(self): return None\n"
    )
    tree = ast.parse(source)
    expected: dict[str, list[ast.FunctionDef | ast.AsyncFunctionDef]] = {}

    def reference(node: ast.AST, scope: tuple[str, ...]) -> None:
        if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            scope = (*scope, node.name)
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                expected.setdefault(".".join(scope), []).append(node)
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.stmt, ast.ExceptHandler, ast.match_case)):
                reference(child, scope)

    reference(tree, ())
    snapshot = PythonAstSnapshot(source, tree, (0, 0, len(source), 0, 0))
    with patch.object(ast, "iter_child_nodes", wraps=ast.iter_child_nodes) as walk:
        actual = snapshot.function_definitions_by_qualname
    from hashmarks.python_ast_cache import _DECLARATION_FREE_STATEMENTS

    assert actual == {name: tuple(nodes) for name, nodes in expected.items()}
    assert actual is snapshot.function_definitions_by_qualname
    assert len(actual["Parent.outer"]) == 2
    assert len(actual["Parent.outer.repeated"]) == 4
    assert all(
        not isinstance(call.args[0], _DECLARATION_FREE_STATEMENTS)
        for call in walk.call_args_list
    )
