"""Actual SCIP producer output through source changes, storage and formatting."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from pathlib import Path

import pytest
from contract_assertions import (
    assert_object,
    assert_present,
    assert_records,
    assert_text,
)
from native_evidence_support import (
    TASK,
    assert_projection,
    import_native_scip,
    materialize_scip,
)

from hashmarks.codemap import CodeMap
from hashmarks.codemap.semantic_relationship_delta import semantic_relationship_delta


def _claims(packet: Mapping[str, object]) -> list[dict[str, object]]:
    return [
        claim
        for observation in assert_records(packet["observations"])
        for claim in assert_records(observation["claims"])
    ]


def _observe(cm: CodeMap, target: str = "src/engine.ts::Engine") -> dict[str, object]:
    return cm.structure.locality(target, result_mode="relationships")


def test_native_scip_capture_bytes_and_input_revisions_are_revalidated(
    native_scip_corpus: Path,
) -> None:
    from hashmarks.digest import FILE_DOMAIN, hash_bytes

    for capture in sorted(native_scip_corpus.glob("*/*/capture.json")):
        root = capture.parent
        metadata = json.loads(capture.read_text())
        assert (
            metadata["json_sha256"]
            == hashlib.sha256((root / "index.json").read_bytes()).hexdigest()
        )
        assert (
            metadata["binary_sha256"]
            == hashlib.sha256((root / "index.scip").read_bytes()).hexdigest()
        )
        assert metadata["source_revisions"]
        for path, revision in metadata["source_revisions"].items():
            assert (
                hash_bytes((root / path).read_bytes(), domain=FILE_DOMAIN).hash
                == revision
            )


def test_native_typescript_claims_move_remove_and_add_without_inferred_edges(
    tmp_path: Path, native_scip_corpus: Path
) -> None:
    root, state = tmp_path / "repo", tmp_path / "state"
    packets = []
    with CodeMap(root, state_dir=state) as cm:
        for endpoint in ("before", "moved", "after", "before"):
            source = native_scip_corpus / "typescript" / endpoint
            materialize_scip(root, source)
            cm.index.sync()
            import_native_scip(cm, source)
            packets.append(_observe(cm))
    before, moved, removed, added = packets
    assert len(_claims(before)) == 1
    claim = _claims(before)[0]
    assert claim["kind"] == "implementation"
    assert assert_text(
        assert_object(assert_object(claim["source"])["key"])["symbol"]
    ).endswith("Engine#")
    assert assert_text(
        assert_object(assert_object(claim["target"])["key"])["symbol"]
    ).endswith("Contract#")
    movement = semantic_relationship_delta(before, moved)
    assert movement["comparable"] is True
    assert (
        assert_object(assert_records(movement["producer_deltas"])[0]["facts"])["added"]
        == []
    )
    assert (
        assert_object(assert_records(movement["producer_deltas"])[0]["facts"])[
            "removed"
        ]
        == []
    )
    assert assert_records(movement["producer_deltas"])[0]["locators"]
    for old, new, changed in ((moved, removed, "removed"), (removed, added, "added")):
        delta = semantic_relationship_delta(old, new)
        assert delta["comparable"] is True
        assert (
            len(
                assert_records(
                    assert_object(assert_records(delta["producer_deltas"])[0]["facts"])[
                        changed
                    ]
                )
            )
            == 1
        )
        assert_projection(delta, "evidence_comparison", "relationships")
    for packet in packets:
        assert packet["negative_evidence_admissible"] is False
        assert_projection(packet, "structural_locality", "relationships")


def test_native_typescript_method_reference_flag_is_not_a_call_or_inverse(
    tmp_path: Path, native_scip_corpus: Path
) -> None:
    root = tmp_path / "repo"
    source = native_scip_corpus / "typescript" / "before"
    materialize_scip(root, source)
    with CodeMap(root, state_dir=tmp_path / "state") as cm:
        cm.index.sync()
        import_native_scip(cm, source)
        method = _observe(cm, "src/engine.ts::normalize")
        for alias in (" src/engine.ts::normalize", "src/engine.ts::normalize "):
            with pytest.raises(ValueError, match="surrounding whitespace"):
                _observe(cm, alias)
        with pytest.raises(KeyError, match="symbol not found"):
            cm.structure.locality("src/engine.ts::normalize")
    claims = _claims(method)
    assert {claim["kind"] for claim in claims} == {"reference", "implementation"}
    assert len(claims) == 2
    assert all(
        assert_text(
            assert_object(assert_object(claim["source"])["key"])["symbol"]
        ).endswith("Engine#normalize().")
        for claim in claims
    )
    assert all(
        assert_text(
            assert_object(assert_object(claim["target"])["key"])["symbol"]
        ).endswith("Contract#normalize().")
        for claim in claims
    )
    assert_projection(method, "structural_locality", "relationships")


@pytest.mark.parametrize("language", ["python", "typescript"])
def test_native_scip_parameters_do_not_manufacture_definition_ambiguity(
    tmp_path: Path, language: str, native_scip_corpus: Path
) -> None:
    root = tmp_path / "repo"
    source = native_scip_corpus / language / "before"
    materialize_scip(root, source)
    path = "src/engine.py" if language == "python" else "src/engine.ts"
    name = "normalize_widget" if language == "python" else "normalize"
    with CodeMap(root, state_dir=tmp_path / "state") as cm:
        cm.index.sync()
        import_native_scip(cm, source)
        definitions = cm.store.native_definitions_for_path(path, name=name)
        parameters = cm.store.native_definitions_for_path(path, name="value")
    assert len(definitions) == 1
    assert len(parameters) == 1
    assert parameters[0]["symbol"].endswith("(value)")
    assert definitions[0]["symbol"].endswith("().")


def test_native_scip_duplicate_method_names_remain_ambiguous(
    tmp_path: Path, native_scip_corpus: Path
) -> None:
    root = tmp_path / "repo"
    source = native_scip_corpus / "typescript" / "ambiguous"
    materialize_scip(root, source)
    with CodeMap(root, state_dir=tmp_path / "state") as cm:
        cm.index.sync()
        import_native_scip(cm, source)
        with pytest.raises(KeyError, match="ambiguous"):
            _observe(cm, "src/engine.ts::normalize")
        with pytest.raises(KeyError, match="missing"):
            _observe(cm, "src/engine.ts::unobserved")


def test_native_only_relationship_subject_cannot_cross_changed_visibility(
    tmp_path: Path, native_scip_corpus: Path
) -> None:
    root = tmp_path / "repo"
    source = native_scip_corpus / "typescript" / "before"
    materialize_scip(root, source)
    with CodeMap(root, state_dir=tmp_path / "state") as cm:
        cm.index.sync()
        import_native_scip(cm, source)
        assert len(_claims(_observe(cm, "src/engine.ts::normalize"))) == 2
        (root / ".hashmarks-context.toml").write_text(
            '[[rule]]\npattern = "src/engine.ts"\nvisibility = "deny"\n'
        )
        with pytest.raises((KeyError, PermissionError)):
            _observe(cm, "src/engine.ts::normalize")


def test_native_python_empty_claims_become_unavailable_before_reindex_and_reopen(
    tmp_path: Path, native_scip_corpus: Path
) -> None:
    root, state = tmp_path / "repo", tmp_path / "state"
    source = native_scip_corpus / "python" / "before"
    materialize_scip(root, source)
    with CodeMap(root, state_dir=state) as cm:
        cm.index.sync()
        import_native_scip(cm, source)
        previous = cm.tasks.evidence(TASK)
        assert (
            assert_object(previous.get("semantic_relationships"))[
                "observed_relationship_count"
            ]
            == 0
        )
        assert (
            assert_object(previous.get("semantic_relationships"))[
                "negative_evidence_admissible"
            ]
            is False
        )
        source = native_scip_corpus / "python" / "after"
        materialize_scip(root, source)
        delta = cm.changes.task_delta(
            TASK, ["src/engine.py"], previous_evidence=previous
        )
        assert assert_object(delta.get("semantic_relationships"))["after"] is None
        assert (
            assert_object(delta.get("semantic_relationships"))["claim_set_comparison"]
            == "not-performed"
        )
        assert "semantic_relationships" not in cm.tasks.evidence(TASK)
        assert_projection(delta, "post_change")
        import_native_scip(cm, source)
        current = cm.tasks.evidence(TASK)
    with CodeMap(root, state_dir=state) as reopened:
        restored = reopened.tasks.evidence(TASK)
    with CodeMap(root, state_dir=tmp_path / "fresh") as fresh:
        fresh.index.sync()
        import_native_scip(fresh, source)
        rebuilt = fresh.tasks.evidence(TASK)
    for packet in (current, restored, rebuilt):
        assert (
            assert_object(packet.get("semantic_relationships"))[
                "observed_relationship_count"
            ]
            == 0
        )
        assert (
            assert_object(
                assert_object(packet.get("semantic_relationships"))["evidence"]
            )["claims"]
            == []
        )
        assert (
            assert_object(packet.get("semantic_relationships"))[
                "negative_evidence_admissible"
            ]
            is False
        )
        assert assert_present(packet["ownership"]["owner"])["path"] == "src/engine.py"
        assert_projection(packet, "task_evidence")


def test_native_typescript_stale_index_is_not_current_or_replayed_after_deletion(
    tmp_path: Path, native_scip_corpus: Path
) -> None:
    root, state = tmp_path / "repo", tmp_path / "state"
    source = native_scip_corpus / "typescript" / "before"
    materialize_scip(root, source)
    with CodeMap(root, state_dir=state) as cm:
        cm.index.sync()
        import_native_scip(cm, source)
        before = _observe(cm)
        materialize_scip(root, native_scip_corpus / "typescript" / "after")
        cm.index.sync(["src/engine.ts"])
        stale = _observe(cm)
        with pytest.raises(KeyError, match="stale"):
            _observe(cm, "src/engine.ts::normalize")
        assert assert_records(stale["observations"])[0]["freshness"] == "stale"
        comparison = semantic_relationship_delta(before, stale)
        assert comparison["comparable"] is False
        assert (
            assert_object(assert_records(comparison["producer_deltas"])[0]["facts"])[
                "added"
            ]
            == []
        )
        assert (
            assert_object(assert_records(comparison["producer_deltas"])[0]["facts"])[
                "removed"
            ]
            == []
        )
        assert_projection(comparison, "evidence_comparison", "relationships")
        (root / "src" / "engine.ts").unlink()
        cm.index.sync(["src/engine.ts"])
        current = cm.tasks.evidence(
            "Change Engine in src/engine.ts to document its behavior."
        )
        assert "semantic_relationships" not in current
    with CodeMap(root, state_dir=state) as reopened:
        packet = reopened.tasks.evidence(
            "Change Engine in src/engine.ts to document its behavior."
        )
    assert "semantic_relationships" not in packet
