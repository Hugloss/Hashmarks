"""Compare the target's observed caller groups in two saved locality packets."""

from __future__ import annotations

from collections.abc import Mapping, Sequence

from hashmarks.paths import is_canonical_member_path

from .structural_locality_model import LocalityCandidateSearch, locality_identity

_Row = Mapping[str, object]
_Key = tuple[str, str]
_Groups = dict[_Key, dict[str, list[int]]]
_NODE_METADATA = {"symbol_id", "symbol_source_identity", "symbol_evidence_identity"}


def _root(packet: _Row) -> _Row:
    nodes = packet.get("nodes")
    if not isinstance(nodes, list):
        return {}
    roots = [
        row
        for row in nodes
        if isinstance(row, Mapping) and row.get("navigation_depth") == 0
    ]
    if len(roots) != 1 or type(roots[0]["navigation_depth"]) is not int:
        return {}
    row = roots[0]
    path, name = row.get("path"), row.get("qualname")
    if (
        not isinstance(path, str)
        or not path.endswith(".py")
        or not is_canonical_member_path(path)
    ):
        return {}
    if not isinstance(name, str) or not name.strip():
        return {}
    target = packet.get("target_symbol_id")
    if (
        target != packet.get("target")
        or target != row.get("symbol_id")
        or target != f"{path}::{name}"
    ):
        return {}
    return row


def _key(row: _Row) -> _Key:
    path, source = row.get("path"), row.get("source")
    if not isinstance(path, str) or not is_canonical_member_path(path):
        raise ValueError("caller-path")
    if (
        "source" not in row
        or source is not None
        and (not isinstance(source, str) or not source.strip())
    ):
        raise ValueError("caller-source")
    return path, source or ""


def _line(row: _Row) -> int:
    line = row.get("line")
    if type(line) is not int or line <= 0:
        raise ValueError("caller-line")
    return line


def _exact_lines(row: _Row) -> list[int]:
    line = _line(row)
    if row.get("confidence") != "static-name":
        raise ValueError("caller-confidence")
    if not row.keys() & {
        "observed_call_lines",
        "observed_call_line_count",
        "omitted_call_lines",
    }:
        return [line]
    lines, count = row.get("observed_call_lines"), row.get("observed_call_line_count")
    if not isinstance(lines, list) or type(count) is not int or count < 2:
        raise ValueError("caller-lines")
    if any(type(n) is not int or n <= 0 for n in lines):
        raise ValueError("caller-lines")
    omitted = row.get("omitted_call_lines")
    if (
        type(omitted) is not int
        or omitted < 0
        or count != len(lines) + omitted
        or line not in lines
        or lines != sorted(set(lines))
    ):
        raise ValueError("caller-lines")
    return lines


def _check_candidate(row: _Row, target: object) -> None:
    ids = row.get("candidate_symbol_ids")
    if (
        not isinstance(ids, list)
        or target not in ids
        or not all(isinstance(s, str) and s.strip() for s in ids)
    ):
        raise ValueError("caller-candidates")
    if not isinstance(row.get("target"), str) or not str(row["target"]).strip():
        raise ValueError("caller-candidates")
    search = row.get("candidate_search")
    if (
        not isinstance(search, Mapping)
        or search != LocalityCandidateSearch().contract()
        or search["uniqueness_admissible"] is not True
        or search["negative_evidence_admissible"] is not True
    ):
        raise ValueError("caller-candidate-coverage")


def _exact_groups(exact: list[object], coverage: dict[str, object]) -> _Groups:
    groups: _Groups = {}
    omitted = 0
    for row in exact:
        if not isinstance(row, Mapping):
            raise ValueError("caller-inventory")
        key = _key(row)
        if key in groups:
            raise ValueError("caller-inventory")
        groups[key] = {"exact_lines": _exact_lines(row)}
        omitted += row.get("omitted_call_lines", 0)
    coverage["omitted_call_lines"] = omitted
    if omitted:
        raise ValueError("caller-lines-clipped")
    return groups


