from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from copy import deepcopy
from dataclasses import dataclass
from typing import cast

import packaging
from packaging.utils import canonicalize_name

from .dependency_resolution_contract import _MAX_TEXT_CHARS, normalized_text
from .dependency_version_predicates import (
    normalize_version_predicate,
    prepare_version_predicate,
)
from .repository_observation import evidence_identity

MAX_QUERIES = 32
MAX_RESULTS = 256
MAX_DEPTH = 16
MAX_VISITS = 4096

_OPERATION_QUERY_FIELDS = {
    "component": frozenset({"operation", "component_id", "max_results"}),
    "inventory": frozenset({"operation", "node_id", "context", "max_results"}),
    "contexts": frozenset({"operation", "node_id", "max_results"}),
    "module-owners": frozenset({"operation", "module", "context", "max_results"}),
    "dependencies": frozenset(
        {"operation", "node_id", "context", "max_depth", "max_results", "max_visits"}
    ),
    "dependents": frozenset(
        {"operation", "node_id", "context", "max_depth", "max_results", "max_visits"}
    ),
    "paths": frozenset(
        {
            "operation",
            "node_id",
            "target_id",
            "context",
            "max_depth",
            "max_results",
            "max_visits",
        }
    ),
    "reachability": frozenset(
        {"operation", "node_id", "target_id", "context", "max_depth", "max_visits"}
    ),
}
_QUERY_FIELDS = frozenset().union(*_OPERATION_QUERY_FIELDS.values())


def _canonical_package_name(ecosystem: str, name: str) -> str:
    return canonicalize_name(name) if ecosystem == "pypi" else name


def dependency_package_query_identity(ecosystem: str, name: str) -> dict[str, object]:
    """Qualify caller name matching without changing retained component identity.

    PyPI normalization uses the same native library for any producer's package
    spelling. Other ecosystems keep opaque exact names, including npm scopes.
    This observes no registry, installation, or repository membership.
    """
    if isinstance(name, str) and len(name) > _MAX_TEXT_CHARS:
        raise ValueError("dependency package name exceeds its text bound")
    selected_ecosystem = normalized_text(
        ecosystem, label="dependency package ecosystem", required=True
    )
    selected_name = normalized_text(
        name, label="dependency package name", required=True
    )
    pypi = selected_ecosystem == "pypi"
    packet: dict[str, object] = {
        "schema": "hashmarks.dependency-package-query-identity.v1",
        "ecosystem": selected_ecosystem,
        "requested_name": name,
        "canonical_name": _canonical_package_name(selected_ecosystem, selected_name),
        "semantics": "pypa-normalized-name.v1" if pypi else "opaque-exact-name.v1",
        "engine": {
            "name": "packaging" if pypi else "exact-text",
            "version": packaging.__version__ if pypi else None,
            "operation": "packaging.utils.canonicalize_name" if pypi else "equality",
        },
        "scope": "query-identity-only; retained-component-and-selection-ids-unchanged",
        "coordinate_existence": "not-observed",
    }
    packet["identity"] = evidence_identity(str(packet["schema"]), packet)
    return packet


@dataclass(frozen=True)
class _TopologyEdges:
    unconditional: Mapping[str, Sequence[str]]
    conditional: Mapping[str, Sequence[str]]
    conditional_nodes: frozenset[str]


def _text(value: object, *, label: str, required: bool = False) -> str:
    if value is not None and not isinstance(value, str):
        raise ValueError(f"{label} must be a string")
    text = (value or "").strip()
    if required and not text:
        raise ValueError(f"{label} must not be empty")
    return text


def _bounds(request: Mapping[str, object]) -> tuple[int, int, int]:
    def bounded(name: str, default: int, maximum: int) -> int:
        raw = request.get(name, default)
        if isinstance(raw, bool) or not isinstance(raw, int):
            raise ValueError(f"{name} must be a positive integer")
        value = raw
        if value < 1 or value > maximum:
            raise ValueError(f"{name} must be between 1 and {maximum}")
        return value

    return (
        bounded("max_depth", 8, MAX_DEPTH),
        bounded("max_results", 100, MAX_RESULTS),
        bounded("max_visits", 1024, MAX_VISITS),
    )


