"""Only an omitted filter can widen the requested dependency scope."""

from __future__ import annotations

from pathlib import Path

import pytest
from contract_assertions import assert_records
from test_dependency_authority_adversarial import _source_loss_snapshot
from test_dependency_query_contract_preservation import _query_observation
from test_dependency_resolution_evidence import _snapshot_v3

from hashmarks import CodeMap
from hashmarks.codemap.dependency_resolution_query import dependency_query


@pytest.mark.parametrize("field", ["node_id", "context"])
@pytest.mark.parametrize("value", [None, "", " \t\n"])
def test_inventory_rejects_an_invalid_filter_in_a_batch(
    tmp_path: Path, field: str, value: str | None
) -> None:
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        observation = cm.dependencies.observe(_snapshot_v3())
        all_rows = {"operation": "inventory"}
        invalid = {**all_rows, field: value}
        reason = "must be a string" if value is None else "must not be empty"
        with pytest.raises(ValueError, match=f"dependency query {field} {reason}"):
            cm.dependencies.queries(observation, [all_rows, invalid])


def test_inventory_omission_and_trimmed_filters_select_distinct_scopes() -> None:
    observation = _query_observation()
    rows = assert_records(observation["inventory"])
    inventory = {"operation": "inventory"}
    assert dependency_query(observation, inventory)["result"] == rows
    selected = {**inventory, "node_id": " leaf@1 "}
    assert dependency_query(observation, selected)["result"] == [
        row for row in rows if row["node_id"] == "leaf@1"
    ]
    scoped = {**inventory, "context": " runtime "}
    assert dependency_query(observation, scoped)["result"] == [
        row for row in rows if row["context"] == "runtime"
    ]


@pytest.mark.parametrize("value", [None, "", " \t"])
def test_invalid_context_cannot_select_all_module_owners(value: str | None) -> None:
    owners = {"operation": "module-owners", "module": "library"}
    observation = _query_observation()
    assert (
        dependency_query(observation, owners)["result"]
        == observation["module_ownership"]
    )
    with pytest.raises(ValueError, match="dependency query context"):
        dependency_query(observation, {**owners, "context": value})


@pytest.mark.parametrize("value", [None, "", " \t"])
def test_single_context_graph_still_validates_an_explicit_context(
    tmp_path: Path, value: str | None
) -> None:
    graph = {"operation": "dependencies", "node_id": "example@1"}
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        snapshot = _source_loss_snapshot()
        cm.dependencies.codemap(snapshot, [graph])
        with pytest.raises(ValueError, match="dependency query context"):
            cm.dependencies.codemap(snapshot, [{**graph, "context": value}])


@pytest.mark.parametrize(
    ("operation", "field", "limit"),
    [
        ("inventory", "node_id", 512),
        ("component", "component_id", 512),
        ("module-owners", "module", 4096),
    ],
)
def test_out_of_domain_filter_cannot_establish_absence(
    operation: str, field: str, limit: int
) -> None:
    observation = _query_observation()
    name = "x" * limit
    query = {"operation": operation, field: f" {name} "}
    result = dependency_query(observation, query)
    assert result["negative_evidence"] == "admissible-within-declared-scope"
    with pytest.raises(ValueError, match=f"dependency query {field} exceeds"):
        dependency_query(observation, {**query, field: name + "x"})
