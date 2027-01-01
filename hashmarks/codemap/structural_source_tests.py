"""Loss-disclosed source and test focus over an existing native member brief."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from hashmarks.operation_contract import operation_schema, validate_operation_response


def _fields(row: Mapping[str, Any], *names: str) -> dict[str, Any]:
    return {key: row[key] for key in names if key in row}


def _focused_witness_excerpt(witness: Mapping[str, Any]) -> dict[str, Any]:
    if witness.get("state") != "observed":
        return dict(witness)
    anchor = witness["line_anchor"]
    rows = []
    for row in witness["context_excerpt"]:
        item = _fields(row, "line", "text")
        if row["start_column"] != 1:
            item["start_column"] = row["start_column"]
        item.update(
            {key: row[key] for key in ("truncated_left", "truncated_right") if row[key]}
        )
        rows.append(item)
    return {
        "state": "observed",
        "coverage": "bounded-line-context-not-full-test",
        **_fields(anchor, "line_bytes", "matching_physical_lines"),
        "context_excerpt": rows,
        "basis": "parent path/revision/witness_line; column 1 and no truncation unless shown",
        "exact_line_receipt_omitted": True,
        "negative_evidence_admissible": False,
        "execution_authority": False,
    }


def _definition(row: Mapping[str, Any]) -> dict[str, Any]:
    result = _fields(
        row,
        "state",
        "reason",
        "lines",
        "member_revision",
        "content",
        "content_complete",
        "content_omitted",
        "content_scope",
        "decorator_context",
        "path",
        "qualname",
        "basis",
        "witness_line",
        "witness_excerpt",
        "test_selection_authority",
        "execution_authority",
    )
    if excerpt := row.get("witness_excerpt"):
        result["witness_excerpt"] = _focused_witness_excerpt(excerpt)
    if not row.get("content_complete"):
        result.update(
            _fields(row, "signature", "signature_preview", "signature_truncated")
        )
    return result


def _tests(group: Mapping[str, Any]) -> dict[str, Any]:
    navigation = group["file_import_witnesses"]
    result = {
        "test_selection_authority": False,
        "exact_test_callers": group["exact_test_callers"],
        "file_import_witnesses": _fields(
            navigation,
            "completeness",
            "negative_evidence_admissible",
            "observed_test_count",
            "omitted_test_count",
            "root_test_paths",
            "import_chain_details_omitted",
            "tests",
        ),
    }
    if definition := group.get("test_definition"):
        result["test_definition"] = _definition(definition)
        if (
            definition.get("content_complete")
            and definition.get("basis") == "exact-static-caller"
        ):
            # A complete test body is a stronger positive witness than merely
            # importing the file. Preserve exact test callers and explicitly
            # count the omitted weaker path leads.
            visible = result["file_import_witnesses"]
            visible["omitted_test_count"] += len(visible.pop("tests"))
            visible["displayed_import_paths_omitted"] = True
    if mentions := group.get("definition_option_test_mentions"):
        result["definition_option_test_mentions"] = mentions
    return result


def structural_member_view(packet: dict[str, object], mode: str) -> dict[str, object]:
    from .structural_member_brief import structural_member_brief

    if mode == "member":
        return packet
    brief = structural_member_brief(packet)
    return structural_source_tests(brief) if mode == "source-tests" else brief


def structural_source_tests(brief: object) -> dict[str, object]:
    """Source/test-only view; keep native evidence identity and safety boundaries."""
    native = validate_operation_response(
        "structural_locality", brief, mode="member-brief"
    )
    definition, related = native["definition"], native["related_tests"]
    if not isinstance(definition, Mapping) or not isinstance(related, Mapping):
        raise RuntimeError("invalid native member source or test evidence")
    packet = {
        "schema": operation_schema("structural_locality", "source-tests"),
        **_fields(
            native,
            "target",
            "target_source_identity",
            "freshness",
            "source_evidence_identity",
            "source_schema",
            "portable_baseline",
            "ownership_authority",
            "execution_authority",
            "negative_evidence_admissible",
        ),
        "definition": _definition(definition),
        "related_tests": _tests(related),
        "coverage": "source-and-test-focus-not-caller-or-callee-evidence",
        "details_omitted": [
            "direct calls",
            "non-test callers",
            "unresolved caller candidates",
            "possible references",
            "duplicate source and test receipt details",
        ],
        "full_result_mode": "member-brief",
    }
    return validate_operation_response(
        "structural_locality", packet, mode="source-tests"
    )
