"""Pure identity and shape validation of supplied repository-binding packets."""

from __future__ import annotations

import re
from collections.abc import Mapping

from hashmarks.operation_contract import operation_schema

from .providers import source_grammar
from .repository_observation import packet_digest


def _source_member_qualified(row: Mapping[str, object]) -> bool:
    path, revision = row.get("path"), row.get("member_revision")
    return (
        isinstance(path, str)
        and source_grammar(path) == "python"
        and row.get("member_state") == "known-present"
        and row.get("evidence_visibility") == "source"
        and isinstance(revision, str)
        and re.fullmatch("[0-9a-f]{64}", revision) is not None
    )


def _present_span(row: Mapping[str, object]) -> bool:
    identity = row.get("span_identity")
    return (
        _source_member_qualified(row)
        and all(
            row.get(key) == "known-present"
            for key in ("state", "locator_state", "content_state")
        )
        and isinstance(identity, str)
        and re.fullmatch("sha256:[0-9a-f]{64}", identity) is not None
        and type(row.get("byte_length")) is int
    )


def _line_interval(start: object, end: object) -> tuple[int, int] | None:
    if type(start) is int and type(end) is int and 1 <= start <= end < 1 << 63:
        return start, end
    return None


def python_symbol_line_interval(row: Mapping[str, object]) -> tuple[int, int] | None:
    """Qualify the indexed syntax rows covered by a physical LF binding."""
    interval = row.get("python_symbol_lines")
    if (
        row.get("scope") != "lines"
        or not _present_span(row)
        or not isinstance(interval, list)
        or len(interval) != 2
    ):
        return None
    physical = _line_interval(row.get("start_line"), row.get("end_line"))
    syntax = _line_interval(*interval)
    if physical is None or syntax is None:
        return None
    start, end = physical
    first, last = syntax
    byte_length = row.get("byte_length")
    if (
        type(byte_length) is not int
        or first < start
        or not end - start <= last - first < byte_length
    ):
        return None
    return syntax


def _validate_python_span_content(
    row: Mapping[str, object], interval: tuple[int, int]
) -> None:
    locator = row.get("locator_state")
    if locator == "known-present":
        length = row.get("byte_length")
        if (
            not _present_span(row)
            or type(length) is not int
            or length <= interval[1] - interval[0]
        ):
            raise ValueError("unqualified Python symbol-line content")
    elif (
        "span_identity" in row
        or "byte_length" in row
        or row.get("content_state") == "known-present"
        or row.get("state") == "known-present"
    ):
        raise ValueError("unqualified Python symbol-line content")
    if locator == "outside-member" and (
        row.get("state") != "known-absent" or row.get("content_state") != "known-absent"
    ):
        raise ValueError("unqualified Python symbol-line absence")


def _validate_python_coordinates(row: Mapping[str, object]) -> None:
    if "python_symbol_lines" in row and python_symbol_line_interval(row) is None:
        raise ValueError("invalid Python symbol-line witness")
    if row.get("scope") != "python-symbol-lines":
        if "line_basis" in row:
            raise ValueError("unexpected Python symbol-line basis")
        return
    interval = _line_interval(row.get("start_line"), row.get("end_line"))
    if interval is None:
        raise ValueError("invalid Python symbol-line coordinates")
    _validate_python_span_content(row, interval)
    locator = row.get("locator_state")
    if locator in ("known-present", "outside-member"):
        if not _source_member_qualified(row) or row.get("line_basis") not in (
            "python-universal",
            "physical-lf",
        ):
            raise ValueError("invalid Python symbol-line basis")
    elif "line_basis" in row:
        raise ValueError("unexpected Python symbol-line basis")


def _retained_binding_definition_identity(
    row: Mapping[str, object],
) -> str:
    evidence = row.get("evidence")
    dependencies = row.get("dependencies")
    relationships = row.get("relationships")
    if not isinstance(evidence, list) or not isinstance(dependencies, list):
        raise ValueError("retained binding definition inputs malformed")
    for item in evidence:
        if isinstance(item, Mapping):
            _validate_python_coordinates(item)
    relationship_state = (
        relationships.get("state") if isinstance(relationships, Mapping) else None
    )
    relationship_bounds = (
        relationships.get("bounds") if isinstance(relationships, Mapping) else None
    )
    include_relationships = relationship_state != "not-requested"
    definition_payload = {
        "binding_id": row.get("binding_id"),
        "evidence": [
            {
                key: item.get(key)
                for key in ("scope", "path", "start_line", "end_line")
                if key in item
            }
            for item in evidence
            if isinstance(item, Mapping)
        ],
        "dependencies": [
            str(item.get("path") or "")
            for item in dependencies
            if isinstance(item, Mapping)
        ],
        "include_relationships": include_relationships,
        "relationship_limit_per_path": (
            relationship_bounds.get("limit_per_path")
            if include_relationships and isinstance(relationship_bounds, Mapping)
            else None
        ),
    }
    return "sha256:" + packet_digest(
        "hashmarks.repository-evidence-binding-definition.v1",
        definition_payload,
    )


def _validate_retained_binding_row(
    row: Mapping[str, object],
    *,
    name: str,
) -> None:
    binding_payload = {
        key: row.get(key)
        for key in ("binding_id", "evidence", "dependencies", "relationships")
    }
    expected_observation_identity = "sha256:" + packet_digest(
        "hashmarks.repository-evidence-binding-observation.v1",
        binding_payload,
    )
    if row.get("binding_observation_identity") != expected_observation_identity:
        raise ValueError(f"{name} binding observation identity mismatch")
    expected_definition_identity = _retained_binding_definition_identity(row)
    if row.get("binding_definition_identity") != expected_definition_identity:
        raise ValueError(f"{name} binding definition identity mismatch")


def validate_bindings_packet(
    packet: Mapping[str, object],
    *,
    name: str,
) -> None:
    if packet.get("schema") != operation_schema("repository_evidence", "observation"):
        raise ValueError(f"{name} must be a repository evidence bindings packet")
    identity = packet.get("bindings_identity")
    expected_identity = "sha256:" + packet_digest(
        operation_schema("repository_evidence", "observation"),
        {key: value for key, value in packet.items() if key != "bindings_identity"},
    )
    if not isinstance(identity, str) or identity != expected_identity:
        raise ValueError(f"{name} bindings identity mismatch")
    rows = packet.get("bindings")
    if not isinstance(rows, list) or any(not isinstance(row, Mapping) for row in rows):
        raise ValueError(f"{name} bindings must be a list of objects")
    binding_ids = [str(row.get("binding_id") or "") for row in rows]
    if any(not binding_id for binding_id in binding_ids):
        raise ValueError(f"{name} binding_id must not be empty")
    if len(set(binding_ids)) != len(binding_ids):
        raise ValueError(f"{name} contains duplicate binding_id")
    expected_contract = {
        "completeness": {
            "state": "complete",
            "scope": "explicit-declared-evidence",
        },
        "storage": "derived-not-persisted",
        "authority": "repository-intelligence-only",
        "execution_effect": "none",
    }
    mismatched = [
        field
        for field, expected in expected_contract.items()
        if packet.get(field) != expected
    ]
    if mismatched:
        raise ValueError(f"{name} {mismatched[0]} contract mismatch")
    for row in rows:
        _validate_retained_binding_row(row, name=name)