def _limited(
    rows: Sequence[object],
    *,
    max_results: int,
    omissions: list[dict[str, object]],
) -> list[object]:
    if len(rows) > max_results:
        omissions.append({"reason": "result-limit", "omitted": len(rows) - max_results})
    # Detach retained claims only. Omitted rows still participate in qualification.
    return [deepcopy(row) for row in rows[:max_results]]


def _adjacency(
    relationships: Sequence[Mapping[str, object]],
    selections: Mapping[str, Mapping[str, object]],
) -> tuple[_TopologyEdges, _TopologyEdges]:
    outgoing: dict[str, set[str]] = {}
    incoming: dict[str, set[str]] = {}
    conditional_outgoing: dict[str, set[str]] = {}
    conditional_incoming: dict[str, set[str]] = {}
    conditional_nodes = frozenset(
        node_id for node_id, row in selections.items() if row.get("marker")
    )
    for row in relationships:
        source = str(row.get("source") or "")
        target = str(row.get("target") or "")
        if (
            row.get("marker")
            or source in conditional_nodes
            or target in conditional_nodes
        ):
            conditional_outgoing.setdefault(source, set()).add(target)
            conditional_incoming.setdefault(target, set()).add(source)
        else:
            outgoing.setdefault(source, set()).add(target)
            incoming.setdefault(target, set()).add(source)
    for source, targets in outgoing.items():
        conditional_outgoing.get(source, set()).difference_update(targets)
    for target, sources in incoming.items():
        conditional_incoming.get(target, set()).difference_update(sources)
    return (
        _TopologyEdges(
            unconditional={node: sorted(values) for node, values in outgoing.items()},
            conditional={
                node: sorted(values) for node, values in conditional_outgoing.items()
            },
            conditional_nodes=conditional_nodes,
        ),
        _TopologyEdges(
            unconditional={node: sorted(values) for node, values in incoming.items()},
            conditional={
                node: sorted(values) for node, values in conditional_incoming.items()
            },
            conditional_nodes=conditional_nodes,
        ),
    )


def _conditional_omissions(
    node_id: str, topology: _TopologyEdges
) -> list[dict[str, object]]:
    if node_id in topology.conditional_nodes:
        return [{"reason": "conditional-selection", "node_id": node_id}]
    if topology.conditional.get(node_id):
        return [{"reason": "conditional-edge", "node_id": node_id}]
    return []


def _walk(
    start: str,
    topology: _TopologyEdges,
    selections: Mapping[str, Mapping[str, object]],
    *,
    max_depth: int,
    max_results: int,
    max_visits: int,
) -> tuple[list[object], int, list[dict[str, object]]]:
    queue: list[tuple[str, int]] = [(start, 0)]
    seen = {start}
    rows: list[object] = []
    omissions: list[dict[str, object]] = []
    negative_evidence = "not-applicable"
    source_complete = True
    visited = 0
    while queue:
        current, depth = queue.pop(0)
        if depth >= max_depth:
            if topology.unconditional.get(current) or topology.conditional.get(current):
                omissions.append({"reason": "depth-limit", "node_id": current})
            continue
        omissions.extend(_conditional_omissions(current, topology))
        for candidate in topology.unconditional.get(current, ()):
            if visited >= max_visits:
                omissions.append({"reason": "visit-limit"})
                queue.clear()
                break
            visited += 1
            if candidate in seen:
                continue
            seen.add(candidate)
            if len(rows) >= max_results:
                omissions.append({"reason": "result-limit"})
                queue.clear()
                break
            rows.append(
                {
                    "node_id": candidate,
                    "depth": depth + 1,
                    "selection": deepcopy(selections.get(candidate)),
                }
            )
            queue.append((candidate, depth + 1))
    return rows, visited, omissions


# Query traversal is deliberately bounded and cycle-aware; splitting the state machine
# would obscure the omission semantics it owns.
def _reachability(  # noqa: C901
    start: str,
    target: str,
    topology: _TopologyEdges,
    *,
    max_depth: int,
    max_visits: int,
) -> tuple[bool, int, list[dict[str, object]]]:
    queue: list[tuple[str, int]] = [(start, 0)]
    seen = {start}
    omissions: list[dict[str, object]] = []
    visited = 0
    if start == target:
        return True, visited, omissions
    while queue:
        current, depth = queue.pop(0)
        if depth >= max_depth:
            if topology.unconditional.get(current) or topology.conditional.get(current):
                omissions.append({"reason": "depth-limit", "node_id": current})
            continue
        omissions.extend(_conditional_omissions(current, topology))
        for candidate in topology.unconditional.get(current, ()):
            if visited >= max_visits:
                omissions.append({"reason": "visit-limit"})
                return False, visited, omissions
            visited += 1
            if candidate == target:
                return True, visited, omissions
            if candidate not in seen:
                seen.add(candidate)
                queue.append((candidate, depth + 1))
    return False, visited, omissions


