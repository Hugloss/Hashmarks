"""Compatibility requirements for compact immutable lexical evidence records."""

from __future__ import annotations

import pickle
from dataclasses import FrozenInstanceError, asdict, replace

import pytest

from hashmarks.codemap.model import LexicalRecord


def test_lexical_record_slots_keep_frozen_public_value_contract() -> None:
    record = LexicalRecord(token="example", line=12)
    assert not hasattr(record, "__dict__")
    assert record.as_dict() == {"token": "example", "line": 12}
    assert asdict(record) == {"token": "example", "line": 12}
    assert replace(record, line=13) == LexicalRecord("example", 13)
    assert hash(record) == hash(LexicalRecord(token="example", line=12))
    with pytest.raises(FrozenInstanceError):
        record.__setattr__("line", 99)


def test_lexical_record_pickle_and_equality_remain_compatible() -> None:
    original = LexicalRecord(token="repeat", line=2)
    decoded = pickle.loads(pickle.dumps(original))
    assert type(decoded) is LexicalRecord
    assert decoded == original
    assert decoded.as_dict() == original.as_dict()
