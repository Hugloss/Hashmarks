"""Regression coverage for direct SCIP semantic evidence on existing CodeMap."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from contract_assertions import assert_array, assert_object, assert_records

from hashmarks.codemap import CodeMap
from hashmarks.codemap.structural_locality_delta import structural_locality_delta
from hashmarks.evidence_presentation import present_repository_evidence
from hashmarks.evidence_presentation_response import presentation_response

_BASE = "scip-python python demo 0.1.0 `code`/Base#"
_IMPL = "scip-python python demo 0.1.0 `code`/Impl#"


def _repository(root: Path) -> None:
    (root / "code.py").write_text(
        "class Base:\n    pass\n\nclass Impl(Base):\n    pass\n",
        encoding="utf-8",
    )


def _scip(root: Path, relations: list[dict[str, object]]) -> Path:
    path = root.parent / f"{root.name}-index.json"
    path.write_text(
        json.dumps(
            {
                "metadata": {"toolInfo": {"name": "scip-python", "version": "test"}},
                "documents": [
                    {
                        "relativePath": "code.py",
                        "symbols": [
                            {"symbol": _BASE},
                            {"symbol": _IMPL, "relationships": relations},
                        ],
                        "occurrences": [
                            {
                                "range": [0, 5, 9],
                                "symbol": _BASE,
                                "symbolRoles": 1,
                            },
                            {
                                "range": [3, 6, 10],
                                "symbol": _IMPL,
                                "symbolRoles": 1,
                            },
                        ],
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    return path


def _relations(codemap: CodeMap) -> dict[str, object]:
    packet = codemap.structure.locality("code.py::Impl", refresh=False)
    return assert_object(packet["native_semantic_relationships"])


def test_scip_relationship_flags_are_direct_and_provenance_bound(
    tmp_path: Path,
) -> None:
    _repository(tmp_path)
    index = _scip(
        tmp_path,
        [
            {"symbol": _BASE, "isImplementation": True},
            {"symbol": _BASE, "isImplementation": True},
            {
                "symbol": _BASE,
                "is_reference": True,
                "is_type_definition": True,
            },
            {"symbol": "untrusted", "isImplementation": "true"},
        ],
    )
    with CodeMap(tmp_path, artifact_db=tmp_path / "artifacts.sqlite3") as cm:
        cm.index.sync()
        cm.native.import_scip(index)
        packet = cm.structure.locality("code.py::Impl", refresh=False)
        relations = assert_object(packet["native_semantic_relationships"])
        assert relations["authority"] == "scip-producer-claim-only"
        assert relations["producer_bindings"] == ["scip-python:test"]
        assert relations["negative_evidence_admissible"] is False
        assert relations["truncated"] is False
        assert assert_object(relations["observation_coverage"])["state"] == (
            "current-bounded-observation"
        )
        assert (
            assert_object(relations["observation_coverage"])[
                "negative_evidence_admissible"
            ]
            is False
        )
        capability = assert_records(relations["provider_capabilities"])[0]
        assert capability["declared_capability_state"] == (
            "not-captured-by-scip-adapter"
        )
        assert capability["observed_relationship_kinds_for_scope"] == [
            "implementation",
            "reference",
            "type_definition",
        ]
        source_revision = assert_object(relations["source_revision"])
        assert source_revision["observed_at_import"] == [
            source_revision["observed_current"]
        ]
        assert source_revision["producer_claimed_revision"] is None
        assert source_revision["same_as_current_observation"] is True
        assert source_revision["binding_state"] == "unknown"
        relationships = assert_records(relations["relationships"])
        assert {(row["kind"], row["target_symbol"]) for row in relationships} == {
            ("implementation", _BASE),
            ("reference", _BASE),
            ("type_definition", _BASE),
        }
        assert all(row["path"] == "code.py" for row in relationships)
        assert all(row["line"] == 4 for row in relationships)
        assert all(
            row["source_identity"] == packet["source_identity"] for row in relationships
        )
        implementation = next(
            row for row in relationships if row["kind"] == "implementation"
        )
        assert (
            assert_object(implementation["source_revision"])[
                "producer_claimed_revision"
            ]
            is None
        )
        assert (
            assert_object(implementation["source_revision"])[
                "same_as_current_observation"
            ]
            is True
        )
        resolution = next(
            row
            for row in assert_records(relations["target_resolutions"])
            if row["producer"] == "scip-python:test" and row["target_symbol"] == _BASE
        )
        assert resolution["state"] == "unique-candidate"
        assert assert_records(resolution["candidates"])[0]["code_map_symbol_ids"] == [
            "code.py::Base"
        ]
        # SCIP implements-claims do not turn into proven call edges.
        assert not any(
            row.get("target_text") == _BASE for row in assert_records(packet["edges"])
        )


def test_scip_relationship_claims_are_excluded_after_source_changes(
    tmp_path: Path,
) -> None:
    _repository(tmp_path)
    index = _scip(tmp_path, [{"symbol": _BASE, "isImplementation": True}])
    with CodeMap(tmp_path, artifact_db=tmp_path / "artifacts.sqlite3") as cm:
        cm.index.sync()
        cm.native.import_scip(index)
        (tmp_path / "code.py").write_text(
            "class Base:\n    pass\n\nclass Impl(Base):\n    pass\n\n# changed\n",
            encoding="utf-8",
        )
        cm.index.sync(["code.py"])
        stale = cm.structure.locality("code.py::Impl", refresh=False)
        stale_relations = assert_object(stale["native_semantic_relationships"])
        assert stale_relations["producer_bindings"] == []
        assert stale_relations["relationships"] == []
        assert assert_object(stale_relations["observation_coverage"])["state"] == (
            "stale-provider-observation"
        )
        assert (
            assert_records(stale_relations["provider_capabilities"])[0]["freshness"]
            == "stale"
        )


def test_scip_relationship_truncation_and_reimport_replacement(
    tmp_path: Path,
) -> None:
    _repository(tmp_path)
    index = _scip(
        tmp_path,
        [{"symbol": f"index-symbol-{i}", "isImplementation": True} for i in range(65)],
    )
    with CodeMap(tmp_path, artifact_db=tmp_path / "artifacts.sqlite3") as cm:
        cm.index.sync()
        cm.native.import_scip(index)
        observed = _relations(cm)
        assert observed["truncated"] is True
        assert len(assert_array(observed["relationships"])) == 64
        assert observed["negative_evidence_admissible"] is False

        _scip(tmp_path, [])
        cm.native.import_scip(index)
        replacement = _relations(cm)
        assert replacement["truncated"] is False
        assert replacement["relationships"] == []
        assert replacement["producer_bindings"] == ["scip-python:test"]
        assert replacement["negative_evidence_admissible"] is False


def test_scip_relationship_target_reports_ambiguous_candidates(
    tmp_path: Path,
) -> None:
    _repository(tmp_path)
    (tmp_path / "other.py").write_text("class Base:\n    pass\n", encoding="utf-8")
    index = _scip(tmp_path, [{"symbol": _BASE, "isImplementation": True}])
    value = json.loads(index.read_text(encoding="utf-8"))
    value["documents"].append(
        {
            "relativePath": "other.py",
            "symbols": [{"symbol": _BASE}],
            "occurrences": [{"range": [0, 5, 9], "symbol": _BASE, "symbolRoles": 1}],
        }
    )
    index.write_text(json.dumps(value), encoding="utf-8")
    with CodeMap(tmp_path, artifact_db=tmp_path / "artifacts.sqlite3") as cm:
        cm.index.sync()
        cm.native.import_scip(index)
        packet = cm.structure.locality("code.py::Impl")
    relations = assert_object(packet["native_semantic_relationships"])
    resolution = assert_records(relations["target_resolutions"])[0]
    assert resolution["state"] == "ambiguous-candidates"
    assert {
        symbol_id
        for candidate in assert_records(resolution["candidates"])
        for symbol_id in assert_array(candidate["code_map_symbol_ids"])
    } == {"code.py::Base", "other.py::Base"}
    assert resolution["negative_evidence_admissible"] is False


def test_scip_relationship_packet_explains_missing_provider_observation(
    tmp_path: Path,
) -> None:
    _repository(tmp_path)
    with CodeMap(tmp_path, artifact_db=tmp_path / "artifacts.sqlite3") as cm:
        cm.index.sync()
        packet = cm.structure.locality("code.py::Impl")
    relations = assert_object(packet["native_semantic_relationships"])
    assert (
        assert_object(relations["observation_coverage"])["state"]
        == "no-provider-observation"
    )
    assert relations["provider_capabilities"] == []
    assert relations["relationships"] == []
    assert relations["negative_evidence_admissible"] is False


def test_scip_relationship_publication_rolls_back_atomically(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _repository(tmp_path)
    index = _scip(tmp_path, [{"symbol": _BASE, "isImplementation": True}])
    with CodeMap(tmp_path, artifact_db=tmp_path / "artifacts.sqlite3") as cm:
        cm.index.sync()
        cm.native.import_scip(index)
        before = _relations(cm)
        _scip(tmp_path, [{"symbol": _BASE, "isDefinition": True}])

        def fail_snapshot(*args: object, **kwargs: object) -> None:
            raise RuntimeError("snapshot failure")

        monkeypatch.setattr(cm.native, "_record_evidence_snapshot", fail_snapshot)
        with pytest.raises(RuntimeError, match="snapshot failure"):
            cm.native.import_scip(index)
        assert _relations(cm) == before


def test_scip_relation_claim_delta_requires_same_untruncated_producer(
    tmp_path: Path,
) -> None:
    _repository(tmp_path)
    index = _scip(tmp_path, [{"symbol": _BASE, "isImplementation": True}])
    with CodeMap(tmp_path, artifact_db=tmp_path / "artifacts.sqlite3") as cm:
        cm.index.sync()
        cm.native.import_scip(index)
        before = cm.structure.locality("code.py::Impl")

        (tmp_path / "code.py").write_text(
            "class Base:\n    pass\n\nclass Impl(Base):\n    pass\n\n# revision\n",
            encoding="utf-8",
        )
        cm.index.sync(["code.py"])
        _scip(tmp_path, [{"symbol": _BASE, "isTypeDefinition": True}])
        cm.native.import_scip(index)
        after = cm.structure.locality("code.py::Impl")
        delta = structural_locality_delta(before, after)
        assert delta["native_relationships_comparable"] is True
        assert any(
            isinstance(row, tuple) and row[2] == "type_definition"
            for row in assert_array(delta["native_relationships_added"])
        )
        assert any(
            isinstance(row, tuple) and row[2] == "implementation"
            for row in assert_array(delta["native_relationships_removed"])
        )
        projection = present_repository_evidence(delta, format="structured")
        projected_relations = [
            row
            for group in assert_records(projection["groups"])
            for row in assert_records(group["findings"])
            if row["kind"]
            in {"scip_relationship_claim_added", "scip_relationship_claim_removed"}
        ]
        assert len(projected_relations) == 2
        assert all(row["assertion"] == "observed_change" for row in projected_relations)
        response = presentation_response(
            "evidence_comparison",
            delta,
            format="structured",
            result_mode="structural",
        )
        assert response["result"] == delta
        unprojected_refs = {
            row["source_ref"]
            for row in assert_records(
                assert_object(response["presentation"])["unprojected_sections"]
            )
        }
        assert not unprojected_refs & {
            "/native_relationships_comparable",
            "/native_relationships_incomparability_reasons",
            "/native_relationships_added",
            "/native_relationships_removed",
        }

        incomplete = dict(after)
        incomplete["native_semantic_relationships"] = {
            **assert_object(after["native_semantic_relationships"]),
            "truncated": True,
        }
        # Recompute packet identity: malformed or incomplete endpoint may not
        # gain a qualified semantic absence claim via the delta projection.
        from hashmarks.codemap.structural_locality_model import locality_identity

        incomplete["evidence_identity"] = locality_identity(
            {k: v for k, v in incomplete.items() if k != "evidence_identity"}
        )
        unavailable = structural_locality_delta(before, incomplete)
        assert unavailable["native_relationships_comparable"] is False
        assert unavailable["native_relationships_removed"] == []


def test_scip_relationship_delta_requires_comparable_exact_endpoints(
    tmp_path: Path,
) -> None:
    _repository(tmp_path)
    index = _scip(tmp_path, [{"symbol": _BASE, "isImplementation": True}])
    with CodeMap(tmp_path, artifact_db=tmp_path / "artifacts.sqlite3") as cm:
        cm.index.sync()
        cm.native.import_scip(index)
        before = cm.structure.locality("code.py::Impl")
        after = dict(before)
        after["target"] = "code.py::Base"
        after["repository_identity"] = "sha256:different-repository-observation"
        from hashmarks.codemap.structural_locality_model import locality_identity

        after["evidence_identity"] = locality_identity(
            {key: value for key, value in after.items() if key != "evidence_identity"}
        )
        delta = structural_locality_delta(before, after)
        assert delta["comparable"] is False
        assert delta["native_relationships_comparable"] is False
        assert "structural-endpoints-incomparable" in (
            assert_array(delta["native_relationships_incomparability_reasons"])
        )
        assert delta["native_relationships_added"] == []
        assert delta["native_relationships_removed"] == []