def _paths(  # noqa: C901, PLR0912
    start: str,
    target: str,
    topology: _TopologyEdges,
    *,
    max_depth: int,
    max_results: int,
    max_visits: int,
) -> tuple[list[object], int, list[dict[str, object]]]:
    queue: list[list[str]] = [[start]]
    paths: list[object] = []
    omissions: list[dict[str, object]] = []
    visited = 0
    while queue:
        path = queue.pop(0)
        current = path[-1]
        if current == target:
            if len(paths) >= max_results:
                omissions.append({"reason": "result-limit"})
                break
            paths.append(path)
            continue
        if len(path) - 1 >= max_depth:
            if topology.unconditional.get(current) or topology.conditional.get(current):
                omissions.append({"reason": "depth-limit", "node_id": current})
            continue
        omissions.extend(_conditional_omissions(current, topology))
        for candidate in topology.unconditional.get(current, ()):
            if visited >= max_visits:
                omissions.append({"reason": "visit-limit"})
                queue.clear()
                break
            visited += 1
            if candidate == target:
                if len(paths) >= max_results:
                    omissions.append({"reason": "result-limit"})
                    queue.clear()
                    break
                paths.append([*path, candidate])
            elif candidate not in path:
                queue.append([*path, candidate])
    return paths, visited, omissions


def _coverage_complete(
    observation: Mapping[str, object],
    *,
    context: str,
    kind: str = "resolution-graph",
) -> bool:
    rows = [
        row
        for row in cast(Iterable, observation.get("coverage", ()))
        if isinstance(row, Mapping)
        and str(row.get("kind") or "") == kind
        and (not context or str(row.get("context") or "") == context)
    ]
    if not context:
        declared_contexts = {
            str(value)
            for value in cast(Iterable[object], observation.get("contexts", ()))
            if str(value)
        }
        covered_contexts = {str(row.get("context") or "") for row in rows}
        if declared_contexts - covered_contexts:
            return False
    return bool(rows) and all(
        row.get("completeness") == "complete" and row.get("truncation") == "complete"
        for row in rows
    )


def dependency_inventory_assessment(
    observation: Mapping[str, object],
) -> dict[str, object]:
    """Project inventory coverage over every declared context, before any bounds."""
    coverage = cast("Sequence[Mapping[str, object]]", observation["coverage"])
    contexts: list[dict[str, object]] = []
    for context in cast("Sequence[str]", observation["contexts"]):
        rows = [
            row
            for row in coverage
            if row["kind"] == "resolved-inventory" and row["context"] == context
        ]
        complete = _coverage_complete(
            observation, context=context, kind="resolved-inventory"
        )
        incomplete = any(
            row["completeness"] == "incomplete" or row["truncation"] == "truncated"
            for row in rows
        )
        contexts.append(
            {
                "context": context,
                "completeness": "complete"
                if complete
                else "incomplete"
                if incomplete
                else "unknown",
                "truncation": (
                    "truncated"
                    if any(row["truncation"] == "truncated" for row in rows)
                    else "complete"
                    if rows and all(row["truncation"] == "complete" for row in rows)
                    else "unknown"
                ),
                "negative_evidence": (
                    "admissible-within-declared-scope" if complete else "not-admissible"
                ),
            }
        )
    return {
        "contexts": contexts,
        "completeness": (
            "complete"
            if contexts and all(row["completeness"] == "complete" for row in contexts)
            else "incomplete"
            if any(row["completeness"] == "incomplete" for row in contexts)
            else "unknown"
        ),
    }


