"""Direct query-owner contracts; v3 integration tests own source qualification."""

from __future__ import annotations

from copy import deepcopy

import pytest
from contract_assertions import assert_array, assert_object, assert_records

from hashmarks.codemap.dependency_resolution_query import (
    dependency_queries,
    dependency_query,
)


def _query_observation() -> dict[str, object]:
    contexts = ["compile", "runtime"]
    components = ["app", "helper", "leaf"]
    return {
        "observation_identity": "query-contract-observation",
        "contexts": contexts,
        "components": [
            {"component_id": name, "name": name, "ecosystem": "test"}
            for name in components
        ],
        "selections": [
            {
                "node_id": f"{name}@1",
                "component_id": name,
                "version": "1",
                "contexts": contexts,
            }
            for name in components
        ],
        "inventory": [
            {"node_id": f"{name}@1", "context": context}
            for context in contexts
            for name in components
        ],
        "relationships": [
            {"source": "app@1", "target": "helper@1", "context": "compile"},
            {"source": "app@1", "target": "helper@1", "context": "runtime"},
            {"source": "helper@1", "target": "leaf@1", "context": "runtime"},
        ],
        "module_ownership": [
            {
                "module": "library",
                "context": "compile",
                "owners": [],
                "completeness": "complete",
            },
            {
                "module": "library",
                "context": "runtime",
                "owners": ["leaf@1"],
                "completeness": "complete",
            },
        ],
        "coverage": [
            {
                "kind": kind,
                "context": context,
                "completeness": "complete",
                "truncation": "complete",
            }
            for context in contexts
            for kind in (
                "selection",
                "resolved-inventory",
                "module-ownership",
                "resolution-graph",
            )
        ],
    }


def test_query_operations_preserve_packets_batch_order_and_input_values() -> None:
    observation = _query_observation()
    requests: list[dict[str, object]] = [
        {"operation": "component", "component_id": "leaf"},
        {"operation": "inventory", "node_id": "leaf@1", "context": "runtime"},
        {"operation": "contexts", "node_id": "leaf@1"},
        {"operation": "module-owners", "module": "library", "context": "runtime"},
        {"operation": "dependencies", "node_id": "app@1", "context": "runtime"},
        {"operation": "dependents", "node_id": "leaf@1", "context": "runtime"},
        {
            "operation": "paths",
            "node_id": "app@1",
            "target_id": "leaf@1",
            "context": "runtime",
        },
        {
            "operation": "reachability",
            "node_id": "app@1",
            "target_id": "leaf@1",
            "context": "runtime",
        },
    ]
    frozen = deepcopy((observation, requests))
    selections = assert_records(observation["selections"])
    expected_results = [
        [assert_records(observation["components"])[2]],
        [{"node_id": "leaf@1", "context": "runtime"}],
        ["compile", "runtime"],
        [assert_records(observation["module_ownership"])[1]],
        [
            {"node_id": "helper@1", "depth": 1, "selection": selections[1]},
            {"node_id": "leaf@1", "depth": 2, "selection": selections[2]},
        ],
        [
            {"node_id": "helper@1", "depth": 1, "selection": selections[1]},
            {"node_id": "app@1", "depth": 2, "selection": selections[0]},
        ],
        [["app@1", "helper@1", "leaf@1"]],
        {"reachable": True, "negative_evidence": "not-applicable"},
    ]
    results = [dependency_query(observation, request) for request in requests]
    for request, result, expected, visited in zip(
        requests, results, expected_results, [0, 0, 0, 0, 2, 2, 2, 2], strict=True
    ):
        assert result == {
            "schema": "hashmarks.dependency-query-result.v1",
            "operation": request["operation"],
            "context": request.get("context"),
            "result": expected,
            "bounds": {
                "max_depth": 8,
                "max_results": 100,
                "max_visits": 1024,
                "visited": visited,
            },
            "completeness": "complete",
            "negative_evidence": "not-applicable",
            "omissions": [],
            "authority": "qualified-external-observation",
            "producer_authority": "caller-claimed",
            "causation": "not-inferred",
        }
    assert dependency_queries(observation, requests) == {
        "schema": "hashmarks.dependency-query-batch.v1",
        "observation_identity": observation["observation_identity"],
        "results": results,
        "authority": "qualified-external-observation",
        "producer_authority": "caller-claimed",
        "causation": "not-inferred",
    }
    assert (observation, requests) == frozen


