from __future__ import annotations

import dataclasses
import json

import pytest

from hashmarks import records
from hashmarks.codemap import EvidenceVisibility as FacadeVisibility
from hashmarks.codemap.model import SearchHit
from hashmarks.records import (
    CODEMAP_SCHEMA,
    DERIVED_NODE_SCHEMA,
    ArtifactBinding,
    DerivedNode,
    EdgeRecord,
    EvidenceVisibility,
    LexicalRecord,
    NativeFileEdge,
    ParsedArtifact,
    ProjectEdge,
    ProjectNode,
    SymbolRecord,
    qualified_symbol_span,
)


def _assert_frozen(record: object, field: str) -> None:
    with pytest.raises(dataclasses.FrozenInstanceError):
        setattr(record, field, 11)


def test_records_is_the_sole_defining_owner() -> None:
    for name in (
        "EvidenceVisibility",
        "SymbolRecord",
        "EdgeRecord",
        "LexicalRecord",
        "ArtifactBinding",
        "ParsedArtifact",
        "DerivedNode",
        "ProjectNode",
        "ProjectEdge",
        "NativeFileEdge",
        "qualified_symbol_span",
    ):
        assert getattr(records, name).__module__ == "hashmarks.records"
    assert FacadeVisibility is EvidenceVisibility
    _assert_frozen(SearchHit("a.py", 1.0, "symbol"), "score")


def test_qualified_symbol_span_requires_ordered_native_lines() -> None:
    assert qualified_symbol_span(1, 3, line_count=5) == (1, 3)
    assert qualified_symbol_span(0, 3) is None
    assert qualified_symbol_span(3, 2) is None
    assert qualified_symbol_span("1", 3) is None
    assert qualified_symbol_span(1, 6, line_count=5) is None


def test_parsed_artifact_round_trip_preserves_schema_and_fields() -> None:
    artifact = ParsedArtifact(
        "key",
        "digest",
        "python",
        "parser",
        10,
        "outline",
        symbols=(SymbolRecord("f", "f", "function", "def f():", 1, 2, 1, 2),),
        edges=(EdgeRecord(None, "call", "g"),),
        lexical=(LexicalRecord("f", 1),),
    )
    payload = artifact.as_dict()
    assert payload["schema"] == CODEMAP_SCHEMA == "hashmarks.codemap.v1"
    assert json.loads(json.dumps(payload, sort_keys=True))["symbols"][0]["lines"] == [
        1,
        2,
    ]
    assert artifact.binding() == ArtifactBinding("key", "digest", "python", "parser")
    _assert_frozen(artifact, "full_tokens")


def test_derived_node_identity_and_producer_are_stable() -> None:
    node = DerivedNode("x.py", "content", "sha256:1", (), ())
    assert node.node_id == "x.py::content"
    assert node.as_dict() == {
        "schema": DERIVED_NODE_SCHEMA,
        "node_id": "x.py::content",
        "path": "x.py",
        "kind": "content",
        "identity": "sha256:1",
        "dependencies": [],
        "input_identities": [],
        "producer": "hashmarks.codemap-derived.v1",
    }


def test_graph_records_preserve_constructors_and_defaults() -> None:
    assert ProjectNode("p", "k", ".", "m", "prod").metadata == {}
    assert ProjectEdge("a", "b", "dep", "native", "prod").producer == "prod"
    assert NativeFileEdge("a", "b", "import", "native", "prod").specifier is None
    _assert_frozen(LexicalRecord("t", 1), "line")
