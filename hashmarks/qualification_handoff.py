"""Pure native qualification handoff validation.

Validating a supplied handoff is structural only: it never collects tests,
loads developer selection or economics, or re-proves repository binding.
Minting and rebinding handoffs live in `qualification_units`.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Mapping, Sequence
from typing import TypedDict

from .validation_inputs import require_mapping_for_validation

MEMBERSHIP_SCHEMA = "hashmarks.test-shard-membership.v1"
ALLOWED_KINDS = frozenset(
    {"release-correctness", "process-sensitive", "empirical-benchmark"}
)


class NativeHandoffValidation(TypedDict):
    valid: bool
    reasons: list[str]
    handoff_identity: str | None
    authority: str


UNIT_SCHEMA = "hashmarks.qualification-owner-unit.v2"
HANDOFF_SCHEMA = "hashmarks.native-qualification-handoff.v1"

_EXECUTION_FORBIDDEN = frozenset(
    {
        "timeout",
        "timeout_seconds",
        "deadline",
        "retry",
        "retry_count",
        "workers",
        "worker_count",
        "concurrency",
        "schedule",
        "command",
        "argv",
        "process_id",
        "machine",
        "executor",
    }
)
_SHA256_IDENTITY = re.compile(r"^sha256:[0-9a-f]{64}$")
_REPOSITORY_IDENTITY = re.compile(r"^sha256:[0-9a-f]{64}:[0-9]+$")
_UNIT_REQUIRED_FIELDS = frozenset(
    {
        "schema",
        "name",
        "kind",
        "nodeids",
        "membership_identity",
        "classification_identity",
        "preferred_granularity",
        "execution_authority",
        "result_authority",
        "certification_authority",
        "may_regroup",
        "unit_identity",
    }
)
_HANDOFF_REQUIRED_FIELDS = frozenset(
    {
        "schema",
        "producer",
        "repository_identity",
        "membership_identity",
        "classification_identity",
        "classification_policy_identity",
        "plan_identity",
        "units",
        "provenance",
        "execution_authority",
        "result_authority",
        "certification_authority",
        "may_regroup",
        "handoff_identity",
    }
)
_EXTERNAL_AUTHORITY_FIELDS = (
    "execution_authority",
    "result_authority",
    "certification_authority",
)


def _canonical_bytes(value: Mapping[str, object]) -> bytes:
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode("utf-8")


def _identity(domain: str, value: Mapping[str, object]) -> str:
    digest = hashlib.sha256(domain.encode("utf-8") + b"\0" + _canonical_bytes(value))
    return "sha256:" + digest.hexdigest()


def _node_file(nodeid: str) -> str:
    return nodeid.split("::", 1)[0]


def _packet_identity(domain: str, value: Mapping[str, object]) -> str:
    digest = hashlib.sha256()
    digest.update(domain.encode("utf-8"))
    digest.update(b"\0")
    digest.update(_canonical_bytes(value))
    return "sha256:" + digest.hexdigest()


def node_membership_identity(nodeids: Sequence[str]) -> str:
    """Return a grouping-independent identity for one exact test-node membership set."""
    if isinstance(nodeids, (str, bytes)) or not nodeids:
        raise ValueError("nodeids must be a nonempty sequence")
    normalized: list[str] = []
    seen: set[str] = set()
    for nodeid in nodeids:
        if not isinstance(nodeid, str) or not nodeid.strip():
            raise ValueError("nodeids must be nonblank strings")
        if nodeid in seen:
            raise ValueError(f"nodeids contain duplicate member: {nodeid}")
        seen.add(nodeid)
        normalized.append(nodeid)
    payload: dict[str, object] = {
        "schema": MEMBERSHIP_SCHEMA,
        "nodeids": sorted(normalized),
    }
    return _packet_identity(MEMBERSHIP_SCHEMA, payload)


def _forbidden_execution_fields(value: object) -> list[str]:
    found: list[str] = []
    if isinstance(value, Mapping):
        for key, child in value.items():
            key_text = str(key)
            if key_text in _EXECUTION_FORBIDDEN:
                found.append(key_text)
            found.extend(_forbidden_execution_fields(child))
    elif isinstance(value, list):
        for child in value:
            found.extend(_forbidden_execution_fields(child))
    return found


def _valid_sha256_identity(value: object) -> bool:
    return isinstance(value, str) and _SHA256_IDENTITY.fullmatch(value) is not None


def _producer_reasons(producer: object) -> list[str]:
    if not isinstance(producer, Mapping):
        return ["invalid-qualification-producer"]
    reasons: list[str] = []
    if set(producer) != {"name", "version", "implementation_identity"}:
        reasons.append("qualification-producer-fields-mismatch")
    if producer.get("name") != "hashmarks":
        reasons.append("invalid-qualification-producer-name")
    if (
        not isinstance(producer.get("version"), str)
        or not str(producer.get("version")).strip()
    ):
        reasons.append("invalid-qualification-producer-version")
    if not _valid_sha256_identity(producer.get("implementation_identity")):
        reasons.append("invalid-qualification-producer-implementation-identity")
    try:
        _canonical_bytes(producer)
    except (TypeError, ValueError):
        reasons.append("qualification-producer-not-canonical-json")
    return reasons


def _unit_header_reasons(
    unit: Mapping[str, object],
) -> tuple[list[str], object, object, object]:
    reasons: list[str] = []
    if set(unit) != _UNIT_REQUIRED_FIELDS:
        reasons.append("qualification-unit-fields-mismatch")
    if unit.get("schema") != UNIT_SCHEMA:
        reasons.append("unsupported-qualification-unit-schema")
    name = unit.get("name")
    if not isinstance(name, str) or not name.strip():
        reasons.append("invalid-qualification-unit-name")
    kind = unit.get("kind")
    if kind not in ALLOWED_KINDS:
        reasons.append("invalid-qualification-unit-kind")
    preferred = unit.get("preferred_granularity")
    if preferred not in {"file", "singleton"}:
        reasons.append("invalid-qualification-unit-granularity")
    if (
        kind in {"process-sensitive", "empirical-benchmark"}
        and preferred != "singleton"
    ):
        reasons.append("qualification-unit-isolation-mismatch")
    return reasons, name, kind, preferred


def _unit_nodeid_reasons(
    unit: Mapping[str, object],
) -> tuple[list[str], list[str]]:
    reasons: list[str] = []
    nodeids = unit.get("nodeids")
    if (
        not isinstance(nodeids, list)
        or not nodeids
        or not all(isinstance(nodeid, str) and nodeid for nodeid in nodeids)
    ):
        return ["invalid-qualification-unit-nodeids"], []

    normalized = list(nodeids)
    if normalized != sorted(set(normalized)):
        reasons.append("noncanonical-qualification-unit-nodeids")
    try:
        membership = node_membership_identity(normalized)
    except ValueError:
        membership = None
        reasons.append("invalid-qualification-unit-nodeids")
    if unit.get("membership_identity") != membership:
        reasons.append("qualification-unit-membership-identity-mismatch")
    return reasons, normalized


def _unit_classification_reasons(
    unit: Mapping[str, object],
    classification_identity: object | None,
) -> list[str]:
    reasons: list[str] = []
    unit_classification = unit.get("classification_identity")
    if not _valid_sha256_identity(unit_classification):
        reasons.append("invalid-qualification-unit-classification-identity")
    if (
        classification_identity is not None
        and unit_classification != classification_identity
    ):
        reasons.append("qualification-unit-classification-identity-mismatch")
    return reasons


def _unit_shape_reasons(
    *,
    name: object,
    kind: object,
    preferred: object,
    nodeids: list[str],
) -> list[str]:
    reasons: list[str] = []
    if preferred == "singleton" and nodeids:
        if len(nodeids) != 1 or name != f"{kind}:{nodeids[0]}":
            reasons.append("qualification-unit-singleton-shape-mismatch")
    if preferred == "file" and nodeids:
        files = {_node_file(nodeid) for nodeid in nodeids}
        if (
            kind != "release-correctness"
            or len(files) != 1
            or name != f"release-correctness:{next(iter(files))}"
        ):
            reasons.append("qualification-unit-file-shape-mismatch")
    return reasons


def _unit_authority_reasons(unit: Mapping[str, object]) -> list[str]:
    reasons = [
        f"qualification-unit-{field.replace('_', '-')}-must-be-external"
        for field in _EXTERNAL_AUTHORITY_FIELDS
        if unit.get(field) != "external"
    ]
    if unit.get("may_regroup") is not True:
        reasons.append("qualification-unit-may-regroup-must-be-true")
    if _forbidden_execution_fields(unit):
        reasons.append("qualification-unit-execution-policy-present")
    return reasons


def _unit_identity_reasons(unit: Mapping[str, object]) -> list[str]:
    payload = {key: value for key, value in unit.items() if key != "unit_identity"}
    reasons: list[str] = []
    try:
        expected = _identity(UNIT_SCHEMA, payload)
    except (TypeError, ValueError):
        expected = None
        reasons.append("qualification-unit-not-canonical-json")
    if expected is None or unit.get("unit_identity") != expected:
        reasons.append("qualification-unit-identity-mismatch")
    return reasons


def _unit_reasons(
    unit: object,
    *,
    classification_identity: object | None = None,
) -> list[str]:
    if not isinstance(unit, Mapping):
        return ["invalid-qualification-unit"]
    reasons, name, kind, preferred = _unit_header_reasons(unit)
    nodeid_reasons, nodeids = _unit_nodeid_reasons(unit)
    reasons.extend(nodeid_reasons)
    reasons.extend(_unit_classification_reasons(unit, classification_identity))
    reasons.extend(
        _unit_shape_reasons(
            name=name,
            kind=kind,
            preferred=preferred,
            nodeids=nodeids,
        )
    )
    reasons.extend(_unit_authority_reasons(unit))
    reasons.extend(_unit_identity_reasons(unit))
    return reasons


def _handoff_shape_reasons(handoff: Mapping[str, object]) -> list[str]:
    reasons: list[str] = []
    if handoff.get("schema") != HANDOFF_SCHEMA:
        reasons.append("unsupported-handoff-schema")
    payload = {
        key: value for key, value in handoff.items() if key != "handoff_identity"
    }
    try:
        expected = _identity(HANDOFF_SCHEMA, payload)
    except (TypeError, ValueError):
        reasons.append("handoff-not-canonical-json")
        expected = None
    if expected is None or handoff.get("handoff_identity") != expected:
        reasons.append("handoff-identity-mismatch")
    return reasons


def _handoff_provenance_reasons(handoff: Mapping[str, object]) -> list[str]:
    producer = handoff.get("producer")
    provenance = handoff.get("provenance")
    producer_identity = (
        producer.get("implementation_identity")
        if isinstance(producer, Mapping)
        else None
    )
    reasons: list[str] = []
    if not isinstance(producer_identity, str) or not producer_identity.startswith(
        "sha256:"
    ):
        reasons.append("missing-producer-implementation-identity")
    if not isinstance(provenance, Mapping):
        return [*reasons, "missing-handoff-provenance"]
    checks = (
        ("producer_implementation_identity", producer_identity),
        ("repository_identity", handoff.get("repository_identity")),
        ("membership_identity", handoff.get("membership_identity")),
        ("classification_identity", handoff.get("classification_identity")),
        (
            "classification_policy_identity",
            handoff.get("classification_policy_identity"),
        ),
        ("plan_identity", handoff.get("plan_identity")),
    )
    reasons.extend(
        f"provenance-{field}-mismatch"
        for field, expected_value in checks
        if provenance.get(field) != expected_value
    )
    return reasons


def _handoff_authority_reasons(handoff: Mapping[str, object]) -> list[str]:
    fields = ("execution_authority", "result_authority", "certification_authority")
    reasons = [
        f"{field.replace('_', '-')}-must-be-external"
        for field in fields
        if handoff.get(field) != "external"
    ]
    if handoff.get("may_regroup") is not True:
        reasons.append("may-regroup-must-be-true")
    return reasons


def _handoff_identity(handoff: Mapping[str, object]) -> str | None:
    payload = {
        key: value for key, value in handoff.items() if key != "handoff_identity"
    }
    try:
        return _identity(HANDOFF_SCHEMA, payload)
    except (TypeError, ValueError):
        return None


def _handoff_content_reasons(handoff: Mapping[str, object]) -> list[str]:
    reasons: list[str] = []
    if set(handoff) != _HANDOFF_REQUIRED_FIELDS:
        reasons.append("handoff-fields-mismatch")
    reasons.extend(_producer_reasons(handoff.get("producer")))
    repository_identity = handoff.get("repository_identity")
    if not isinstance(repository_identity, str) or not _REPOSITORY_IDENTITY.fullmatch(
        repository_identity
    ):
        reasons.append("invalid-qualification-repository-identity")
    classification_identity = handoff.get("classification_identity")
    if not _valid_sha256_identity(classification_identity):
        reasons.append("invalid-qualification-classification-identity")
    if not _valid_sha256_identity(handoff.get("classification_policy_identity")):
        reasons.append("invalid-qualification-classification-policy-identity")
    if not _valid_sha256_identity(handoff.get("plan_identity")):
        reasons.append("invalid-qualification-plan-identity")
    reasons.extend(
        _handoff_unit_reasons(
            handoff,
            classification_identity=classification_identity,
        )
    )
    return reasons


def _handoff_unit_reasons(
    handoff: Mapping[str, object],
    *,
    classification_identity: object,
) -> list[str]:
    units = handoff.get("units")
    if not isinstance(units, list) or not units:
        return ["invalid-qualification-units"]

    reasons: list[str] = []
    nodeids: list[str] = []
    for unit in units:
        reasons.extend(
            _unit_reasons(unit, classification_identity=classification_identity)
        )
        if isinstance(unit, Mapping) and isinstance(unit.get("nodeids"), list):
            nodeids.extend(
                str(nodeid) for nodeid in unit["nodeids"] if isinstance(nodeid, str)
            )
    try:
        membership = node_membership_identity(nodeids)
    except ValueError:
        membership = None
    if handoff.get("membership_identity") != membership:
        reasons.append("qualification-membership-identity-mismatch")
    return reasons


def validate_native_qualification_handoff(
    handoff: object,
) -> NativeHandoffValidation:
    handoff, root_reasons = require_mapping_for_validation(
        handoff, reason="invalid-qualification-handoff"
    )
    expected = _handoff_identity(handoff)
    reasons = [
        *root_reasons,
        *_handoff_shape_reasons(handoff),
        *_handoff_provenance_reasons(handoff),
        *_handoff_authority_reasons(handoff),
        *_handoff_content_reasons(handoff),
    ]
    return {
        "valid": not reasons,
        "reasons": list(dict.fromkeys(reasons)),
        "handoff_identity": expected,
        "authority": "consumer-validation-only",
    }
