"""Frozen, compact symbol/edge records retain existing evidence contracts."""

from __future__ import annotations

import pickle
from dataclasses import FrozenInstanceError, asdict, replace

import pytest

from hashmarks.codemap.model import EdgeRecord, SymbolRecord


def _symbol() -> SymbolRecord:
    return SymbolRecord(
        name="compute",
        qualname="Package.compute",
        kind="function",
        signature="def compute(value): ...",
        start_line=4,
        end_line=12,
        signature_tokens=5,
        body_tokens=15,
    )


def test_symbol_record_slots_preserve_equality_immutable_and_projection() -> None:
    symbol = _symbol()
    assert not hasattr(symbol, "__dict__")
    assert symbol.as_dict() == {
        "name": "compute",
        "qualname": "Package.compute",
        "kind": "function",
        "signature": "def compute(value): ...",
        "lines": [4, 12],
        "signature_tokens": 5,
        "body_tokens": 15,
        "parent": None,
    }
    assert asdict(symbol)["start_byte_column"] is None
    assert symbol == pickle.loads(pickle.dumps(symbol))
    assert hash(symbol) == hash(_symbol())
    assert replace(symbol, end_line=13).end_line == 13
    with pytest.raises(FrozenInstanceError):
        symbol.__setattr__("start_line", 3)


def test_symbol_record_optional_byte_coordinates_remain_visible() -> None:
    symbol = replace(_symbol(), start_byte_column=1, end_byte_column=8)
    packet = symbol.as_dict()
    assert packet["start_byte_column"] == 1
    assert packet["end_byte_column"] == 8
    assert pickle.loads(pickle.dumps(symbol)).as_dict() == packet


def test_edge_record_slots_preserve_frozen_public_value_contract() -> None:
    edge = EdgeRecord(source="compute", kind="calls", target="api", line=4)
    assert not hasattr(edge, "__dict__")
    assert edge.as_dict() == {
        "source": "compute",
        "kind": "calls",
        "target": "api",
        "line": 4,
        "confidence": "static",
    }
    assert asdict(edge) == edge.as_dict()
    assert hash(edge) == hash(
        EdgeRecord(source="compute", kind="calls", target="api", line=4)
    )
    assert pickle.loads(pickle.dumps(edge)) == edge
    assert replace(edge, confidence="approximate").confidence == "approximate"
    with pytest.raises(FrozenInstanceError):
        edge.__setattr__("line", 99)