@pytest.mark.parametrize(
    ("later_owners", "later_completeness", "negative_evidence"),
    [
        (["leaf@1"], "complete", "not-applicable"),
        ([], "unknown", "not-admissible"),
        ([], "complete", "admissible-within-declared-scope"),
    ],
)
def test_module_owner_absence_uses_rows_beyond_the_result_preview(
    later_owners: list[str], later_completeness: str, negative_evidence: str
) -> None:
    observation = _query_observation()
    rows = assert_records(observation["module_ownership"])
    rows[1]["owners"] = later_owners
    rows[1]["completeness"] = later_completeness
    result = dependency_query(
        observation,
        {"operation": "module-owners", "module": "library", "max_results": 1},
    )
    assert result["result"] == [rows[0]]
    assert result["omissions"] == [{"reason": "result-limit", "omitted": 1}]
    assert result["completeness"] == "incomplete"
    assert result["negative_evidence"] == negative_evidence


@pytest.mark.parametrize("complete", [True, False])
def test_empty_inventory_enumeration_is_distinct_from_explicit_absence(
    complete: bool,
) -> None:
    observation = _query_observation()
    observation["inventory"] = []
    for row in assert_records(observation["coverage"]):
        if row["kind"] == "resolved-inventory":
            row["completeness"] = "complete" if complete else "incomplete"
    all_inventory = dependency_query(observation, {"operation": "inventory"})
    selected_inventory = dependency_query(
        observation, {"operation": "inventory", "node_id": "leaf@1"}
    )
    assert all_inventory["result"] == selected_inventory["result"] == []
    assert all_inventory["completeness"] == selected_inventory["completeness"]
    assert all_inventory["completeness"] == ("complete" if complete else "incomplete")
    assert all_inventory["negative_evidence"] == "not-applicable"
    assert selected_inventory["negative_evidence"] == (
        "admissible-within-declared-scope" if complete else "not-admissible"
    )


@pytest.mark.parametrize("complete", [True, False])
def test_reachability_absence_remains_nested_in_its_result(complete: bool) -> None:
    observation = _query_observation()
    for row in assert_records(observation["coverage"]):
        if row["kind"] == "resolution-graph":
            row["completeness"] = "complete" if complete else "incomplete"
    result = dependency_query(
        observation,
        {
            "operation": "reachability",
            "node_id": "leaf@1",
            "target_id": "app@1",
            "context": "runtime",
        },
    )
    assert result["result"] == {
        "reachable": False,
        "negative_evidence": (
            "admissible-within-declared-scope" if complete else "not-admissible"
        ),
    }
    assert result["negative_evidence"] == "not-applicable"
    assert result["completeness"] == ("complete" if complete else "incomplete")
    assert result["omissions"] == []
    assert assert_object(result["bounds"])["visited"] == 0


@pytest.mark.parametrize(
    ("query_request", "message"),
    [
        (
            {"operation": "unsupported", "unexpected": True, "max_results": False},
            "unsupported dependency query operation: unsupported",
        ),
        (
            {
                "operation": "inventory",
                "unexpected": True,
                "target_id": "app@1",
                "max_results": False,
            },
            "unknown dependency query field: unexpected",
        ),
        (
            {"operation": "component", "node_id": False, "max_results": False},
            "dependency query field is not valid for component: node_id",
        ),
        (
            {"operation": "dependencies", "node_id": False, "max_depth": 0},
            "max_depth must be between 1 and 16",
        ),
        (
            {"operation": "dependencies", "node_id": False, "context": "missing"},
            "dependency query node_id must be a string",
        ),
        (
            {"operation": "paths", "context": "missing"},
            "unknown dependency query context: missing",
        ),
        (
            {"operation": "paths", "node_id": "missing"},
            "unknown dependency query node_id: missing",
        ),
        (
            {"operation": "paths", "node_id": "app@1"},
            "paths query requires target_id",
        ),
        (
            {"operation": "paths", "node_id": "app@1", "target_id": "missing"},
            "unknown dependency query target_id: missing",
        ),
        (
            {"operation": "paths", "node_id": "app@1", "target_id": "leaf@1"},
            "graph query requires context for multi-context observation",
        ),
    ],
)
def test_query_validation_preserves_first_failure(
    query_request: dict[str, object], message: str
) -> None:
    with pytest.raises(ValueError) as error:
        dependency_query(_query_observation(), query_request)
    assert str(error.value) == message


def test_mixed_batch_does_not_carry_query_omissions_or_negative_authority() -> None:
    observation = _query_observation()
    packet = dependency_queries(
        observation,
        [
            {"operation": "contexts", "node_id": "app@1", "max_results": 1},
            {"operation": "component", "component_id": "missing"},
            {"operation": "component", "component_id": "app"},
        ],
    )
    bounded, absent, present = assert_records(packet["results"])
    assert bounded["omissions"] == [{"reason": "result-limit", "omitted": 1}]
    assert bounded["completeness"] == "incomplete"
    assert absent["negative_evidence"] == "admissible-within-declared-scope"
    assert absent["completeness"] == "complete"
    assert absent["omissions"] == []
    assert present["negative_evidence"] == "not-applicable"
    assert present["completeness"] == "complete"
    assert present["omissions"] == []
    assert len(assert_array(present["result"])) == 1
