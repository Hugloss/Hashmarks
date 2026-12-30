"""Optional CPython 3.14 rendering of one already bounded exact body.

No tree, source or rendered value is retained. The caller owns the native
whole-block fallback and its original exception and recursion boundary.
"""

from __future__ import annotations

import ast
import sys
from collections.abc import Callable, Sequence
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
# The original grouping identity used the kind spelling and ordered fields.
# Match that same identity even when a whole block takes the native fallback.
_FIELDS_BY_KIND = {cls.__name__: fields for cls, fields in _LAYOUTS.items()}


def fallback_shape(kind: str, fields: tuple[tuple[str, object], ...]) -> object:
    if not _ENABLED:
        return kind, fields
    if tuple(name for name, _ in fields) == _FIELDS_BY_KIND.get(kind):
        return (kind, *(value for _, value in fields))
    # Keep names on unknown layouts. Native kinds and normalization tags
    # start with strings, sequences start with None.
    return False, kind, fields


_SCALARS = (str, bytes, int, float, complex, bool, type(None), type(Ellipsis))
_MAX_DEPTH = 48


class _UseNative(Exception):
    """The entire body needs the runtime's default dump."""


# Exact spelling and positional shape for the three fieldless contexts.
_CONTEXTS: dict[type[ast.expr_context], tuple[str, tuple[str]]] = {
    ast.Load: ("Load()", ("Load",)),
    ast.Store: ("Store()", ("Store",)),
    ast.Del: ("Del()", ("Del",)),
}


def _context(node: ast.expr_context) -> tuple[str, tuple[str]]:
    pair = _CONTEXTS.get(type(node))
    if pair is None or node._fields:
        raise _UseNative
    return pair


_Field = Callable[[ast.AST, str, object], object]
_Rendered = tuple[str, object]


def _sequence(
    items: Sequence[object], depth: int, field: _Field, parts: list[str]
) -> tuple[object, ...]:
    if type(items) is not list:
        raise _UseNative
    values: list[object] = [None]
    parts.append("[")
    for item in items:
        if len(values) > 1:
            parts.append(", ")
        values.append(_render(item, depth, field, parts))
    parts.append("]")
    return tuple(values)


def _call(node: ast.Call, depth: int, field: _Field, parts: list[str]) -> object:
    parts.append("Call(func=")
    callee = _render(node.func, depth, field, parts)
    if type(node.args) is not list or type(node.keywords) is not list:
        raise _UseNative
    positional: tuple[object, ...] = (None,)
    named: tuple[object, ...] = (None,)
    if node.args:
        parts.append(", args=")
        positional = _sequence(node.args, depth, field, parts)
    if node.keywords:
        parts.append(", keywords=")
        named = _sequence(node.keywords, depth, field, parts)
    parts.append(")")
    return "Call", callee, positional, named


# Only grammar strings are shared, never values from an observed tree.
_FIELD_PARTS = {
    cls: (
        cls.__name__,
        cls.__name__ + "(",
        tuple((name, name + "=", ", " + name + "=") for name in fields),
    )
    for cls, fields in _LAYOUTS.items()
}
_LEAVES = {
    cls: (cls.__name__ + "()", (cls.__name__,))
    for cls, fields in _LAYOUTS.items()
    if not fields
}


def _fields(node: ast.AST, depth: int, field: _Field, parts: list[str]) -> object:
    kind, opening, fields = _FIELD_PARTS[type(node)]
    if not fields:
        text, leaf = _LEAVES[type(node)]
        parts.append(text)
        return leaf
    parts.append(opening)
    values: list[object] = [kind]
    first = True
    for name, initial, following in fields:
        child = getattr(node, name)
        if child is None:
            if getattr(type(node), name, _UseNative) is not None:
                raise _UseNative
            # The dump omits optional fields. The ordered shape retains them.
            values.append(field(node, name, child))
            continue
        if type(child) is list and not child:
            values.append((None,))
            continue
        parts.append(initial if first else following)
        first = False
        if type(child) is list:
            value = _sequence(child, depth, field, parts)
        else:
            value = _render(child, depth, field, parts)
            if not isinstance(child, ast.AST):
                value = field(node, name, child)
        values.append(value)
    parts.append(")")
    return tuple(values)


def _scalar(value: object, parts: list[str]) -> object:
    if type(value) not in _SCALARS:
        raise _UseNative
    parts.append(repr(value))
    return value


def _render(node: object, depth: int, field: _Field, parts: list[str]) -> object:
    if depth > _MAX_DEPTH:
        raise _UseNative
    if not isinstance(node, ast.AST):
        return _scalar(node, parts)
    if node._fields is not _LAYOUTS.get(type(node)):
        raise _UseNative
    if type(node) is ast.Name and type(node.id) is str:
        text, context = _context(node.ctx)
        parts.append(f"Name(id={node.id!r}, ctx={text})")
        return "Name", field(node, "id", node.id), context
    if (
        type(node) is ast.Constant
        and node.kind is None
        and type(node.value) in _SCALARS
    ):
        parts.append(f"Constant(value={node.value!r})")
        return "Constant", field(node, "value", node.value), None
    if type(node) is ast.Attribute and type(node.attr) is str:
        parts.append("Attribute(value=")
        receiver = _render(node.value, depth + 1, field, parts)
        text, context = _context(node.ctx)
        parts.append(f", attr={node.attr!r}, ctx={text})")
        return "Attribute", receiver, node.attr, context
    if type(node) is ast.Call:
        return _call(node, depth + 1, field, parts)
    return _fields(node, depth + 1, field, parts)


def try_body_dump(block: ast.Module, field: _Field) -> _Rendered | None:
    """Emit text and ordered shape together or decline the whole block."""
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
        # No partial text escapes if a later child declines the fast path.
        parts: list[str] = []
        shape = _render(block, 0, field, parts)
        return "".join(parts), shape
    except (_UseNative, AttributeError, RecursionError, ValueError):
        return None
