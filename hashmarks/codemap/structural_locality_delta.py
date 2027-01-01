"""Pure comparison of caller-supplied structural-locality observations."""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from typing import TypeGuard

from hashmarks.operation_contract import operation_response
from hashmarks.paths import is_canonical_member_path

from .structural_caller_delta import caller_delta
from .structural_locality_model import (
    EXPLICIT_SYNC_REASON,
    LOCALITY_DELTA_SCHEMA,
    LOCALITY_SCHEMA,
    locality_identity,
    locality_measurement_identity,
    locality_node_span,
)


def _qualified_digest(value: object) -> TypeGuard[str]:
    return (
        isinstance(value, str)
        and re.fullmatch(r"sha256:[0-9a-f]{64}", value) is not None
    )


def _matching_text(left: object, right: object) -> bool:
    return isinstance(left, str) and bool(left.strip()) and left == right


def _current_endpoint(freshness: object) -> bool:
    if not isinstance(freshness, Mapping) or freshness.get("state") != "current":
        return False
    stale = freshness.get("stale")
    if freshness.get("basis") == "explicit-sync":
        # A legacy sync-attempt label alone cannot prove that discovery had no skips.
        return (stale is None or stale is False) and freshness.get(
            "reason"
        ) == EXPLICIT_SYNC_REASON
    return stale is False


def _parser_provenance_fields(packet: Mapping[str, object]) -> dict[str, str] | None:
    provenance = packet.get("parser_provenance")
    if not isinstance(provenance, Mapping) or set(provenance) != {
        "python_grammar",
        "parser_configuration_identity",
    }:
        return None
    grammar = provenance["python_grammar"]
    identity = provenance["parser_configuration_identity"]
    if (
        not isinstance(grammar, str)
        or len(grammar) > 256
        or re.fullmatch(
            r"hashmarks\.python-source\.v[1-9][0-9]*:[A-Za-z0-9_-]+:[0-9]+\.[0-9]+\.[0-9]+",
            grammar,
        )
        is None
    ):
        return None
    if not _qualified_digest(identity):
        return None
    return {"python_grammar": grammar, "parser_configuration_identity": identity}


def _parser_provenance_qualified(packet: Mapping[str, object]) -> bool:
    provenance = _parser_provenance_fields(packet)
    bounds = packet.get("bounds")
    if provenance is None or not isinstance(bounds, Mapping):
        return False
    if not all(isinstance(key, str) for key in bounds):
        return False
    try:
        measured = locality_measurement_identity(bounds, provenance)
    except (TypeError, ValueError):
        return False
    return packet.get("measurement_configuration_identity") == measured


def _packet_identity_valid(packet: Mapping[str, object]) -> bool:
    identity = packet.get("evidence_identity")
    if not isinstance(identity, str) or not identity:
        return False
    semantic = {
        str(key): value for key, value in packet.items() if key != "evidence_identity"
    }
    try:
        return identity == locality_identity(semantic)
    except (TypeError, ValueError):
        # A caller-supplied non-JSON object cannot have this content identity.
        return False


def _declaration_spans_valid(packet: Mapping[str, object]) -> bool:
    nodes = packet.get("nodes")
    return (
        isinstance(nodes, list)
        and bool(nodes)
        and all(
            isinstance(node, Mapping) and locality_node_span(node) is not None
            for node in nodes
        )
    )