def _package_selector(
    observation: Mapping[str, object], selector: Mapping[str, object]
) -> dict[str, object]:
    if not isinstance(selector, Mapping):
        raise ValueError("dependency package selector must be an object")
    if set(selector) - {"ecosystem", "name", "version", "context", "version_predicate"}:
        raise ValueError("unknown dependency package selector field")
    if "version" in selector and "version_predicate" in selector:
        raise ValueError(
            "dependency exact version and version predicate are mutually exclusive"
        )
    requested: dict[str, object] = {
        field: normalized_text(
            selector.get(field), label=f"dependency package {field}", required=True
        )
        for field in ("ecosystem", "name", "version", "context")
        if field in selector or field in {"ecosystem", "name"}
    }
    if "context" in requested and requested["context"] not in cast(
        "Sequence[str]", observation["contexts"]
    ):
        raise ValueError(f"unknown dependency package context: {requested['context']}")
    if "version_predicate" in selector:
        requested["version_predicate"] = normalize_version_predicate(
            selector["version_predicate"]
        )
    return requested


def _predicate_package_selections(
    observation: Mapping[str, object],
    requested: Mapping[str, object],
    selections: Sequence[Mapping[str, object]],
    contexts: set[str],
    max_results: int,
) -> tuple[list[Mapping[str, object]], dict[str, object] | None]:
    if "version_predicate" not in requested:
        return list(selections), None
    prepared = prepare_version_predicate(
        str(requested["ecosystem"]), requested["version_predicate"]
    )
    evidence = prepared.evidence
    counts = {"match": 0, "nonmatch": 0, "unclassified": 0}
    matches: list[Mapping[str, object]] = []
    rows: list[dict[str, object]] = []
    for selection in selections:
        classification = prepared.classify(selection["version"])
        counts[str(classification["state"])] += 1
        if classification["state"] == "match":
            matches.append(selection)
        if len(rows) < max_results:
            rows.append({"selection": deepcopy(selection), **classification})
    complete = evidence["availability"] == "supported" and all(
        _coverage_complete(observation, context=context, kind="selection")
        for context in contexts
    )
    return matches, {
        **evidence,
        "counts": counts,
        "selections": rows,
        "omitted_selection_count": max(0, len(selections) - len(rows)),
        "truncation": "truncated" if len(selections) > max_results else "complete",
        "scope": "retained-package-selection-versions",
        "completeness": "complete"
        if complete and not counts["unclassified"]
        else "incomplete",
        "negative_evidence": "not-admissible",
    }


def _package_match(
    observation: Mapping[str, object],
    component: Mapping[str, object],
    selection: Mapping[str, object],
    contexts: set[str],
    max_results: int,
) -> dict[str, object]:
    node_id = selection["node_id"]
    evidence = {
        "inventory": [
            row
            for row in cast("Sequence[Mapping[str, object]]", observation["inventory"])
            if row["node_id"] == node_id and row["context"] in contexts
        ],
        "relationships": [
            row
            for row in cast(
                "Sequence[Mapping[str, object]]", observation["relationships"]
            )
            if node_id in (row["source"], row["target"]) and row["context"] in contexts
        ],
        "module_ownership": [
            row
            for row in cast(
                "Sequence[Mapping[str, object]]", observation["module_ownership"]
            )
            if node_id in cast("Sequence[str]", row["owners"])
            and row["context"] in contexts
        ],
    }
    # The same edge or ownership claim can appear in several matches. Copy
    # each retained row independently so edits cannot cross those boundaries.
    return {
        "component": deepcopy(component),
        "selection": deepcopy(selection),
        **{
            kind: [deepcopy(row) for row in rows[:max_results]]
            for kind, rows in evidence.items()
        },
        "omitted": {
            kind: max(0, len(rows) - max_results) for kind, rows in evidence.items()
        },
    }


def _package_inventory_contexts(
    observation: Mapping[str, object],
    contexts: set[str],
    node_ids: set[str],
    max_results: int,
) -> list[dict[str, object]]:
    inventory = cast("Sequence[Mapping[str, object]]", observation["inventory"])
    coverage = dependency_inventory_assessment(observation)
    result: list[dict[str, object]] = []
    for row in cast("Sequence[Mapping[str, object]]", coverage["contexts"]):
        context = str(row["context"])
        if context not in contexts:
            continue
        matches = sorted(
            {
                str(item["node_id"])
                for item in inventory
                if item["context"] == context and item["node_id"] in node_ids
            }
        )
        complete = _coverage_complete(
            observation, context=context, kind="resolved-inventory"
        )
        result.append(
            {
                **row,
                "membership": "present"
                if matches
                else "absent"
                if complete
                else "unknown",
                "matching_inventory_count": len(matches),
                "matching_inventory_node_ids": matches[:max_results],
                "omitted_inventory_nodes": max(0, len(matches) - max_results),
                "negative_evidence": (
                    "not-applicable"
                    if matches
                    else "admissible-within-declared-scope"
                    if complete
                    else "not-admissible"
                ),
                "scope": "declared-resolved-inventory",
            }
        )
    return result


