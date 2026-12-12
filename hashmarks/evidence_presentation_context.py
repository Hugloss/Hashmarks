"""Share one producer context within a presentation, never across observations."""

from __future__ import annotations

import json
from collections.abc import Mapping
from copy import deepcopy
from typing import Any

_ROOT = "/source_context/0/details"


def display_context(
    context: Mapping[str, object],
    root: Mapping[str, object] | None,
    *,
    field: str = "details",
) -> dict[str, object]:
    """Factor only values inherited by construction from the same observation.

    A nested producer can replace any field, including with null. Inherited
    objects need no serialization. Check overrides by JSON value so 0 and
    False cannot collapse, even when both occur inside a nested collection.
    """
    if not root or not root.keys() <= context.keys():
        return {field: deepcopy(dict(context))}
    local = {
        key: value
        for key, value in context.items()
        if key not in root or not _shareable(value, root[key])
    }
    if len(local) == len(context):
        return {field: deepcopy(local)}
    return {"source_context_ref": _ROOT, field: deepcopy(local)}


def _shareable(value: object, original: object) -> bool:
    # Keep short scalar qualifications inline. Stop sizing at the cost of
    # the reference, even for collections containing thousands of selectors.
    if isinstance(value, str):
        return len(value) >= 64 and value == original
    if not isinstance(value, (dict, list, tuple)):
        return False
    encoder = json.JSONEncoder(
        ensure_ascii=False, separators=(",", ":"), allow_nan=False, sort_keys=True
    )
    if value is not original and encoder.encode(value) != encoder.encode(original):
        return False
    size = 0
    for chunk in encoder.iterencode(value):
        size += len(chunk)
        if size >= 48:
            return True
    return False


def _expand(row: dict[str, Any], field: str, root: dict[str, Any]) -> None:
    if "source_context_ref" not in row:
        return
    if row.pop("source_context_ref") != _ROOT:
        raise ValueError("unsupported presentation context reference")
    row[field] = {**deepcopy(root), **row[field]}


def expand_presentation_contexts(projection: Mapping[str, Any]) -> dict[str, Any]:
    """Return a detached view with the root merged under each local context.

    This is for reading a validated projection, not validating a producer.
    Only the fixed, one-level presentation pointer is supported.
    """
    result = deepcopy(dict(projection))
    contexts = result["source_context"]
    if not contexts:
        return result
    if "source_context_ref" in contexts[0]:
        raise ValueError("the presentation root cannot reference a context")
    root = contexts[0]["details"]

    for context in contexts[1:]:
        _expand(context, "details", root)
    for group in result["groups"]:
        for finding in group["findings"]:
            _expand(finding, "source_context", root)
    return result
