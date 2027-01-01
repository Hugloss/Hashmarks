"""Loss-disclosed agent projection of one native exact-member observation."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from hashmarks.operation_contract import operation_schema, validate_operation_response


def _fields(row: Mapping[str, Any], *names: str) -> dict[str, Any]:
    return {key: row[key] for key in names if key in row}


def _direct_call(row: Mapping[str, Any]) -> dict[str, object]:
    result = _fields(
        row, "line", "target_text", "confidence", "resolution", "binding_limitation"
    )
    if row["resolved_symbol_id"] is not None:
        result["resolved_symbol_id"] = row["resolved_symbol_id"]
    else:
        result.update(
            _fields(
                row, "candidate_symbol_ids", "candidate_ids_omitted", "candidate_search"
            )
        )
    return result


def _unresolved_caller(row: Mapping[str, Any], target: str) -> dict[str, object]:
    candidates = row["candidate_symbol_ids"]
    alternatives = [candidate for candidate in candidates if candidate != target]
    return {
        **_fields(
            row,
            "path",
            "line",
            "source",
            "target",
            "candidate_search",
            "binding_limitation",
        ),
        "target_in_native_candidate_ids": target in candidates,
        "other_candidate_ids": alternatives[:2],
        "other_candidate_ids_omitted": max(0, len(alternatives) - 2),
    }


def _test_witnesses(group: Mapping[str, Any]) -> dict[str, object]:
    navigation = group["file_import_witnesses"]
    result = {
        "test_selection_authority": False,
        "exact_test_callers": group["exact_test_callers"],
        "file_import_witnesses": {
            **_fields(
                navigation,
                "completeness",
                "negative_evidence_admissible",
                "observed_test_count",
                "omitted_test_count",
                "root_test_paths",
            ),
            "tests": [
                _fields(row, "path", "root", "import_distance", "relationship_distance")
                for row in navigation["tests"]
            ],
            "import_chain_details_omitted": True,
        },
    }
    if mentions := group.get("definition_option_test_mentions"):
        result["definition_option_test_mentions"] = {
            **_fields(
                mentions,
                "coverage",
                "anchors",
                "source_freshness",
                "observed_all_path_spellings",
                "omissions",
                "negative_evidence_admissible",
                "test_selection_authority",
            ),
            "shown_test_mentions": [
                _fields(
                    row,
                    "literal",
                    "path",
                    "line",
                    "column",
                    "enclosing_symbol",
                    "quoted_spelling",
                )
                for row in mentions["shown_test_mentions"]
            ],
        }
    if definition := group.get("test_definition"):
        result["test_definition"] = definition
    return result


def structural_member_brief(packet: object) -> dict[str, object]:
    """Retain the source bodies and positive locators; omit redundant receipts."""
    full = validate_operation_response("structural_locality", packet, mode="member")
    direct: Any = full["direct_calls"]
    unresolved: Any = full["unresolved_caller_candidates"]
    definition: Any = full["definition"]
    related = full["related_tests"]
    if not isinstance(related, Mapping):
        raise RuntimeError("invalid native member test evidence")
    result = {
        "schema": operation_schema("structural_locality", "member-brief"),
        **_fields(
            full,
            "target",
            "target_source_identity",
            "freshness",
            "bounds",
            "caller_reference_bound_complete",
            "caller_reference_incomplete_reasons",
            "negative_evidence_admissible",
            "ownership_authority",
            "execution_authority",
        ),
        "source_schema": full["schema"],
        "source_evidence_identity": full["evidence_identity"],
        "portable_baseline": False,
        "coverage": "projection-only-bounded-member",
        "full_result_mode": "member",
        "details_omitted": [
            "repeated-definition-locators",
            "resolved-call-candidate-search",
            "unresolved-caller-candidate-tails",
            "test-import-chains",
            "option-occurrence-receipt-identities",
        ],
        "definition": _fields(
            definition,
            "state",
            "reason",
            "lines",
            "member_revision",
            "content",
            "content_complete",
            "content_omitted",
            "estimated_tokens",
            "signature",
            "signature_preview",
            "signature_truncated",
            "content_scope",
            "decorator_context",
        ),
        "direct_calls": {
            **direct,
            "shown": [_direct_call(row) for row in direct["shown"]],
        },
        "exact_callers": full["exact_callers"],
        "unresolved_caller_candidates": {
            **unresolved,
            "shown": [
                _unresolved_caller(row, str(full["target"]))
                for row in unresolved["shown"]
            ],
        },
        "related_tests": _test_witnesses(related),
    }
    if "possible_references" in full:
        result.update(_fields(full, "possible_references", "reference_basis"))
    return result