def _delta_incomparability_reasons(
    before: Mapping[str, object], after: Mapping[str, object]
) -> list[str]:
    checks = (
        ("before-schema", before.get("schema") == LOCALITY_SCHEMA),
        ("after-schema", after.get("schema") == LOCALITY_SCHEMA),
        ("before-provider", before.get("provider") == "hashmarks"),
        ("after-provider", after.get("provider") == "hashmarks"),
        (
            "provider-version",
            _matching_text(
                before.get("provider_version"), after.get("provider_version")
            ),
        ),
        (
            "provider-implementation",
            _qualified_digest(before.get("provider_implementation_identity"))
            and before.get("provider_implementation_identity")
            == after.get("provider_implementation_identity"),
        ),
        ("before-evidence-identity", _packet_identity_valid(before)),
        ("after-evidence-identity", _packet_identity_valid(after)),
        ("before-declaration-spans", _declaration_spans_valid(before)),
        ("after-declaration-spans", _declaration_spans_valid(after)),
        ("target", _matching_text(before.get("target"), after.get("target"))),
        (
            "before-repository-identity",
            _qualified_digest(before.get("repository_identity")),
        ),
        (
            "after-repository-identity",
            _qualified_digest(after.get("repository_identity")),
        ),
        (
            "measurement-configuration",
            before.get("measurement_configuration_identity")
            == after.get("measurement_configuration_identity"),
        ),
        (
            "repository-state-not-distinct",
            before.get("repository_identity") != after.get("repository_identity"),
        ),
    )
    issues = [label for label, valid in checks if not valid]
    qualified = {
        label: _parser_provenance_qualified(packet)
        for label, packet in (("before", before), ("after", after))
    }
    issues.extend(
        f"{label}-parser-provenance-unqualified"
        for label, valid in qualified.items()
        if not valid
    )
    if (
        all(qualified.values())
        and before["parser_provenance"] != after["parser_provenance"]
    ):
        issues.append("parser-configuration-changed")
    for label, packet in (("before", before), ("after", after)):
        if not _current_endpoint(packet.get("freshness")):
            issues.append(f"{label}-freshness")
        if not isinstance(packet.get("evidence_identity"), str):
            issues.append(f"{label}-identity")
    return issues


def _counted_inventory(
    packet: Mapping[str, object], entries: object, count_key: str
) -> set[str] | None:
    """Only an explicit, duplicate-free list can witness zero or more members."""
    dimensions = packet.get("dimensions")
    if not isinstance(dimensions, Mapping) or not isinstance(entries, list):
        return None
    count = dimensions.get(count_key)
    if type(count) is not int or count != len(entries):
        return None
    members: set[str] = set()
    for entry in entries:
        if not isinstance(entry, str) or not entry.strip() or entry in members:
            return None
        members.add(entry)
    return members


def _symbol_inventory(packet: Mapping[str, object]) -> set[str] | None:
    rows = packet.get("nodes")
    if not isinstance(rows, list) or not rows:
        return None
    ids = [row.get("symbol_id") if isinstance(row, Mapping) else None for row in rows]
    return _counted_inventory(packet, ids, "symbol_count")


def _verifier_inventory(packet: Mapping[str, object]) -> set[str] | None:
    paths = _counted_inventory(
        packet, packet.get("verification_paths"), "verifier_file_count"
    )
    if paths is None:
        return None
    if "verification_path_reasons" in packet:
        reasons = packet["verification_path_reasons"]
        if not isinstance(reasons, list) or len(reasons) != len(paths):
            return None
    return paths if all(map(is_canonical_member_path, paths)) else None


def _inventory_changes(
    before: set[str] | None,
    after: set[str] | None,
    *,
    inventory: tuple[str, str],
    dimensions: dict[str, int],
    unqualified_counts: set[str],
    issues: list[str],
) -> tuple[list[str], list[str]]:
    name, count_key = inventory
    # This owner qualifies its count against the inventory's actual members.
    # Other counters remain independently qualified by the dimension owner.
    unqualified_counts.discard(count_key)
    if before is None:
        issues.append(f"before-{name}-inventory")
    if after is None:
        issues.append(f"after-{name}-inventory")
    if before is None or after is None:
        # Withhold the unsupported count as well as additions and removals.
        dimensions.pop(count_key, None)
        return [], []
    return sorted(after - before), sorted(before - after)


def _integer_dimension_delta(
    before: object, after: object
) -> tuple[dict[str, int], set[str], bool]:
    if not isinstance(before, Mapping) or not isinstance(after, Mapping):
        return {}, set(), False
    before_keys = {key for key in before if isinstance(key, str)}
    after_keys = {key for key in after if isinstance(key, str)}
    shape_valid = (
        bool(before)
        and bool(after)
        and len(before_keys) == len(before)
        and len(after_keys) == len(after)
    )
    unqualified = before_keys ^ after_keys
    delta: dict[str, int] = {}
    for key in sorted(before_keys & after_keys):
        left, right = before[key], after[key]
        if type(left) is not int or type(right) is not int or left < 0 or right < 0:
            unqualified.add(key)
        else:
            delta[key] = right - left
    return delta, unqualified, shape_valid


