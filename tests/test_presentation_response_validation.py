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


@pytest.mark.parametrize(
    ("op", "mode", "format"),
    [
        ("find", None, "none"),
        ("task_evidence", "initial", "none"),
        ("find", None, "compact"),
    ],
)
def test_print_operation_delegates_validation_to_presentation_response(
    monkeypatch: pytest.MonkeyPatch,
    op: str,
    mode: str | None,
    format: str,
) -> None:
    printed: list[object] = []
    monkeypatch.setattr(
        repository_cli, "_print", lambda value, **kw: printed.append(value)
    )
    packet = _packet() if op == "find" else {"schema": operation_schema(op, mode)}
    with patch.object(
        response_module,
        "validate_operation_response",
        wraps=response_module.validate_operation_response,
    ) as validate:
        monkeypatch.setattr(repository_cli, "validate_operation_response", validate)
        repository_cli._print_operation(op, packet, mode=mode, presentation=format)
    validate.assert_called_once_with(op, packet, mode=mode)
    assert len(printed) == 1
    if format == "none":
        assert printed == [packet]
    else:
        envelope = printed[0]
        assert isinstance(envelope, dict) and envelope["result"] is packet


def test_long_task_evidence_presentation_advertises_shorter_requests() -> None:
    packet = {
        "schema": operation_schema("task_evidence"),
        "retrieval": {"results": []},
        "ownership": {},
        "verification": {},
    }
    response = presentation_response("task_evidence", packet, format="compact")
    assert "initial" in str(response["shorter_request"])
    assert "first_look" in str(response["shorter_request"])

    assert "shorter_request" not in presentation_response(
        "task_evidence", packet, format="none"
    )


def test_invalid_cli_results_never_reach_output(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        repository_cli,
        "_print",
        lambda *a, **kw: pytest.fail("invalid result was printed"),
    )
    with pytest.raises(RuntimeError, match="non-object"):
        repository_cli._print_operation("find", MappingProxyType(_packet()))
    with pytest.raises(ValueError, match="unknown Hashmarks operation mode"):
        repository_cli._print_operation("find", _packet(), mode="unsupported")
    with pytest.raises(RuntimeError, match="schema drift"):
        repository_cli._print_operation("task_evidence", _packet(), mode="initial")


def test_cli_checks_python_unicode_on_the_native_packet() -> None:
    packet = {
        "schema": operation_schema("source"),
        "ambiguous": True,
        "matches": [{"path": "piñata.py"}],
    }
    with patch.object(repository_cli, "_print") as emit:
        repository_cli._print_operation("source", packet, presentation="compact")
    assert emit.call_args.kwargs["printable_unicode"] is True
    assert emit.call_args.args[0]["result"] is packet
