from __future__ import annotations

from types import MappingProxyType
from unittest.mock import patch

import pytest

import hashmarks.evidence_presentation_response as response_module
import hashmarks.repository_cli as repository_cli
from hashmarks.evidence_presentation_response import presentation_response
from hashmarks.operation_contract import operation_schema


def _packet() -> dict[str, object]:
    return {"schema": operation_schema("find"), "results": []}


def test_presentation_response_validates_once_for_each_format() -> None:
    for format in ("none", "compact", "text"):
        with patch.object(
            response_module,
            "validate_operation_response",
            wraps=response_module.validate_operation_response,
        ) as validate:
            response = presentation_response("find", _packet(), format=format)
        assert validate.call_count == 1
        if format == "none":
            assert response["schema"] == operation_schema("find")
        else:
            assert response["result"] == _packet()


def test_non_dict_mapping_cannot_bypass_strict_dict_check() -> None:
    with pytest.raises(RuntimeError, match="non-object response"):
        presentation_response("find", MappingProxyType(_packet()))


def test_wrong_schema_fails_before_output() -> None:
    with pytest.raises(RuntimeError, match="schema drift"):
        presentation_response("find", {"schema": "hashmarks.find.v999", "results": []})


def test_print_operation_delegates_validation_to_presentation_response(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    printed: list[object] = []
    monkeypatch.setattr(
        repository_cli, "_print", lambda value, **kw: printed.append(value)
    )
    with patch.object(
        response_module,
        "validate_operation_response",
        wraps=response_module.validate_operation_response,
    ) as validate:
        repository_cli._print_operation("find", _packet())
    assert validate.call_count == 1
    assert printed == [_packet()]
