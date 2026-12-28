"""Shared dotted-name spelling for Python AST call/attribute chains.

This is a spelling rule only: it never proves import, cache or binding
identity. Unsupported expressions return None.
"""

from __future__ import annotations

import ast


def dotted_name(node: ast.AST) -> str | None:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        left = dotted_name(node.value)
        return f"{left}.{node.attr}" if left else node.attr
    return None
