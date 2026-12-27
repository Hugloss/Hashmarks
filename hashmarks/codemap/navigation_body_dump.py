"""Optional CPython 3.14 rendering of one already bounded exact body.

No tree, source or rendered value is retained. The caller owns the native
whole-block fallback and its original exception and recursion boundary.
"""

from __future__ import annotations

import ast
import sys
from collections.abc import Sequence
from types import MappingProxyType

_ENABLED = sys.implementation.name == "cpython" and sys.version_info[:2] == (3, 14)
# Native grammar metadata only. Refuse subclasses and changed field layouts.
_LAYOUTS = MappingProxyType[type[ast.AST], tuple[str, ...]](
    {
        cls: cls._fields
        for cls in vars(ast).values()
        if _ENABLED
        and isinstance(cls, type)
        and issubclass(cls, ast.AST)
        and cls.__module__ == "ast"
        and tuple(getattr(cls, "_field_types", ())) == cls._fields
    }
)
_SCALARS = (str, bytes, int, float, complex, bool, type(None), type(Ellipsis))
_MAX_DEPTH = 48


class _UseNative(Exception):
    """The entire body needs the runtime's default dump."""


def _context(node: ast.expr_context) -> str:
    if type(node) not in (ast.Load, ast.Store, ast.Del) or node._fields:
        raise _UseNative
    return type(node).__name__ + "()"


def _sequence(items: Sequence[object], depth: int) -> str:
    if type(items) is not list:
        raise _UseNative
    return "[" + ", ".join(_render(item, depth) for item in items) + "]"


def _call(node: ast.Call, depth: int) -> str:
    func = _render(node.func, depth)
    if type(node.args) is not list or type(node.keywords) is not list:
        raise _UseNative
    args = ", args=" + _sequence(node.args, depth) if node.args else ""
    keywords = ", keywords=" + _sequence(node.keywords, depth) if node.keywords else ""
    return f"Call(func={func}{args}{keywords})"


def _fields(node: ast.AST, depth: int) -> str:
    parts: list[str] = []
    for field in node._fields:
        child = getattr(node, field)
        if child is None:
            # Required None (e.g. case None) must never be treated as absent.
            if getattr(type(node), field, _UseNative) is not None:
                raise _UseNative
            continue
        if type(child) is list:
            if not child:
                continue
            text = _sequence(child, depth)
        else:
            text = _render(child, depth)
        parts.append(field + "=" + text)
    return type(node).__name__ + "(" + ", ".join(parts) + ")"


def _scalar(value: object) -> str:
    if type(value) not in _SCALARS:
        raise _UseNative
    return repr(value)


def _render(node: object, depth: int) -> str:
    if depth > _MAX_DEPTH:
        raise _UseNative
    if not isinstance(node, ast.AST):
        return _scalar(node)
    if node._fields is not _LAYOUTS.get(type(node)):
        raise _UseNative
    if type(node) is ast.Name and type(node.id) is str:
        return f"Name(id={node.id!r}, ctx={_context(node.ctx)})"
    if (
        type(node) is ast.Constant
        and node.kind is None
        and type(node.value) in _SCALARS
    ):
        return f"Constant(value={node.value!r})"
    if type(node) is ast.Attribute and type(node.attr) is str:
        return f"Attribute(value={_render(node.value, depth + 1)}, attr={node.attr!r}, ctx={_context(node.ctx)})"
    if type(node) is ast.Call:
        return _call(node, depth + 1)
    return _fields(node, depth + 1)


def try_body_dump(block: ast.Module) -> str | None:
    """Return exact native text when qualified, otherwise request ast.dump."""
    if not _ENABLED or sys.getrecursionlimit() < 1000:
        return None
    # Leave ample headroom for the original dumper at every admitted depth.
    try:
        sys._getframe(128)
    except ValueError:
        pass
    else:
        return None
    try:
        return _render(block, 0)
    except (_UseNative, AttributeError, RecursionError, ValueError):
        return None