def _native_relation_evidence(
    packet: Mapping[str, object],
) -> tuple[set[str], set[tuple[str, str, str, str, str]], bool]:
    raw = packet.get("native_semantic_relationships")
    if not isinstance(raw, Mapping) or raw.get("truncated") is not False:
        return set(), set(), False
    producers = raw.get("producer_bindings")
    rows = raw.get("relationships")
    if not isinstance(producers, list) or not isinstance(rows, list):
        return set(), set(), False
    keys: set[tuple[str, str, str, str, str]] = set()
    for row in rows:
        if not isinstance(row, Mapping) or any(
            not isinstance(row.get(key), (str, int)) or isinstance(row.get(key), bool)
            for key in ("producer", "source_symbol", "kind", "target_symbol", "line")
        ):
            return set(), set(), False
        keys.add(
            (
                str(row["producer"]),
                str(row["source_symbol"]),
                str(row["kind"]),
                str(row["target_symbol"]),
                str(row["line"]),
            )
        )
    return {str(value) for value in producers}, keys, True


def _native_relationship_delta(
    before: Mapping[str, object],
    after: Mapping[str, object],
    endpoint_issues: Sequence[str],
) -> dict[str, object]:
    before_producers, before_relations, before_valid = _native_relation_evidence(before)
    after_producers, after_relations, after_valid = _native_relation_evidence(after)
    reasons = []
    if endpoint_issues:
        reasons.append("structural-endpoints-incomparable")
    if not before_valid:
        reasons.append("before-relationship-observation-incomplete")
    if not after_valid:
        reasons.append("after-relationship-observation-incomplete")
    if not before_producers or before_producers != after_producers:
        reasons.append("producer-bindings-differ-or-unobserved")
    comparable = not reasons
    return {
        "native_relationships_comparable": comparable,
        "native_relationships_incomparability_reasons": sorted(set(reasons)),
        "native_relationships_added": sorted(after_relations - before_relations)
        if comparable
        else [],
        "native_relationships_removed": sorted(before_relations - after_relations)
        if comparable
        else [],
    }


@operation_response("structural_locality_delta")
def structural_locality_delta(
    before: Mapping[str, object], after: Mapping[str, object]
) -> dict[str, object]:
    """Compare two structural-locality packets without interpreting the tradeoff."""
    issues = _delta_incomparability_reasons(before, after)
    dimension_delta, unqualified_counts, dimension_shape_valid = (
        _integer_dimension_delta(before.get("dimensions"), after.get("dimensions"))
    )
    introduced, removed = _inventory_changes(
        _symbol_inventory(before),
        _symbol_inventory(after),
        inventory=("symbol", "symbol_count"),
        dimensions=dimension_delta,
        unqualified_counts=unqualified_counts,
        issues=issues,
    )
    verifiers_added, verifiers_removed = _inventory_changes(
        _verifier_inventory(before),
        _verifier_inventory(after),
        inventory=("verifier", "verifier_file_count"),
        dimensions=dimension_delta,
        unqualified_counts=unqualified_counts,
        issues=issues,
    )
    if not dimension_shape_valid or unqualified_counts:
        issues.append("dimensions")
    native_delta = _native_relationship_delta(before, after, issues)
    # No comparable producer at either endpoint means no absence claim.
    semantic = {
        "schema": LOCALITY_DELTA_SCHEMA,
        "target": before.get("target"),
        "before_evidence_identity": before.get("evidence_identity"),
        "after_evidence_identity": after.get("evidence_identity"),
        "before_repository_identity": before.get("repository_identity"),
        "after_repository_identity": after.get("repository_identity"),
        "measurement_configuration_identity": before.get(
            "measurement_configuration_identity"
        ),
        "comparable": not issues,
        "incomparability_reasons": sorted(set(issues)),
        "introduced_symbol_ids": introduced,
        "removed_symbol_ids": removed,
        "dimension_delta": dimension_delta,
        "verification_paths_added": verifiers_added,
        "verification_paths_removed": verifiers_removed,
        "caller_delta": caller_delta(before, after, issues),
        **native_delta,
        "claims": {
            "architectural_improvement": False,
            "refactor_recommendation": False,
            "consumer_policy_applied": False,
        },
    }
    return {**semantic, "evidence_identity": locality_identity(semantic)}
