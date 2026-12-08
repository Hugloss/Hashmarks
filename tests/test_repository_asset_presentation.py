from copy import deepcopy
from pathlib import Path

import pytest
from contract_assertions import assert_array, assert_object, assert_records, assert_text

from hashmarks import CodeMap
from hashmarks.evidence_presentation import present_repository_evidence
from hashmarks.evidence_presentation_conformance import validate_evidence_presentation


@pytest.mark.parametrize("format", ["compact", "text"])
def test_asset_consumers_preserve_source_and_scope_within_display_bounds(
    tmp_path: Path, format: str
) -> None:
    root = tmp_path / "repo"
    root.mkdir()
    (root / "encoding.bin").write_bytes(b"\x00\x01")
    (root / "reader.py").write_text(
        'from pathlib import Path\nRESOURCE = Path(__file__).with_name("encoding.bin")\n'
        "def load(): return RESOURCE.read_bytes()\n" + 'label = "encoding.bin"\n' * 70
    )
    with CodeMap(root, state_dir=tmp_path / "state") as repository:
        repository.index.sync()
        packet = repository.verification.changed_set(["encoding.bin"])
    original = deepcopy(packet)
    asset = assert_object(assert_records(packet["changes"])[0]["asset"])
    scope = assert_object(asset["consumer_scope"])
    consumers = assert_records(asset["consumers"])
    assert scope["truncated"] is True and scope["negative_evidence_admissible"] is False
    assert {row["relation_kind"] for row in consumers} == {
        "literal-reference",
        "python-literal-file-read",
        "python-module-relative-path",
    }

    for source, prefix in ((asset, ""), (packet, "/changes/0/asset")):
        projection = present_repository_evidence(source, format=format)
        assert projection["supported"] is True
        assert projection["source_evidence_identity"] == source["evidence_identity"]
        assert validate_evidence_presentation(source, projection)["valid"] is True
        groups = assert_records(projection["groups"])
        group = next(row for row in groups if row["family"] == "relationship")
        findings = assert_records(group["findings"])
        assert group["count_observed_in_packet"] == len(consumers)
        assert group["omitted_from_presentation"] == len(consumers) - len(findings) > 0
        for index, finding in enumerate(findings):
            assert finding["source_refs"] == [f"{prefix}/consumers/{index}"]
            assert finding["details"] == consumers[index]
            assert (
                assert_object(finding["source_context"])["authority"]
                == asset["authority"]
            )
        by_ref = {
            assert_text(assert_array(entry["source_refs"])[0]): entry["details"]
            for row in groups
            for entry in assert_records(row["findings"])
        }
        assert by_ref[f"{prefix}/consumer_scope"] == scope
        assert by_ref[f"{prefix}/content"] == asset["content"]
        assert by_ref[f"{prefix}/execution_effect"] == "none"
        assert any(
            omitted["source_ref"] == f"{prefix}/supporting_source_members"
            for omitted in assert_records(projection["unprojected_sections"])
        )
        if format == "text":
            assert "python-module-relative-path" in str(projection["text"])
            assert "python-literal-file-read" in str(projection["text"])
    assert packet == original


def test_asset_projection_requires_producer_identity_and_consumer_scope() -> None:
    asset = {"schema": "hashmarks.repository-asset.v1", "consumers": []}
    with pytest.raises(ValueError, match="missing required fields"):
        present_repository_evidence(asset)
