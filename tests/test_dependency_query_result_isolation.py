"""Returned query rows cannot mutate their observation or neighboring results."""

from __future__ import annotations

from copy import deepcopy
from pathlib import Path

import pytest
from contract_assertions import assert_array, assert_object, assert_records
from test_dependency_package_query import _package_snapshot
from test_dependency_resolution_evidence import _snapshot_v3

from hashmarks import CodeMap


def _clear_nested_values(value: object) -> None:
    """Simulate a consumer discarding fields, including nested claims."""
    if isinstance(value, dict):
        for child in value.values():
            _clear_nested_values(child)
        value.clear()
    elif isinstance(value, list):
        for child in value:
            _clear_nested_values(child)
        value.clear()


@pytest.mark.parametrize(
    "query",
    [
        {"operation": "component", "component_id": "library"},
        {"operation": "inventory", "context": "compile", "max_results": 1},
        {"operation": "contexts", "node_id": "library@1"},
        {"operation": "module-owners", "module": "library.api", "context": "compile"},
        {"operation": "dependencies", "node_id": "app@1", "context": "compile"},
        {"operation": "dependents", "node_id": "library@1", "context": "compile"},
        {
            "operation": "paths",
            "node_id": "app@1",
            "target_id": "library@1",
            "context": "compile",
        },
        {
            "operation": "reachability",
            "node_id": "app@1",
            "target_id": "library@1",
            "context": "compile",
        },
    ],
    ids=lambda query: query["operation"],
)
def test_mutating_one_result_preserves_the_observation_and_sibling(
    tmp_path: Path, query: dict[str, object]
) -> None:
    snapshot = _snapshot_v3()
    snapshot["module_ownership"] = [
        {
            "module": "library.api",
            "context": "compile",
            "owners": ["library@1", "inventory-only@1"],
            "completeness": "complete",
            "evidence_sources": ["list:compile"],
        }
    ]
    requests = [query, query]
    inputs = deepcopy((snapshot, requests))
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        packet = cm.dependencies.codemap(snapshot, requests)
        observation = assert_object(packet["observation"])
        batch = assert_object(packet["queries"])
        first, sibling = assert_records(batch["results"])
        assert first["result"] and first == sibling
        frozen = deepcopy(observation)
        expected = deepcopy(batch)

        _clear_nested_values(first)

        assert (snapshot, requests) == inputs
        assert observation == frozen
        assert sibling == assert_records(expected["results"])[1]
        assert cm.dependencies.queries(observation, requests) == expected


def _two_version_snapshot() -> dict[str, object]:
    snapshot = _package_snapshot()
    for component in assert_records(snapshot["components"]):
        if component["component_id"] == "library":
            component["ecosystem"] = "pypi"
    # Both versions own library.api and both are endpoints of the same edge.
    assert_array(snapshot["relationships"]).append(
        {
            "source": "library@1",
            "target": "library@2",
            "kind": "dependency",
            "context": "compile",
            "effective_scope": "compile",
            "evidence_sources": ["tree:compile"],
        }
    )
    return snapshot


@pytest.mark.parametrize("section", ["relationships", "module_ownership", "selection"])
def test_package_match_cannot_mutate_another_match_or_predicate_preview(
    tmp_path: Path, section: str
) -> None:
    selector = {"ecosystem": "pypi", "name": "library"}
    selectors = [
        selector,
        {**selector, "version_predicate": {"dialect": "pep440", "expression": ">=1"}},
    ]
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        observation = cm.dependencies.observe(_two_version_snapshot())
        inputs = deepcopy((observation, selectors))
        packet = cm.dependencies.projection(observation, packages=selectors)
        replay = cm.dependencies.requalify(packet)
        assert replay == packet
        packages = assert_records(packet["packages"])
        selected = next(row for row in packages if "version_predicate" in row)
        plain = next(row for row in packages if "version_predicate" not in row)
        first, sibling = assert_records(selected["matches"])
        assert first[section] and sibling[section]
        neighbors = (sibling, selected["version_predicate"], plain)
        expected = deepcopy(neighbors)

        _clear_nested_values(first[section])

        assert neighbors == expected
        assert packet["observation"] == observation
        assert (observation, selectors) == inputs
        assert replay == cm.dependencies.projection(observation, packages=selectors)
