"""Returned query rows cannot mutate their observation or neighboring results."""

from __future__ import annotations

from copy import deepcopy
from pathlib import Path

import pytest
from contract_assertions import assert_object, assert_records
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
