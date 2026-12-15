"""Prove the overlap source walk visits declaration-bearing syntax once."""

from __future__ import annotations

import ast
from collections import deque
from pathlib import Path
from unittest.mock import patch

from test_navigation_overlap_preview import _settings
from test_structural_locality import _codemap, _write

from hashmarks.codemap import navigation_overlap
from hashmarks.codemap.navigation_body_shape import BodySyntaxObservation
from hashmarks.python_ast_cache import (
    _DECLARATION_FREE_STATEMENTS,
    parse_python_ast,
)


def _reference_python_walk(
    facts: navigation_overlap._Observations,
    path: str,
    tree: ast.Module,
    targets: navigation_overlap._BodyTargets,
) -> None:
    """Frozen original breadth-first visitor; only the traversal differs."""
    pending: deque[tuple[ast.AST, str]] = deque([(tree, "")])
    while pending:
        node, owner = pending.popleft()
        if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            owner = f"{owner}.{node.name}" if owner else node.name
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for parameter, value in navigation_overlap.function_defaults(node):
                facts.default(
                    navigation_overlap.OverlapSite(
                        path, value.lineno, parameter.arg, "parameter", owner
                    ),
                    value,
                )
            target = targets.get(
                (owner, node.name, node.lineno, node.end_lineno or 0), ""
            )
            facts._body(
                navigation_overlap.OverlapSite(
                    path, node.lineno, node.name, qualname=owner, target=target
                ),
                node,
            )
        elif isinstance(node, (ast.ClassDef, ast.Module)):
            facts._fields(path, owner, node.body)
        pending.extend((child, owner) for child in ast.iter_child_nodes(node))


_NESTED = """
CONNECTION_LIMIT = 3

class Widget:
    TIMEOUT: int = 9

    def method(self, token: int = 4) -> int:
        async def nested_async(value: int = 10) -> int:
            return value + token
        if token:
            def nested_if(x: int = 11) -> int:
                return x * 2
        try:
            def nested_try(y: int = 12) -> int:
                return y
        except ValueError:
            def nested_except(z: int = 13) -> int:
                return z
        match token:
            case 1:
                def nested_case(t: int = 14) -> int:
                    return t
            case _:
                def nested_default(t: int = 15) -> int:
                    return t
        return token


async def module_async(a: int = 8) -> int:
    return a


def module_outer(a: int = 7) -> int:
    with open(__file__) as source:
        def nested_with(b: int = 6) -> int:
            return b
    return a
""".lstrip()


def test_statement_walk_preserves_complete_packet_from_reference(
    tmp_path: Path,
) -> None:
    _settings(tmp_path, files=2, groups=54)
    for name in ("left", "right"):
        _write(tmp_path, f"src/{name}.py", _NESTED)
    with _codemap(tmp_path) as cm:
        optimized = cm.structure.navigation_profile(path="src", overlap=True)
        cm.structure._navigation_overlap_snapshot = None
        with patch.object(
            navigation_overlap._Observations,
            "python",
            _reference_python_walk,
        ):
            baseline = cm.structure.navigation_profile(path="src", overlap=True)
    # This compares all five families, every target selector, the exact
    # cursor, freshness and the full producer-owned evidence identity.
    assert optimized == baseline


def test_source_walk_skips_expression_only_subtrees() -> None:
    body = "\n".join(
        f"    x_{i} = call(value_{i}, other_{i}) + (item_{i} * 17)" for i in range(80)
    )
    tree = parse_python_ast(
        ("def compute():\n" + body + "\n    return 42\n").encode("utf-8")
    )
    complete = list(ast.walk(tree))
    declaration_bearing = sum(
        isinstance(node, (ast.Module, ast.stmt, ast.ExceptHandler, ast.match_case))
        and not isinstance(node, _DECLARATION_FREE_STATEMENTS)
        for node in complete
    )
    observed = navigation_overlap._Observations()
    with (
        patch.object(
            navigation_overlap.ast,
            "iter_child_nodes",
            wraps=ast.iter_child_nodes,
        ) as child_walk,
        patch.object(
            navigation_overlap,
            "observe_python_body",
            return_value=BodySyntaxObservation("trivial", 1, "trivial"),
        ),
    ):
        observed.python("compute.py", tree, {})
    # Only statement-bearing nodes expand children. The frozen full AST BFS
    # expands every expression, context and syntax leaf.
    assert child_walk.call_count == declaration_bearing
    assert all(
        not isinstance(call.args[0], _DECLARATION_FREE_STATEMENTS)
        for call in child_walk.call_args_list
    )
    assert len(complete) > 5 * child_walk.call_count


def test_exception_match_and_nested_definition_sites_are_retained() -> None:
    tree = parse_python_ast(_NESTED.encode("utf-8"))
    observed = navigation_overlap._Observations()
    observed.python("nested.py", tree, {})
    defaults = {
        site.name: (site.owner, site.line)
        for entries in observed.defaults.values()
        for site, _literal in entries
        if site.kind == "parameter"
    }
    assert defaults["token"][0] == "Widget.method"
    assert defaults["value"][0] == "Widget.method.nested_async"
    assert defaults["z"][0] == "Widget.method.nested_except"
    assert defaults["t"][0] in {
        "Widget.method.nested_case",
        "Widget.method.nested_default",
    }
    assert defaults["b"][0] == "module_outer.nested_with"
