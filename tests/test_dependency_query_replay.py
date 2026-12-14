"""Controls for the retained differential, separate from the frozen query tests."""

from __future__ import annotations

import runpy
from pathlib import Path
from types import SimpleNamespace

import pytest

from hashmarks.codemap import engine

_REPLAY = (
    Path(__file__).resolve().parents[1]
    / "docs/qualification/evidence/dependency-query-refactor-20261214/replay_queries.py"
)


@pytest.mark.parametrize(
    ("replacement", "matches"),
    [
        ({"path": ["a", "b"], "reachable": True, "visited": 1}, True),
        ({"visited": 1.0, "reachable": True, "path": ["a", "b"]}, False),
        ({"visited": 1, "reachable": 1, "path": ["a", "b"]}, False),
        ({"visited": 1, "reachable": True, "path": ["b", "a"]}, False),
    ],
)
def test_replay_compares_nested_json_values(
    monkeypatch: pytest.MonkeyPatch, replacement: dict[str, object], matches: bool
) -> None:
    review = runpy.run_path(str(_REPLAY))["_run_review"]
    monkeypatch.setitem(review.__globals__, "FIXTURES", 1)
    original = {"visited": 1, "reachable": True, "path": ["a", "b"]}
    baseline = SimpleNamespace(dependency_query=lambda *_: {"result": [original]})
    candidate = SimpleNamespace(dependency_query=lambda *_: {"result": [replacement]})
    receipt = review(baseline, candidate, engine)
    assert (receipt["equal_outcomes"] > 0) is matches
    assert bool(receipt["mismatches"]) is not matches
    assert receipt["input_mutations"] == 0


@pytest.mark.parametrize("reject", [False, True])
@pytest.mark.parametrize("change", ["none", "observation", "request"])
def test_replay_detects_type_only_input_mutations(change: str, reject: bool) -> None:
    query_outcome = runpy.run_path(str(_REPLAY))["_query_outcome"]

    def query(observation: dict, request: dict) -> dict:
        if change == "observation":
            observation["repository_binding"]["codemap_generation"] = 1.0
        if change == "request":
            request["max_results"] = True
        if reject:
            raise ValueError("invalid query")
        return {}

    outcome, mutated = query_outcome(
        SimpleNamespace(dependency_query=query),
        {"repository_binding": {"codemap_generation": 1}},
        {"max_results": 1},
    )
    assert outcome == (
        ("error", "ValueError", "invalid query") if reject else ("result", {})
    )
    assert mutated is (change != "none")
