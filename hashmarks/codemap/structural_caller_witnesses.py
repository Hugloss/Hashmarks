"""Bounded source witnesses for existing structural caller/reference facts.

Observer projection only: reuse the selected indexed rows, admitted Source
bytes and physical-line owner. No receiver inference, new graph or policy.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping, Sequence
from pathlib import PurePosixPath
from typing import TYPE_CHECKING, cast

from .scoped_source_anchors import MAX_SCOPED_ANCHORS
from .source_member_reuse import source_member_once
from .structural_caller_context import _call_lines
from .structural_caller_preview import displayed_caller_lines

if TYPE_CHECKING:
    from .repository_source import RepositorySource

_MEMBER_BYTES = 131_072
_TOTAL_BYTES = 524_288
_BLOCK_BYTES = 2_048
_BLOCK_LINES = 24
_BLOCK_MIN_WITNESSES = 4
_GROUPS = (
    "exact_callers",
    "unresolved_caller_candidates",
    "possible_call_references",
    "string_literal_mentions",
    "other_name_mentions",
)
Site = tuple[str, int]


def _site(row: Mapping[str, object]) -> Site | None:
    path, line = row.get("path"), row.get("line")
    if not isinstance(path, str) or type(line) is not int or line < 1:
        return None
    return path, line


def _caller_locations(
    rows: Sequence[Mapping[str, object]],
) -> list[dict[str, object]]:
    """Retain the represented physical lines, not an invocation count."""
    result = []
    for row in rows:
        for line in displayed_caller_lines(row):
            result.append(
                {
                    "path": row["path"],
                    "line": line,
                    **{
                        key: row[key]
                        for key in (
                            "source",
                            "confidence",
                            "target",
                            "binding_limitation",
                            "candidate_search",
                        )
                        if key in row
                    },
                }
            )
    return result


def _reference_locations(
    mentions: Mapping[str, object], target_path: str
) -> tuple[dict[str, list[dict[str, object]]], int]:
    groups: dict[str, list[dict[str, object]]] = defaultdict(list)
    suppressed = 0
    shown = cast("Sequence[Mapping[str, object]]", mentions.get("shown", []))
    target_suffix = PurePosixPath(target_path).suffix
    for row in shown:
        relation = row.get("location_relation")
        # Do not spend a physical caller-witness slot on the same identifier
        # at a known declaration/call or an unclassified context-free mention.
        # Such rows are counted, not asserted absent; independent string
        # and comment references remain distinct evidence groups.
        if (
            row["kind"] == "identifier"
            and relation
            in {"shares-confirmed-call-line", "shares-target-declaration-line"}
        ) or (
            row["kind"] == "unknown"
            and row.get("enclosing_symbol") is None
            and PurePosixPath(str(row["path"])).suffix != target_suffix
        ):
            suppressed += 1
            continue
        group = (
            "possible_call_references"
            if relation == "shares-indexed-call-candidate-line"
            else "string_literal_mentions"
            if row["kind"] == "string-literal"
            else "other_name_mentions"
        )
        projected = {
            key: row[key]
            for key in (
                "path",
                "line",
                "kind",
                "source_spelling",
                "location_relation",
                "import_spelling",
                "enclosing_symbol",
            )
            if key in row and (key != "enclosing_symbol" or row[key] is not None)
        }
        if group == "possible_call_references":
            # The group itself is the existing indexed-candidate-line relation.
            projected.pop("location_relation")
            projected.pop("kind")
        groups[group].append(projected)
    tail = cast(
        "Sequence[Mapping[str, object]]",
        mentions.get("unshown_call_candidate_locations", []),
    )
    for row in tail:
        groups["possible_call_references"].append(
            {
                "path": row["path"],
                "line": row["line"],
                **(
                    {"source_spelling": row["source_spelling"]}
                    if "source_spelling" in row
                    else {}
                ),
                "basis": "unshown-source-name-match-on-indexed-candidate-line",
            }
        )
    return groups, suppressed


def _unique_locations(rows: Sequence[dict[str, object]]) -> list[dict[str, object]]:
    seen: set[Site] = set()
    result = []
    for row in rows:
        site = _site(row)
        if site is not None and site not in seen:
            seen.add(site)
            result.append(row)
    return result


def _selected_sites(groups: Mapping[str, list[dict[str, object]]]) -> set[Site]:
    """Reserve distinct useful categories, then fill a fixed physical-line bound."""
    priority = [
        *[groups[name][0] for name in _GROUPS[:-1] if groups[name]],
        *[row for name in _GROUPS for row in groups[name]],
    ]
    selected: set[Site] = set()
    for row in priority:
        site = _site(row)
        if site is not None:
            selected.add(site)
        if len(selected) == MAX_SCOPED_ANCHORS:
            break
    return selected


def _dense_member(
    path: str,
    raw: bytes | None,
    context: Mapping[str, object],
    requested: Sequence[int],
) -> dict[str, object] | None:
    """One bounded whole-member source display, not additional caller facts."""
    if (
        raw is None
        or "member_revision" not in context
        or len(requested) < _BLOCK_MIN_WITNESSES
        or len(raw) > _BLOCK_BYTES
    ):
        return None
    physical_lines = raw.count(b"\n") + int(not raw.endswith(b"\n"))
    if physical_lines > _BLOCK_LINES:
        return None
    # _call_lines supplied the revision only for admitted compatible UTF-8 bytes.
    return {
        "path": path,
        "content": raw.decode("utf-8"),
        "physical_lines": physical_lines,
        "coverage": "complete-selected-member-text-not-complete-caller-inventory",
    }


def _source_witnesses(
    source: RepositorySource, selected: set[Site]
) -> tuple[dict[Site, dict[str, object]], dict[str, object], list[dict[str, object]]]:
    requested: dict[str, list[int]] = defaultdict(list)
    for path, line in sorted(selected):
        requested[path].append(line)
    witnesses: dict[Site, dict[str, object]] = {}
    revisions: dict[str, object] = {}
    blocks: list[dict[str, object]] = []
    remaining = _TOTAL_BYTES
    for path, lines in requested.items():
        member, raw = (
            source_member_once(source, path, max_bytes=min(remaining, _MEMBER_BYTES))
            if remaining > 0
            else ({"reason": "scope-byte-budget-exhausted"}, None)
        )
        if raw is not None:
            remaining -= len(raw)
        context = (
            _call_lines(raw, member, lines)
            if raw is not None and member.get("index_state") == "indexed"
            else {
                "state": "unavailable",
                "reason": member.get("reason") or "indexed-member-unavailable",
            }
        )
        displayed = {
            row["line"]: row
            for row in cast("list[dict[str, object]]", context.get("lines", []))
        }
        if "member_revision" in context:
            revisions[path] = context["member_revision"]
        block = None if blocks else _dense_member(path, raw, context, lines)
        if block is not None:
            blocks.append(block)
        for line in lines:
            if row := displayed.get(line):
                witnesses[(path, line)] = (
                    {"source_block": True}
                    if block is not None
                    else {
                        "text": row["text"],
                        **(
                            {"truncated_right": True}
                            if row.get("truncated_right")
                            else {}
                        ),
                    }
                )
            else:
                witnesses[(path, line)] = {
                    "witness_state": "unavailable",
                    "reason": context.get("reason", "observed-line-unavailable"),
                }
    return witnesses, revisions, blocks


def _revision_groups(revisions: Mapping[str, object]) -> list[dict[str, object]]:
    """One exact revision per identical content group, with every path retained."""
    paths_by_revision: dict[str, list[str]] = defaultdict(list)
    for path, revision in revisions.items():
        paths_by_revision[str(revision)].append(path)
    return [
        {"member_revision": revision, "paths": paths}
        for revision, paths in paths_by_revision.items()
    ]


def grouped_caller_witnesses(
    source: RepositorySource,
    packet: Mapping[str, object],
    *,
    target_path: str,
    exact: Sequence[Mapping[str, object]],
    unresolved: Sequence[Mapping[str, object]],
) -> dict[str, object]:
    """Expose grouped source text, with bounded omissions and retained authority."""
    mentions = cast("Mapping[str, object]", packet["possible_references"])
    references, suppressed = _reference_locations(mentions, target_path)
    raw_groups = {
        "exact_callers": _caller_locations(exact),
        "unresolved_caller_candidates": _caller_locations(unresolved),
        **{name: references.get(name, []) for name in _GROUPS[2:]},
    }
    groups = {name: _unique_locations(rows) for name, rows in raw_groups.items()}
    selected = _selected_sites(groups)
    observations, revisions, blocks = _source_witnesses(source, selected)
    displayed = {
        name: [
            {
                **row,
                **(
                    {"same_member": row["path"] == target_path}
                    if name == "exact_callers"
                    else {}
                ),
                **observations[site],
            }
            for row in rows
            if (site := _site(row)) is not None and site in selected
        ]
        for name, rows in groups.items()
    }
    return {
        **{
            key: packet[key]
            for key in (
                "schema",
                "target",
                "target_source_identity",
                "freshness",
                "coverage",
                "negative_evidence_admissible",
                "indexed_call_candidate_bound_complete",
                "caller_bound_reasons",
                "full_call_result_mode",
            )
            if key in packet
        },
        "witness_basis": "bounded admitted physical source lines; not an exhaustive caller inventory",
        "group_basis": {
            name: basis
            for name, basis in (
                (
                    "exact_callers",
                    "observed static caller locations; not runtime execution",
                ),
                (
                    "unresolved_caller_candidates",
                    "unresolved indexed candidate; not binding proof",
                ),
                (
                    "possible_call_references",
                    "source name on an indexed call candidate line; receiver binding unknown",
                ),
                (
                    "string_literal_mentions",
                    "name in a string literal, including reflective lookup or inert text; not binding proof",
                ),
                (
                    "other_name_mentions",
                    "literal name or qualified import spelling; not binding proof",
                ),
            )
            if displayed[name]
        },
        **{name: rows for name, rows in displayed.items() if rows},
        "member_revisions": _revision_groups(revisions),
        **(
            {
                "source_member_blocks": blocks,
                "source_member_block_limits": {
                    "members": 1,
                    "bytes": _BLOCK_BYTES,
                    "physical_lines": _BLOCK_LINES,
                },
            }
            if blocks
            else {}
        ),
        "witness_limits": {
            "physical_lines": MAX_SCOPED_ANCHORS,
            "member_bytes": _MEMBER_BYTES,
            "source_bytes": _TOTAL_BYTES,
        },
        "omitted_locations": {
            name: len(groups[name]) - len(displayed[name])
            for name in _GROUPS
            if len(groups[name]) != len(displayed[name])
        },
        "unlocated_or_coincident_rows": {
            name: len(raw_groups[name]) - len(groups[name])
            for name in _GROUPS
            if len(raw_groups[name]) != len(groups[name])
        },
        "reference_rows_not_displayed": suppressed,
        "omitted_caller_lines": sum(
            cast("int", row.get("omitted_call_lines", 0))
            for row in [*exact, *unresolved]
        ),
        "reference_scope": {
            ("reference_preview_omitted" if key == "omitted" else key): value
            for key, value in mentions.items()
            if key
            not in {
                "shown",
                "unshown_call_candidate_locations",
                "unshown_call_candidate_location_basis",
                "line_context_basis",
            }
        },
        "related_tests": packet["related_tests"],
        "test_basis": packet["test_basis"],
    }
