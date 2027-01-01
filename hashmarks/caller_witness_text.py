"""Readable projection of native grouped caller witnesses; no additional reads."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping, Sequence
from typing import cast

from hashmarks.evidence_presentation_text import encode_record
from hashmarks.operation_contract import validate_operation_response

_GROUP_HEADINGS = (
    ("exact_callers", "Exact static caller lines (not runtime execution)"),
    ("unresolved_caller_candidates", "Unresolved caller candidates (binding unknown)"),
    (
        "possible_call_references",
        "Possible indexed call lines (receiver binding unknown)",
    ),
    (
        "string_literal_mentions",
        "String-literal name mentions (may be reflective lookup or inert text)",
    ),
    ("other_name_mentions", "Other name references (not binding proof)"),
)


def _line(row: Mapping[str, object]) -> str:
    location = f"{encode_record(row['path'])}:{row['line']}"
    if "text" not in row and not row.get("source_block"):
        return f"{location}: [source unavailable: {encode_record(row.get('reason'))}]"
    marker = " [truncated]" if row.get("truncated_right") else ""
    if row.get("same_member") is True:
        marker += " [same member]"
    owner = row.get("source") or row.get("enclosing_symbol")
    if owner and "confidence" in row:
        location = f"Caller {encode_record(owner)} at line {row['line']} in {encode_record(row['path'])}"
    elif owner:
        marker += " [enclosing symbol " + encode_record(owner) + "]"
    if row.get("binding_limitation"):
        marker += (
            " [binding limitation: " + encode_record(row["binding_limitation"]) + "]"
        )
    text = (
        "[see selected member below]"
        if row.get("source_block")
        else encode_record(row["text"])
    )
    return f"{location}: {text}{marker}"


def _group_lines(rows: Sequence[Mapping[str, object]]) -> list[str]:
    displayed = []
    grouped: dict[str, list[int]] = defaultdict(list)
    same_members: set[str] = set()
    for row in rows:
        if row.get("source_block") and not row.get("binding_limitation"):
            grouped[str(row["path"])].append(cast("int", row["line"]))
            if row.get("same_member") is True:
                same_members.add(str(row["path"]))
        else:
            displayed.append(_line(row))
    displayed.extend(
        f"{encode_record(path)}:{','.join(str(line) for line in sorted(lines))} [see complete selected member below]"
        + (" [same member]" if path in same_members else "")
        for path, lines in grouped.items()
    )
    return displayed


def _omissions(
    packet: Mapping[str, object], scope: Mapping[str, object]
) -> dict[str, object]:
    omissions = {
        key: packet[key]
        for key in (
            "omitted_locations",
            "unlocated_or_coincident_rows",
            "omitted_caller_lines",
            "reference_rows_not_displayed",
        )
        if packet[key]
    }
    if not packet.get("indexed_call_candidate_bound_complete", False):
        omissions["indexed_call_candidate_bound_complete"] = False
    if packet.get("caller_bound_reasons"):
        omissions["caller_bound_reasons"] = packet["caller_bound_reasons"]
    if scope.get("source_coverage") != "complete":
        omissions["source_coverage"] = scope.get("source_coverage", "unknown")
    for key in (
        "candidate_bound_reached",
        "additional_indexed_call_candidate_paths",
        "indexed_call_candidate_tail_unknown",
        "source_occurrences_not_examined",
        "reference_preview_omitted",
        "alias_gaps",
        "source_coverage_reasons",
    ):
        if scope.get(key):
            omissions[key] = scope[key]
    return omissions


def _source_blocks(packet: Mapping[str, object]) -> list[str]:
    lines = []
    for block in cast(
        "list[Mapping[str, object]]", packet.get("source_member_blocks", [])
    ):
        lines.append(
            f"Complete selected member {encode_record(block['path'])} (not a complete caller inventory):"
        )
        physical = cast("str", block["content"]).split("\n")
        if physical[-1] == "":
            physical.pop()
        lines.extend(
            f"{idx}: {encode_record(line.removesuffix(chr(13)))}"
            for idx, line in enumerate(physical, 1)
        )
    return lines


def caller_witness_text(packet: Mapping[str, object]) -> str:
    """Preserve selected line text, role, omissions and source authority."""
    validate_operation_response(
        "structural_locality", packet, mode="dependents-witnesses"
    )
    lines = [f"Target: {encode_record(packet['target'])}"]
    for key, heading in _GROUP_HEADINGS:
        rows = cast("list[Mapping[str, object]]", packet.get(key, []))
        if rows:
            lines.append(heading + ":")
            lines.extend(_group_lines(rows))
    lines.extend(_source_blocks(packet))
    # Scope and omitted locators remain explicit even when all selected
    # source lines are available. No display can qualify repository absence.
    scope = cast("Mapping[str, object]", packet["reference_scope"])
    freshness = cast("Mapping[str, object]", packet["freshness"])
    omissions = _omissions(packet, scope)
    lines.append(
        "Scope: bounded static calls and name mentions, not all uses; "
        "negative evidence not admissible."
    )
    lines.append(
        f"Freshness: structural={freshness.get('state')}; source={scope.get('source_freshness', 'unknown')}."
    )
    if omissions:
        lines.append("Omissions/bounds: " + encode_record(omissions))
    tests = cast("Mapping[str, object]", packet["related_tests"])
    if tests.get("shown") or tests.get("omitted"):
        lines.append(
            "Related test paths (not sufficient selection): " + encode_record(tests)
        )
    lines.append(
        f"Observation: {packet['evidence_identity']}; source revision details in native JSON."
    )
    return "\n".join(lines)
