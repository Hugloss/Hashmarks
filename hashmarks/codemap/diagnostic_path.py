"""Shared optional diagnostic-path canonicalization.

A diagnostic path is producer-supplied evidence, not a caller-supplied
edit. Invalid or non-string paths become unknown (None) rather than an
error: they must never imply causality, absence or verification authority.
Caller-reported changed paths keep their stricter owner in
`diagnostic_path_locality.normalize_reported_changed_paths`.
"""

from __future__ import annotations

from hashmarks.paths import normalize_relative_path


def canonical_optional_path(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    try:
        return normalize_relative_path(value, allow_root=False)
    except ValueError:
        return None