def dependency_package_query(
    observation: Mapping[str, object],
    selector: Mapping[str, object],
    *,
    max_results: int = 100,
) -> dict[str, object]:
    """Project exact package claims from a qualified retained dependency endpoint.

    Coverage belongs to the supplied observation. The public projection qualifies
    current source correspondence separately; this helper never resolves packages
    or treats a bounded selection projection as an inventory absence proof.
    """
    _bounds({"max_results": max_results})
    requested = _package_selector(observation, selector)
    package_identity = dependency_package_query_identity(
        str(requested["ecosystem"]), str(requested["name"])
    )
    contexts = (
        {str(requested["context"])}
        if "context" in requested
        else set(cast("Sequence[str]", observation["contexts"]))
    )
    components = {
        str(row["component_id"]): row
        for row in cast("Sequence[Mapping[str, object]]", observation["components"])
        if row["ecosystem"] == requested["ecosystem"]
        and _canonical_package_name(str(row["ecosystem"]), str(row["name"]))
        == package_identity["canonical_name"]
    }
    candidates = [
        row
        for row in cast("Sequence[Mapping[str, object]]", observation["selections"])
        if row["component_id"] in components
        and ("version" not in requested or row["version"] == requested["version"])
        and contexts.intersection(cast("Sequence[str]", row["contexts"]))
    ]
    selections, predicate = _predicate_package_selections(
        observation, requested, candidates, contexts, max_results
    )
    matches = [
        _package_match(
            observation,
            components[str(row["component_id"])],
            row,
            contexts,
            max_results,
        )
        for row in selections[:max_results]
    ]
    inventory = _package_inventory_contexts(
        observation, contexts, {str(row["node_id"]) for row in candidates}, max_results
    )
    truncated = (
        len(selections) > max_results
        or any(
            any(cast("Mapping[str, int]", row["omitted"]).values()) for row in matches
        )
        or any(row["omitted_inventory_nodes"] for row in inventory)
        or predicate is not None
        and bool(predicate["omitted_selection_count"])
    )
    return {
        "selector": requested,
        "package_identity": package_identity,
        "match_count": len(selections),
        "matches": matches,
        "ambiguity": {
            "multiple_selections": len(selections) > 1,
            "multiple_versions": len({row["version"] for row in selections}) > 1,
            "multiple_contexts": len(
                {
                    context
                    for row in selections
                    for context in cast("Sequence[str]", row["contexts"])
                    if context in contexts
                }
            )
            > 1,
            "uniqueness": "not-established",
        },
        "contexts": inventory,
        "truncation": "truncated" if truncated else "complete",
        "bounds": {"max_results": max_results},
        "evidence_scope": "retained-dependency-observation",
        "authority": "qualified-external-observation",
        "producer_authority": "caller-claimed",
        **({"version_predicate": predicate} if predicate is not None else {}),
    }


@dataclass(frozen=True)
class _QueryRequest:
    operation: str
    node_id: str
    target_id: str
    component_id: str
    context: str
    module: str
    max_depth: int
    max_results: int
    max_visits: int
    declared_contexts: frozenset[str]


@dataclass(frozen=True)
class _QueryEvidence:
    result: object
    source_complete: bool
    negative_evidence: str
    omissions: list[dict[str, object]]
    visited: int = 0


def _query_request(
    observation: Mapping[str, object],
    request: Mapping[str, object],
) -> _QueryRequest:
    """Qualify request syntax and declared scope before operation-specific checks."""
    operation = _text(
        request.get("operation"), label="dependency query operation", required=True
    )
    if operation not in _OPERATION_QUERY_FIELDS:
        raise ValueError(f"unsupported dependency query operation: {operation}")
    unknown_fields = sorted(set(request) - _QUERY_FIELDS)
    if unknown_fields:
        raise ValueError(f"unknown dependency query field: {unknown_fields[0]}")
    irrelevant_fields = sorted(set(request) - _OPERATION_QUERY_FIELDS[operation])
    if irrelevant_fields:
        raise ValueError(
            "dependency query field is not valid for "
            f"{operation}: {irrelevant_fields[0]}"
        )
    max_depth, max_results, max_visits = _bounds(request)
    node_id = _text(request.get("node_id"), label="dependency query node_id")
    target_id = _text(request.get("target_id"), label="dependency query target_id")
    component_id = _text(
        request.get("component_id"), label="dependency query component_id"
    )
    context = _text(request.get("context"), label="dependency query context")
    module = _text(request.get("module"), label="dependency query module")
    declared_contexts = frozenset(
        str(value)
        for value in cast(Iterable, observation.get("contexts", ()))
        if str(value)
    )
    if context and context not in declared_contexts:
        raise ValueError(f"unknown dependency query context: {context}")
    return _QueryRequest(
        operation=operation,
        node_id=node_id,
        target_id=target_id,
        component_id=component_id,
        context=context,
        module=module,
        max_depth=max_depth,
        max_results=max_results,
        max_visits=max_visits,
        declared_contexts=declared_contexts,
    )


