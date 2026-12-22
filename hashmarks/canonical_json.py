"""One canonical JSON encoding for evidence packets and binding comparisons.

Consumers bind, freeze, and compare producer packets by their canonical
form. This module is the single owner of that encoding: sorted keys, compact
separators, no NaN/infinity. It decides nothing about packet contents.
"""

from __future__ import annotations

import json


def canonical_packet_json(value: object) -> str:
    """Return the canonical JSON string for a packet or comparable value."""
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )


def canonical_packet_bytes(value: object) -> bytes:
    """Return the UTF-8 bytes of :func:`canonical_packet_json`."""
    return canonical_packet_json(value).encode("utf-8")