def _groups(packet: _Row, root: _Row, coverage: dict[str, object]) -> _Groups:
    exact, unresolved = (
        root.get("exact_callers"),
        root.get("unresolved_caller_candidates"),
    )
    dimensions = packet.get("dimensions")
    if (
        not isinstance(exact, list)
        or not isinstance(unresolved, list)
        or not isinstance(dimensions, Mapping)
    ):
        raise ValueError("caller-inventory")
    for count in (
        root.get("exact_caller_count"),
        dimensions.get("target_exact_caller_count"),
    ):
        if type(count) is not int or count != len(exact):
            raise ValueError("caller-count")
    groups = _exact_groups(exact, coverage)
    for row in unresolved:
        if not isinstance(row, Mapping):
            raise ValueError("caller-candidates")
        _check_candidate(row, packet["target_symbol_id"])
        group = groups.setdefault(_key(row), {})
        group.setdefault("unresolved_lines", []).append(_line(row))
    for group in groups.values():
        if "unresolved_lines" in group:
            group["unresolved_lines"] = sorted(set(group["unresolved_lines"]))
    return groups


def _inventory(packet: _Row, coverage: dict[str, object]) -> _Groups:
    root = _root(packet)
    bounds = packet.get("bounds")
    limit = bounds.get("ref_limit_per_symbol") if isinstance(bounds, Mapping) else None
    complete = root.get("caller_reference_bound_complete")
    coverage["ref_limit_per_symbol"] = limit if type(limit) is int else None
    coverage["caller_reference_bound_complete"] = (
        complete if type(complete) is bool else None
    )
    if not root or type(limit) is not int or not 1 <= limit <= 1024:
        raise ValueError("caller-scope")
    if complete is not True or "caller_reference_incomplete_reasons" in root:
        reasons = root.get("caller_reference_incomplete_reasons")
        if isinstance(reasons, list) and all(
            isinstance(reason, str) for reason in reasons
        ):
            coverage["caller_reference_incomplete_reasons"] = reasons
        raise ValueError("caller-coverage")
    groups = _groups(packet, root, coverage)
    if sum(len(lines) for g in groups.values() for lines in g.values()) > limit:
        raise ValueError("caller-count")
    # Preserve the producer's independent seal on the target node.
    facts = {k: v for k, v in root.items() if k not in _NODE_METADATA}
    try:
        identity = locality_identity(facts)
    except (TypeError, ValueError):
        raise ValueError("caller-node-identity") from None
    if root.get("symbol_evidence_identity") != identity:
        raise ValueError("caller-node-identity")
    return groups


def _change_kind(old: dict[str, list[int]], new: dict[str, list[int]]) -> str:
    if old.keys() != new.keys():
        return "binding_changes"
    # Mixed groups may retain both kinds while a shared line switches kind.
    for left, right in ((old, new), (new, old)):
        moved = set(left.get("exact_lines", [])) - set(right.get("exact_lines", []))
        if moved.intersection(right.get("unresolved_lines", [])):
            return "binding_changes"
    return "line_changes"


def _changes(left: _Groups, right: _Groups) -> dict[str, list[dict[str, object]]]:
    changes: dict[str, list[dict[str, object]]] = {
        "added": [],
        "removed": [],
        "binding_changes": [],
        "line_changes": [],
        "unresolved_added": [],
        "unresolved_removed": [],
    }
    for key in sorted(left.keys() | right.keys()):
        old, new = left.get(key, {}), right.get(key, {})
        if old == new:
            continue
        location = {"path": key[0], "source": key[1] or None}
        if old and new:
            kind = _change_kind(old, new)
            changes[kind].append({**location, "before": old, "after": new})
        else:
            group = old or new
            kind = "removed" if old else "added"
            if "exact_lines" not in group:
                kind = "unresolved_" + kind
            changes[kind].append({**location, **group})
    return changes


def caller_delta(
    before: _Row, after: _Row, endpoint_issues: Sequence[str]
) -> dict[str, object]:
    """Withhold change fields entirely when either inventory is unqualified."""
    reasons = ["structural-endpoints-incomparable"] if endpoint_issues else []
    result: dict[str, object] = {
        "scope": "target-indexed-caller-groups",
        "negative_evidence_admissible": False,
        "argument_structure": "unavailable-in-caller-rows",
    }
    sides: list[_Groups] = []
    limits = []
    for side, packet in (("before", before), ("after", after)):
        coverage: dict[str, object] = {}
        result[f"{side}_coverage"] = coverage
        try:
            sides.append(_inventory(packet, coverage))
        except ValueError as exc:
            reasons.append(f"{side}-{exc}")
        limits.append(coverage["ref_limit_per_symbol"])
    if limits[0] != limits[1] and None not in limits:
        reasons.append("caller-reference-limit-changed")
    result.update(comparable=not reasons, incomparability_reasons=reasons)
    if not reasons:
        result.update(_changes(sides[0], sides[1]))
    return result