def _require_selected_query_node(
    selections: Mapping[str, Mapping[str, object]],
    value: str,
    *,
    operation: str,
    field: str = "node_id",
) -> None:
    """Keep required-node and unknown-node failures distinct and ordered."""
    if not value:
        raise ValueError(f"{operation} query requires {field}")
    if value not in selections:
        raise ValueError(f"unknown dependency query {field}: {value}")


def _lookup_query(
    observation: Mapping[str, object],
    query: _QueryRequest,
    selections: Mapping[str, Mapping[str, object]],
) -> _QueryEvidence:
    """Qualify lookup absence over all matching rows before limiting the preview."""
    rows: Sequence[object]
    absence_rows_complete = True
    if query.operation == "component":
        if not query.component_id:
            raise ValueError("component query requires component_id")
        rows = [
            dict(row)
            for row in cast(Iterable, observation.get("components", ()))
            if isinstance(row, Mapping)
            and str(row.get("component_id") or "") == query.component_id
        ]
        coverage_kind = "selection"
        absent = not rows
    elif query.operation == "inventory":
        rows = [
            dict(row)
            for row in cast(Iterable, observation.get("inventory", ()))
            if isinstance(row, Mapping)
            and (not query.node_id or str(row.get("node_id") or "") == query.node_id)
            and (not query.context or str(row.get("context") or "") == query.context)
        ]
        coverage_kind = "resolved-inventory"
        absent = bool(query.node_id) and not rows
    elif query.operation == "contexts":
        _require_selected_query_node(
            selections, query.node_id, operation=query.operation
        )
        rows = [
            str(value)
            for value in cast(Iterable, selections[query.node_id].get("contexts", ()))
            if value
        ]
        coverage_kind = "selection"
        absent = False
    else:
        if not query.module:
            raise ValueError("module-owners query requires module")
        ownership_rows = [
            dict(row)
            for row in cast(Iterable, observation.get("module_ownership", ()))
            if isinstance(row, Mapping)
            and str(row.get("module") or "") == query.module
            and (not query.context or str(row.get("context") or "") == query.context)
        ]
        rows = ownership_rows
        coverage_kind = "module-ownership"
        absent = not any(row.get("owners") for row in ownership_rows)
        absence_rows_complete = all(
            row.get("completeness") == "complete" for row in ownership_rows
        )
    source_complete = _coverage_complete(
        observation, context=query.context, kind=coverage_kind
    )
    negative_evidence = "not-applicable"
    if absent:
        negative_evidence = (
            "admissible-within-declared-scope"
            if source_complete and absence_rows_complete
            else "not-admissible"
        )
    omissions: list[dict[str, object]] = []
    return _QueryEvidence(
        result=_limited(rows, max_results=query.max_results, omissions=omissions),
        source_complete=source_complete,
        negative_evidence=negative_evidence,
        omissions=omissions,
    )


def _traverse_query(
    query: _QueryRequest,
    selections: Mapping[str, Mapping[str, object]],
    outgoing: _TopologyEdges,
    incoming: _TopologyEdges,
) -> tuple[object, int, list[dict[str, object]]]:
    """Select the bounded traversal owner without altering its rows or omissions."""
    if query.operation in {"dependencies", "dependents"}:
        return _walk(
            query.node_id,
            outgoing if query.operation == "dependencies" else incoming,
            selections,
            max_depth=query.max_depth,
            max_results=query.max_results,
            max_visits=query.max_visits,
        )
    if query.operation == "reachability":
        return _reachability(
            query.node_id,
            query.target_id,
            outgoing,
            max_depth=query.max_depth,
            max_visits=query.max_visits,
        )
    return _paths(
        query.node_id,
        query.target_id,
        outgoing,
        max_depth=query.max_depth,
        max_results=query.max_results,
        max_visits=query.max_visits,
    )


