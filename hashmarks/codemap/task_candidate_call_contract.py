"""Contract for bounded preliminary direct-call evidence; no repository reads."""

from __future__ import annotations

from typing import cast

CALL_LIMIT = 4
CANDIDATE_LIMIT = 16
DISPLAY_LIMIT = 2
COVERAGE = "bounded-qualified-cross-file-direct-static-call-targets"


def _validate_locator(value: object, *, call: bool) -> None:
    if not isinstance(value, dict):
        raise RuntimeError("invalid candidate call locator")
    keys = {"path", "symbol", "start_line", "end_line", "member_revision"}
    if call:
        keys.update(("call_line", "call_spelling", "confidence"))
    if set(value) != keys:
        raise RuntimeError("invalid candidate call locator fields")
    if any(
        not isinstance(value[k], str) or not value[k]
        for k in (
            "path",
            "symbol",
            "member_revision",
        )
    ):
        raise RuntimeError("invalid candidate call locator identity")
    if (
        type(value["start_line"]) is not int
        or type(value["end_line"]) is not int
        or not 1 <= value["start_line"] <= value["end_line"]
    ):
        raise RuntimeError("invalid candidate call locator range")
    if call and (
        type(value["call_line"]) is not int
        or value["call_line"] < 1
        or not isinstance(value["call_spelling"], str)
        or not isinstance(value["confidence"], str)
    ):
        raise RuntimeError("invalid candidate call line")


def validate_candidate_call_witnesses(value: object) -> None:
    if not isinstance(value, dict) or set(value) != {
        "coverage",
        "root",
        "source_basis",
        "generation",
        "call_limit",
        "candidate_limit",
        "observed_indexed_calls",
        "examined_calls",
        "observed_qualified_call_rows",
        "shown",
        "omitted_qualified_call_rows",
        "ownership_authority",
        "runtime_binding",
        "negative_evidence_admissible",
        "test_selection_authority",
    }:
        raise RuntimeError("invalid candidate call witness shape")
    if (
        value.get("coverage") != COVERAGE
        or value.get("source_basis") != "indexed-current-member-revision"
        or value.get("runtime_binding") != "unestablished"
        or any(
            value.get(key) is not False
            for key in (
                "ownership_authority",
                "negative_evidence_admissible",
                "test_selection_authority",
            )
        )
    ):
        raise RuntimeError("invalid candidate call witness qualification")
    root, shown = value.get("root"), value.get("shown")
    _validate_locator(root, call=False)
    if (
        not isinstance(root, dict)
        or not isinstance(shown, list)
        or not 1 <= len(shown) <= DISPLAY_LIMIT
    ):
        raise RuntimeError("invalid candidate call witness bounds")
    counts = (
        value.get("generation"),
        value.get("observed_indexed_calls"),
        value.get("examined_calls"),
        value.get("observed_qualified_call_rows"),
        value.get("omitted_qualified_call_rows"),
    )
    if any(type(n) is not int or n < 0 for n in counts):
        raise RuntimeError("invalid candidate call witness counts")
    _, indexed, examined, observed, omitted = cast(
        "tuple[int, int, int, int, int]", counts
    )
    if (
        value.get("call_limit") != CALL_LIMIT
        or value.get("candidate_limit") != CANDIDATE_LIMIT
        or not observed <= examined <= min(indexed, CALL_LIMIT)
        or observed != len(shown) + omitted
    ):
        raise RuntimeError("invalid candidate call witness count relationship")
    for row in shown:
        _validate_locator(row, call=True)
        if (
            row["path"] == root["path"]
            or not root["start_line"] <= row["call_line"] <= root["end_line"]
        ):
            raise RuntimeError("invalid cross-file candidate call scope")
