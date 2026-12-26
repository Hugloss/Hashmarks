"""Detached projections preserve locality evidence and its limits."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from contract_assertions import assert_object, assert_records
from test_structural_locality import _codemap, _write

from hashmarks import LocalityEvidence, locality_evidence


def test_locality_evidence_projects_target_without_reobservation(
    tmp_path: Path,
) -> None:
    _write(
        tmp_path,
        "api.py",
        "def helper():\n    return 1\n\ndef adapter():\n    return helper()\n",
    )
    with _codemap(tmp_path) as cm:
        packet = cm.structure.locality("api.py::adapter", max_depth=1)
    view = locality_evidence(packet)
    assert isinstance(view, LocalityEvidence)
    assert view.target == "api.py::adapter"
    assert view.evidence_identity == packet["evidence_identity"]
    assert view.nodes == tuple(assert_records(packet["nodes"]))
    target = view.target_node()
    assert target is not None and target["symbol_id"] == view.target_symbol_id
    assert target["qualname"] == "adapter"
    assert view.node(view.target_symbol_id) == target
    assert view.node("missing-symbol") is None
    target["qualname"] = "forged"
    assert assert_object(view.target_node())["qualname"] == "adapter"
    with pytest.raises(ValueError):
        view.node("")
    with pytest.raises(ValueError):
        locality_evidence({"schema": "unknown"})


def test_locality_evidence_requires_identity_bindings(tmp_path: Path) -> None:
    _write(tmp_path, "api.py", "def target():\n    return 1\n")
    with _codemap(tmp_path) as cm:
        packet = cm.structure.locality("api.py::target", max_depth=1)
    for key in ("target_symbol_id", "repository_identity", "evidence_identity"):
        changed = dict(packet)
        del changed[key]
        with pytest.raises(ValueError):
            locality_evidence(changed)
    assert json.dumps(packet)  # Packet itself remains JSON-serializable.


def test_locality_view_rejects_missing_or_ambiguous_evidence(tmp_path: Path) -> None:
    _write(tmp_path, "api.py", "def target():\n    return 1\n")
    with _codemap(tmp_path) as cm:
        packet = cm.structure.locality("./api.py::target")
    view = locality_evidence(packet)
    assert view.target_symbol_id == "api.py::target"
    nodes = assert_records(packet["nodes"])
    for changed in (
        {"nodes": []},
        {"nodes": nodes + nodes},
        {"target": "other.py::target"},
        {"source_identity": "mismatch"},
        {"nodes": [{**nodes[0], "qualname": "other"}]},
    ):
        with pytest.raises(ValueError):
            locality_evidence({**packet, **changed})
    for key in ("edges", "bounds", "unresolved_calls"):
        with pytest.raises(ValueError):
            locality_evidence({k: v for k, v in packet.items() if k != key})