def _graph_query(
    observation: Mapping[str, object],
    query: _QueryRequest,
    selections: Mapping[str, Mapping[str, object]],
    relationships: Sequence[Mapping[str, object]],
) -> _QueryEvidence:
    """Qualify graph endpoints and coverage, retaining bounded traversal uncertainty."""
    _require_selected_query_node(selections, query.node_id, operation=query.operation)
    has_target = query.operation in {"reachability", "paths"}
    if has_target:
        _require_selected_query_node(
            selections, query.target_id, operation=query.operation, field="target_id"
        )
    if not query.context and len(query.declared_contexts) > 1:
        raise ValueError("graph query requires context for multi-context observation")
    if query.context and query.context not in cast(
        Iterable, selections[query.node_id].get("contexts", ())
    ):
        raise ValueError(
            "dependency query node_id not selected in context: "
            f"{query.node_id}:{query.context}"
        )
    source_complete = _coverage_complete(observation, context=query.context)
    outgoing, incoming = _adjacency(relationships, selections)
    if (
        has_target
        and query.context
        and query.context
        not in cast(Iterable, selections[query.target_id].get("contexts", ()))
    ):
        raise ValueError(
            "dependency query target_id not selected in context: "
            f"{query.target_id}:{query.context}"
        )
    result, visited, omissions = _traverse_query(query, selections, outgoing, incoming)
    negative_evidence = "not-applicable"
    if not result:
        negative_evidence = (
            "admissible-within-declared-scope"
            if source_complete and not omissions
            else "not-admissible"
        )
    if query.operation == "reachability":
        result = {"reachable": result, "negative_evidence": negative_evidence}
        negative_evidence = "not-applicable"
    return _QueryEvidence(
        result=result,
        source_complete=source_complete,
        negative_evidence=negative_evidence,
        omissions=omissions,
        visited=visited,
    )


def dependency_query(
    observation: Mapping[str, object],
    request: Mapping[str, object],
) -> dict[str, object]:
    query = _query_request(observation, request)
    selections = {
        str(row["node_id"]): row
        for row in cast(Iterable, observation.get("selections", ()))
        if isinstance(row, Mapping) and row.get("node_id")
    }
    relationships = [
        row
        for row in cast(Iterable, observation.get("relationships", ()))
        if isinstance(row, Mapping)
        and (not query.context or str(row.get("context") or "") == query.context)
    ]
    if query.operation in {"component", "inventory", "contexts", "module-owners"}:
        evidence = _lookup_query(observation, query, selections)
    else:
        evidence = _graph_query(observation, query, selections, relationships)

    return {
        "schema": "hashmarks.dependency-query-result.v1",
        "operation": query.operation,
        "context": query.context or None,
        "result": evidence.result,
        "bounds": {
            "max_depth": query.max_depth,
            "max_results": query.max_results,
            "max_visits": query.max_visits,
            "visited": evidence.visited,
        },
        "completeness": (
            "complete"
            if not evidence.omissions and evidence.source_complete
            else "incomplete"
        ),
        "negative_evidence": evidence.negative_evidence,
        "omissions": evidence.omissions,
        "authority": "qualified-external-observation",
        "producer_authority": "caller-claimed",
        "causation": "not-inferred",
    }


def dependency_queries(
    observation: Mapping[str, object],
    requests: Sequence[Mapping[str, object]],
) -> dict[str, object]:
    if not isinstance(requests, Sequence) or isinstance(
        requests, (str, bytes, bytearray)
    ):
        raise ValueError("dependency queries must be a sequence")
    if len(requests) > MAX_QUERIES:
        raise ValueError(f"dependency queries exceeds {MAX_QUERIES} entries")
    results = []
    for request in requests:
        if not isinstance(request, Mapping):
            raise ValueError("each dependency query must be an object")
        results.append(dependency_query(observation, request))
    return {
        "schema": "hashmarks.dependency-query-batch.v1",
        "observation_identity": observation.get("observation_identity"),
        "results": results,
        "authority": "qualified-external-observation",
        "producer_authority": "caller-claimed",
        "causation": "not-inferred",
    }
