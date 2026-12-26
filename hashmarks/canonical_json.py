"""Compact JSON for comparing packet values within an existing contract."""

from __future__ import annotations

from .json_value import CanonicalJsonValue


def canonical_packet_bytes(value: object) -> bytes:
    """Encode finite JSON with string keys, without establishing packet identity."""
    return CanonicalJsonValue(value, name="packet").encoded


def canonical_packet_json(value: object) -> str:
    """Return the UTF-8 text represented by :func:`canonical_packet_bytes`."""
    return canonical_packet_bytes(value).decode("utf-8")
