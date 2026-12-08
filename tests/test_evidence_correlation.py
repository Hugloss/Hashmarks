from __future__ import annotations

import json
from collections.abc import Mapping
from typing import TYPE_CHECKING, cast

import pytest
from contract_assertions import assert_array, assert_object, assert_records

from hashmarks import CodeMap
from hashmarks.codemap import (
    evidence_component_fits,
    evidence_request_budget_fits,
    validate_evidence_locator_claim,
)
from hashmarks.codemap.evidence_correlation import CORRELATION_PACKET_MAX_BYTES
from hashmarks.codemap.repository_observation import packet_digest
from hashmarks.codemap.repository_source import RepositorySource

if TYPE_CHECKING:
    from pathlib import Path

    from hashmarks.codemap.repository_evidence_bindings import (
        EvidenceSpan,
        RepositoryBindings,
    )


def _bundle(
    *anchors: Mapping[str, object], completeness: str = "complete"
) -> list[dict[str, object]]:
    return [
        {
            "bundle_id": "observation:1",
            "producer": {"kind": "test-fixture"},
            "completeness": completeness,
            "scope": {"kind": "test-fixture"},
            "truncation": "complete" if completeness == "complete" else "unknown",
            "anchors": list(anchors),
        }
    ]


def _binding(
    packet: dict[str, object],
    anchor: object,
) -> dict[str, object]:
    binding_id = assert_object(anchor)["repository_evidence_binding_id"]
    rows = assert_records(assert_object(packet["repository_evidence"])["bindings"])
    return next(row for row in rows if row["binding_id"] == binding_id)


def _anchors(packet: dict[str, object]) -> dict[str, dict[str, object]]:
    (bundle,) = assert_records(packet["bundles"])
    return {str(a["anchor_id"]): a for a in assert_records(bundle["anchors"])}


def _resign_correlation(codemap: CodeMap, packet: dict[str, object]) -> None:
    packet["correlation_identity"] = "sha256:" + packet_digest(
        "hashmarks.evidence-correlation.v2",
        {
            key: value
            for key, value in packet.items()
            if key not in {"correlation_identity", "delta_from_previous"}
        },
    )


def test_evidence_request_budget_owner_matches_total_limits() -> None:
    small_bundle: dict[str, object] = {
        "bundle_id": "small",
        "producer": {"kind": "test"},
        "provenance": {},
        "scope": {},
        "anchors": [
            {
                "anchor_id": "a",
                "module": "tasks.worker",
                "metadata": {"value": "small"},
            }
        ],
    }
    assert evidence_request_budget_fits([small_bundle])

    metadata_heavy = dict(small_bundle)
    metadata_heavy["anchors"] = [
        {
            "anchor_id": f"a-{index}",
            "module": f"tasks.worker_{index}",
            "metadata": {"value": "x" * 5_000},
        }
        for index in range(60)
    ]
    assert not evidence_request_budget_fits([metadata_heavy])

    request_heavy = assert_object(dict(small_bundle))
    request_heavy["anchors"] = [
        {
            "anchor_id": f"a-{index}",
            "path": "/" + ("p" * 7_000) + f"-{index}.py",
            "line": 1,
            "symbol": "run",
            "metadata": {},
        }
        for index in range(160)
    ]
    assert not evidence_request_budget_fits([request_heavy])


def test_evidence_component_budget_owner_matches_correlation_envelope() -> None:
    assert evidence_component_fits({"value": "small"})
    assert not evidence_component_fits({"value": "x" * 9_000})


def test_evidence_locator_admission_reuses_correlation_claim_contract() -> None:
    validate_evidence_locator_claim(module="tasks.worker")
    validate_evidence_locator_claim(
        path="/app/src/worker.py",
        line=7,
        symbol="<module>",
    )

    with pytest.raises(
        ValueError,
        match="module must be an exact dotted module identity",
    ):
        validate_evidence_locator_claim(module="tasks..worker")
    with pytest.raises(
        ValueError,
        match="module must be an exact dotted module identity",
    ):
        validate_evidence_locator_claim(module="tasks.worker...")

    with pytest.raises(ValueError, match="external path must not contain"):
        validate_evidence_locator_claim(
            path="/app/../src/worker.py",
            line=7,
            symbol="worker",
        )

    with pytest.raises(ValueError, match="module exceeds"):
        validate_evidence_locator_claim(module="m" * 1025)


def test_evidence_correlation_extension_preserves_repository_coverage_owner(
    tmp_path: Path,
) -> None:
    (tmp_path / "owner.py").write_text("VALUE = 1\n", encoding="utf-8")
    binding = [
        {
            "binding_id": "coverage-owner",
            "evidence": [{"path": "owner.py", "start_line": 1, "end_line": 1}],
        }
    ]
    with CodeMap(tmp_path) as codemap:
        codemap.index.sync()
        packet = codemap.bindings.observe(binding, include_relationships=False)
        coverage = codemap.bindings.coverage(
            packet,
            changed_paths=[],
            change_set_complete=True,
        )

    assert coverage["schema"] == "hashmarks.repository-evidence-coverage.v1"
    assert coverage["binding_impacts"] == []


def test_external_runtime_path_maps_to_repository_symbol_without_gaining_authority(
    tmp_path: Path,
) -> None:
    source = tmp_path / "src" / "worker.py"
    source.parent.mkdir()
    source.write_text(
        "def process_output_data(value: int) -> int:\n    return value + 1\n",
        encoding="utf-8",
    )
    with CodeMap(tmp_path) as codemap:
        codemap.index.sync()
        packet = codemap.correlation.observe(
            _bundle(
                {
                    "anchor_id": "frame:0",
                    "path": "/app/src/worker.py",
                    "line": 2,
                    "symbol": "process_output_data",
                    "metadata": {"handling_ident": "opaque-123"},
                }
            ),
            path_mappings=[{"external_prefix": "/app", "repository_prefix": ""}],
        )

    anchor = assert_object(
        assert_array(assert_object(assert_array(packet["bundles"])[0])["anchors"])[0]
    )
    assert packet["schema"] == "hashmarks.evidence-correlation.v2"
    assert packet["authority"] == "repository-intelligence-only"
    assert packet["interpretation_authority"] == "consumer-owned"
    assert packet["causation"] == "not-inferred"
    assert packet["storage"] == "request-scoped-not-persisted"
    assert assert_object(anchor["resolution"])["state"] == "resolved-unique"
    assert assert_object(anchor["resolution"])["repository_path"] == "src/worker.py"
    assert (
        assert_object(assert_object(anchor["resolution"])["symbol"])["qualname"]
        == "process_output_data"
    )
    assert assert_object(anchor["source_equivalence"])["state"] == "unknown"


def test_opaque_commit_like_metadata_never_proves_repository_source_identity(
    tmp_path: Path,
) -> None:
    (tmp_path / "owner.py").write_text("VALUE = 1\n", encoding="utf-8")
    with CodeMap(tmp_path) as codemap:
        codemap.index.sync()
        packet = codemap.correlation.observe(
            _bundle(
                {
                    "anchor_id": "runtime",
                    "path": "owner.py",
                    "line": 1,
                    "metadata": {
                        "commit": "3916110",
                        "revision": "pretend-sha",
                    },
                }
            )
        )

    anchor = assert_object(
        assert_array(assert_object(assert_array(packet["bundles"])[0])["anchors"])[0]
    )
    assert (
        assert_object(assert_object(anchor["claims"])["metadata"])["commit"]
        == "3916110"
    )
    assert anchor["source_equivalence"] == {
        "state": "unknown",
        "basis": [],
    }


def test_qualified_member_revision_proves_or_rejects_source_equivalence(
    tmp_path: Path,
) -> None:
    (tmp_path / "owner.py").write_text("VALUE = 1\n", encoding="utf-8")
    base = _bundle({"anchor_id": "member", "path": "owner.py"})
    with CodeMap(tmp_path) as codemap:
        codemap.index.sync()
        observed = codemap.correlation.observe(base, include_relationships=False)
        observed_anchor = assert_array(
            assert_object(assert_array(observed["bundles"])[0])["anchors"]
        )[0]
        revision = assert_object(
            assert_array(_binding(observed, observed_anchor)["evidence"])[0]
        )["member_revision"]
        proven = codemap.correlation.observe(
            _bundle(
                {
                    "anchor_id": "member",
                    "path": "owner.py",
                    "member_revision": revision,
                }
            ),
            include_relationships=False,
        )
        mismatch = codemap.correlation.observe(
            _bundle(
                {
                    "anchor_id": "member",
                    "path": "owner.py",
                    "member_revision": "0" * 64,
                }
            ),
            include_relationships=False,
        )

    assert (
        assert_object(
            assert_object(
                assert_array(
                    assert_object(assert_array(proven["bundles"])[0])["anchors"]
                )[0]
            )["source_equivalence"]
        )["state"]
        == "proven"
    )
    assert (
        assert_object(
            assert_object(
                assert_array(
                    assert_object(assert_array(mismatch["bundles"])[0])["anchors"]
                )[0]
            )["source_equivalence"]
        )["state"]
        == "mismatch"
    )


def test_symbol_only_evidence_preserves_repository_ambiguity(
    tmp_path: Path,
) -> None:
    (tmp_path / "left.py").write_text(
        "def duplicate():\n    return 1\n", encoding="utf-8"
    )
    (tmp_path / "right.py").write_text(
        "def duplicate():\n    return 2\n", encoding="utf-8"
    )
    with CodeMap(tmp_path) as codemap:
        codemap.index.sync()
        packet = codemap.correlation.observe(
            _bundle({"anchor_id": "symbol", "symbol": "duplicate"}),
            include_relationships=False,
        )

    resolution = assert_object(
        assert_object(
            assert_array(assert_object(assert_array(packet["bundles"])[0])["anchors"])[
                0
            ]
        )["resolution"]
    )
    assert resolution["state"] == "resolved-ambiguous"
    assert [
        assert_object(row)["path"] for row in assert_array(resolution["candidates"])
    ] == [
        "left.py",
        "right.py",
    ]


@pytest.mark.parametrize(
    ("claims", "state", "candidates"),
    [
        (
            {"path": "widget.py", "symbol": "Worker.run"},
            "resolved-ambiguous",
            ["Worker.run", "Worker.run@L4"],
        ),
        (
            {"module": "widget", "symbol": "Worker.run", "line": 5},
            "resolved-unique",
            ["Worker.run@L4"],
        ),
        (
            {"path": "widget.py", "symbol": "run"},
            "resolved-ambiguous",
            ["Worker.run", "Worker.run@L4"],
        ),
        ({"symbol": "widget.py::Worker.run"}, "resolved-unique", ["Worker.run"]),
        (
            {"symbol": "widget.py::Worker.run@L4", "line": 5},
            "resolved-unique",
            ["Worker.run@L4"],
        ),
        (
            {"symbol": "widget.py::Worker.run@L4", "path": "/capture/widget.py"},
            "resolved-unique",
            ["Worker.run@L4"],
        ),
        (
            {"symbol": "widget.py::Worker.run@L4", "line": 3},
            "claim-conflict",
            ["Worker.run@L4"],
        ),
        (
            {"symbol": "widget.py::Worker.run@L4", "path": "other.py"},
            "claim-conflict",
            [],
        ),
        (
            {"symbol": "widget.py::Worker.run@L4", "module": "other"},
            "claim-conflict",
            [],
        ),
        ({"symbol": "widget.py::run"}, "unresolved", []),
        ({"symbol": "hidden.py::Worker.run"}, "unresolved", []),
    ],
)
def test_python_correlation_distinguishes_lexical_names_and_exact_occurrences(
    tmp_path: Path, claims: dict[str, object], state: str, candidates: list[str]
) -> None:
    source = (
        "class Worker:\n    def run(self):\n        return 1\n"
        "    def run(self, value):\n        return value\n"
    )
    for path in ("widget.py", "other.py", "hidden.py"):
        (tmp_path / path).write_text(source, encoding="utf-8")
    (tmp_path / ".hashmarks-context.toml").write_text(
        '[[rule]]\npattern="hidden.py"\nindex=false\nvisibility="deny"\n',
        encoding="utf-8",
    )
    request = _bundle({"anchor_id": "frame", **claims})
    mappings = [{"external_prefix": "/capture", "repository_prefix": ""}]
    with CodeMap(tmp_path) as codemap:
        codemap.index.sync()
        packet = codemap.correlation.observe(
            request, path_mappings=mappings, include_relationships=False
        )
        replay = codemap.correlation.observe(
            request,
            path_mappings=mappings,
            include_relationships=False,
            previous_correlation=packet,
        )
    (bundle,) = assert_records(packet["bundles"])
    (anchor,) = assert_records(bundle["anchors"])
    assert anchor["claims"] == {**claims, "metadata": {}}
    resolution = assert_object(anchor["resolution"])
    assert resolution["state"] == state
    assert [
        row["qualname"] for row in assert_records(resolution["candidates"])
    ] == candidates
    if state == "resolved-unique":
        assert resolution["repository_path"] == "widget.py"
        assert assert_object(resolution["symbol"])["qualname"] == candidates[0]
    assert replay["correlation_identity"] == packet["correlation_identity"]


def test_scoped_symbol_correlation_refreshes_declarations_after_an_edit(
    tmp_path: Path,
) -> None:
    path = tmp_path / "widget.py"
    original = "class Worker:\n    def run(self): return 1\n"
    path.write_text(original, encoding="utf-8")
    request = _bundle(
        {"anchor_id": "frame", "path": "widget.py", "symbol": "Worker.run"}
    )
    with CodeMap(tmp_path) as codemap:
        codemap.index.sync()
        before = codemap.correlation.observe(request, include_relationships=False)
        path.write_text(original + "    def run(self): return 2\n", encoding="utf-8")
        after = codemap.correlation.observe(
            request, include_relationships=False, previous_correlation=before
        )
    (bundle,) = assert_records(after["bundles"])
    (anchor,) = assert_records(bundle["anchors"])
    resolution = assert_object(anchor["resolution"])
    assert resolution["state"] == "resolved-ambiguous"
    assert [row["qualname"] for row in assert_records(resolution["candidates"])] == [
        "Worker.run",
        "Worker.run@L3",
    ]


@pytest.mark.parametrize(
    "line", [1.9, float("inf"), float("-inf"), float("nan"), 2**64]
)
def test_invalid_line_cannot_become_a_different_location(line: float | int) -> None:
    with pytest.raises(ValueError, match="line"):
        validate_evidence_locator_claim(path="widget.py", line=line)


def test_exact_symbol_keeps_leading_space_in_member_name(tmp_path: Path) -> None:
    (tmp_path / " widget.py").write_text("def run(): return 1\n")
    (tmp_path / "widget.py").write_text("def run(): return 2\n")
    query = " widget.py::run"
    with CodeMap(tmp_path) as native:
        native.index.sync()
        request = _bundle({"anchor_id": "frame", "symbol": query, "line": "1"})
        first = native.correlation.observe(request, include_relationships=False)
        replay = native.correlation.observe(
            request, include_relationships=False, previous_correlation=first
        )
        source = native.source.read(query)
    anchor = _anchors(replay)["frame"]
    assert anchor["claims"] == {"symbol": query, "line": 1, "metadata": {}}
    assert (
        assert_object(anchor["resolution"])["repository_path"]
        == source["path"]
        == " widget.py"
    )


def test_line_correspondence_requires_a_present_physical_line(tmp_path: Path) -> None:
    (tmp_path / "widget.py").write_text("def run(): return 1\n\n# last line\n")
    request = _bundle(
        {"anchor_id": "blank", "path": "widget.py", "line": 2.0},
        {"anchor_id": "comment", "path": "widget.py", "line": 3},
        {"anchor_id": "past", "module": "widget", "line": 4},
    )
    with CodeMap(tmp_path) as native:
        native.index.sync()
        packet = native.correlation.observe(request, include_relationships=False)
        replay = native.correlation.observe(
            request, include_relationships=False, previous_correlation=packet
        )
        anchors = _anchors(replay)
        for key in ("blank", "comment"):
            assert (
                assert_object(anchors[key]["resolution"])["state"] == "resolved-unique"
            )
        resolution = assert_object(anchors["past"]["resolution"])
        assert resolution["state"] == "claim-conflict"
        assert resolution["reason"] == "declared-span-outside-member"
        # A re-signed previous projection cannot restore the invalid positive.
        original = assert_object(_anchors(packet)["past"]["resolution"])
        original.update(
            state="resolved-unique", reason="path-line-no-containing-symbol"
        )
        _resign_correlation(native, packet)
        with pytest.raises(ValueError, match="line resolution contradicts"):
            native.correlation.observe(request, previous_correlation=packet)


@pytest.mark.parametrize(
    "claim",
    [
        {"path": "widget.py", "line": 1},
        {"module": "widget", "line": 1},
        {"symbol": "left"},
    ],
)
def test_retained_correlation_reconciles_its_indexed_contributor(
    tmp_path: Path, claim: dict[str, object]
) -> None:
    path = tmp_path / "widget.py"
    path.write_text("def left(): return 1\n")
    with CodeMap(tmp_path) as native:
        native.index.sync()
        old, _ = native.source.member("widget.py")
        request = _bundle(
            {"anchor_id": "frame", "member_revision": old["member_revision"], **claim}
        )
        before = native.correlation.observe(request, include_relationships=False)
        path.write_text("def different(): return 2\n")
        after = native.correlation.observe(
            request, include_relationships=False, previous_correlation=before
        )
        native.index.sync()
        control = native.correlation.observe(request, include_relationships=False)
    anchor = _anchors(after)["frame"]
    assert anchor["resolution"] == _anchors(control)["frame"]["resolution"]
    if "line" in claim:
        assert (
            assert_object(assert_object(anchor["resolution"])["symbol"])["name"]
            == "different"
        )
        assert assert_object(anchor["source_equivalence"])["state"] == "mismatch"
    else:
        assert assert_object(anchor["resolution"])["state"] == "unresolved"
        assert assert_object(anchor["source_equivalence"])["state"] == "unknown"


def test_member_only_correlation_preserves_an_enclosing_read_generation(
    tmp_path: Path,
) -> None:
    path = tmp_path / "widget.py"
    path.write_text("def left(): return 1\n")
    with CodeMap(tmp_path) as native:
        native.index.sync()
        member, _ = native.source.member("widget.py")
        request = _bundle(
            {
                "anchor_id": "frame",
                "path": "widget.py",
                "member_revision": member["member_revision"],
            }
        )
        path.write_text("def different(): return 2\n")
        with native.reads.session():
            stale = native.correlation.observe(request, include_relationships=False)
        anchor = _anchors(stale)["frame"]
        (row,) = assert_records(_binding(stale, anchor)["evidence"])
        assert row["member_state"] == "unknown"
        assert row["reason"] == "member-revision-mismatch"
        assert anchor["source_equivalence"] == {"state": "unknown", "basis": []}
        native.index.sync(["widget.py"])
        fresh = native.correlation.observe(
            request, include_relationships=False, previous_correlation=stale
        )
    assert (
        assert_object(_anchors(fresh)["frame"]["source_equivalence"])["state"]
        == "mismatch"
    )


def test_unqualified_binding_digest_cannot_prove_or_disprove_equivalence(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    path = tmp_path / "widget.py"
    path.write_text("def run(): return 1\n")
    with CodeMap(tmp_path) as native:
        native.index.sync()
        member, _ = native.source.member("widget.py")
        observe_span = native.bindings._observe_span

        def change_before_binding(
            owner: RepositoryBindings, span: EvidenceSpan
        ) -> dict[str, object]:
            path.write_text("def changed(): return 2\n")
            return observe_span(span)

        monkeypatch.setattr(
            type(native.bindings), "_observe_span", change_before_binding
        )
        packet = native.correlation.observe(
            _bundle(
                *(
                    {
                        "anchor_id": key,
                        "path": "widget.py",
                        "line": 1,
                        "member_revision": digest,
                    }
                    for key, digest in [
                        ("matching", member["member_revision"]),
                        ("other", "0" * 64),
                    ]
                )
            ),
            include_relationships=False,
        )
        for anchor in _anchors(packet).values():
            (row,) = assert_records(_binding(packet, anchor)["evidence"])
            assert (row["member_state"], row["reason"]) == (
                "unknown",
                "member-revision-mismatch",
            )
            assert row["member_revision"] == member["member_revision"]
            assert anchor["source_equivalence"] == {"state": "unknown", "basis": []}
            assert assert_object(anchor["resolution"])["state"] == "unresolved"
        # Recomputed packet identity does not qualify the retained index digest.
        _anchors(packet)["matching"]["source_equivalence"] = {
            "state": "proven",
            "basis": [{"kind": "member-revision", "matched": True}],
        }
        _resign_correlation(native, packet)
        with pytest.raises(ValueError, match="source equivalence mismatch"):
            native.correlation.observe([], previous_correlation=packet)


def test_conflicting_symbol_and_line_stays_a_claim_conflict(
    tmp_path: Path,
) -> None:
    (tmp_path / "owner.py").write_text(
        "def first():\n    return 1\n\ndef second():\n    return 2\n",
        encoding="utf-8",
    )
    with CodeMap(tmp_path) as codemap:
        codemap.index.sync()
        packet = codemap.correlation.observe(
            _bundle(
                {
                    "anchor_id": "conflict",
                    "path": "owner.py",
                    "line": 2,
                    "symbol": "second",
                }
            ),
            include_relationships=False,
        )

    resolution = assert_object(
        assert_object(
            assert_array(assert_object(assert_array(packet["bundles"])[0])["anchors"])[
                0
            ]
        )["resolution"]
    )
    assert resolution["state"] == "claim-conflict"
    assert resolution["reason"] == "symbol-does-not-contain-claimed-line"


def test_missing_repository_member_does_not_become_resolved_by_mapping(
    tmp_path: Path,
) -> None:
    with CodeMap(tmp_path) as codemap:
        codemap.index.sync()
        packet = codemap.correlation.observe(
            _bundle(
                {
                    "anchor_id": "missing",
                    "path": "/app/src/missing.py",
                    "line": 8,
                }
            ),
            path_mappings=[{"external_prefix": "/app", "repository_prefix": ""}],
            include_relationships=False,
        )

    anchor = assert_object(
        assert_array(assert_object(assert_array(packet["bundles"])[0])["anchors"])[0]
    )
    assert assert_object(anchor["resolution"])["state"] == "unresolved"
    assert assert_object(anchor["resolution"])["repository_path"] == "src/missing.py"
    assert (
        assert_object(assert_array(_binding(packet, anchor)["evidence"])[0])["state"]
        == "known-absent"
    )


@pytest.mark.parametrize(
    "locator",
    [
        {"path": "worker.py", "symbol": "build"},
        {"module": "worker", "symbol": "build"},
        {"symbol": "worker.py::build"},
    ],
)
def test_missing_python_symbol_requires_qualified_member_syntax(
    tmp_path: Path, locator: dict[str, str]
) -> None:
    path = tmp_path / "worker.py"
    path.write_text("def build(): return 1\n\ndef damaged(:\n", encoding="utf-8")
    request = _bundle({"anchor_id": "frame", "line": 1, **locator})
    with CodeMap(tmp_path) as codemap:
        codemap.index.sync()
        broken = codemap.correlation.observe(request, include_relationships=False)
        anchor = _anchors(broken)["frame"]
        resolution = assert_object(anchor["resolution"])
        assert resolution["state"] == "unresolved"
        assert resolution["reason"] == "symbol-coverage-unavailable"
        assert resolution["candidate_completeness"] == "unknown"
        assert resolution["repository_path"] == "worker.py"
        (row,) = assert_records(_binding(broken, anchor)["evidence"])
        assert row["locator_state"] == "known-present"

        path.write_text("def build(): return 1\n", encoding="utf-8")
        restored = codemap.correlation.observe(
            request, include_relationships=False, previous_correlation=broken
        )
        resolved = assert_object(_anchors(restored)["frame"]["resolution"])
        assert resolved["state"] == "resolved-unique"
        assert assert_object(resolved["symbol"])["qualname"] == "build"

        path.write_text("def other(): return 1\n", encoding="utf-8")
        missing = codemap.correlation.observe(request, include_relationships=False)
        absent = assert_object(_anchors(missing)["frame"]["resolution"])
        assert absent["state"] == (
            "unresolved"
            if locator["symbol"] == "worker.py::build"
            else "claim-conflict"
        )
        assert absent["reason"] == "symbol-not-found-at-resolved-path"
        assert absent["candidate_completeness"] == "complete"


def test_bundle_reordering_does_not_change_correlation_identity(
    tmp_path: Path,
) -> None:
    (tmp_path / "a.py").write_text("A = 1\n", encoding="utf-8")
    (tmp_path / "b.py").write_text("B = 1\n", encoding="utf-8")
    left = [
        {
            "bundle_id": "b",
            "producer": {},
            "completeness": "complete",
            "scope": {"kind": "test-fixture"},
            "truncation": "complete",
            "anchors": [{"anchor_id": "b:0", "path": "b.py"}],
        },
        {
            "bundle_id": "a",
            "producer": {},
            "completeness": "complete",
            "scope": {"kind": "test-fixture"},
            "truncation": "complete",
            "anchors": [{"anchor_id": "a:0", "path": "a.py"}],
        },
    ]
    with CodeMap(tmp_path) as codemap:
        codemap.index.sync()
        first = codemap.correlation.observe(left, include_relationships=False)
        second = codemap.correlation.observe(
            list(reversed(left)), include_relationships=False
        )

    assert first == second
    assert [
        assert_object(row)["bundle_id"] for row in assert_array(first["bundles"])
    ] == ["a", "b"]


def test_anchor_reordering_within_bundle_does_not_change_correlation_identity(
    tmp_path: Path,
) -> None:
    (tmp_path / "a.py").write_text("A = 1\n", encoding="utf-8")
    (tmp_path / "b.py").write_text("B = 1\n", encoding="utf-8")
    anchors = [
        {"anchor_id": "b:0", "path": "b.py", "metadata": {"ordinal": 2}},
        {"anchor_id": "a:0", "path": "a.py", "metadata": {"ordinal": 1}},
    ]
    with CodeMap(tmp_path) as codemap:
        codemap.index.sync()
        first = codemap.correlation.observe(
            _bundle(*anchors), include_relationships=False
        )
        second = codemap.correlation.observe(
            _bundle(*reversed(anchors)), include_relationships=False
        )

    assert first == second
    assert first["correlation_identity"] == second["correlation_identity"]
    assert [
        assert_object(anchor)["anchor_id"]
        for anchor in assert_array(
            assert_object(assert_array(first["bundles"])[0])["anchors"]
        )
    ] == [
        "a:0",
        "b:0",
    ]
    assert assert_object(
        assert_object(
            assert_array(assert_object(assert_array(first["bundles"])[0])["anchors"])[0]
        )["claims"]
    )["metadata"] == {"ordinal": 1}


@pytest.mark.parametrize("query", ["duplicate", "Worker.duplicate"])
def test_symbol_candidate_bound_preserves_ambiguity(
    tmp_path: Path,
    query: str,
) -> None:
    source = tmp_path / "many.py"
    definitions = (
        "\n\n".join(
            f"class C{index}:\n    def duplicate(self):\n        return {index}"
            for index in range(40)
        )
        if query == "duplicate"
        else "class Worker:\n"
        + "\n".join(f"    def duplicate(self): return {index}" for index in range(40))
    )
    source.write_text(definitions + "\n", encoding="utf-8")
    with CodeMap(tmp_path) as codemap:
        codemap.index.sync()
        packet = codemap.correlation.observe(
            _bundle(
                {
                    "anchor_id": "dense",
                    "path": "many.py",
                    "symbol": query,
                }
            ),
            include_relationships=False,
        )

    resolution = assert_object(
        assert_object(
            assert_array(assert_object(assert_array(packet["bundles"])[0])["anchors"])[
                0
            ]
        )["resolution"]
    )
    assert resolution["state"] == "resolved-ambiguous"
    assert resolution["reason"] == "symbol-match-bound-exhausted"
    assert resolution["candidate_completeness"] == "bounded"
    assert len(assert_array(resolution["candidates"])) == 32


def test_absolute_external_path_requires_explicit_mapping(
    tmp_path: Path,
) -> None:
    (tmp_path / "owner.py").write_text("VALUE = 1\n", encoding="utf-8")
    with CodeMap(tmp_path) as codemap:
        codemap.index.sync()
        packet = codemap.correlation.observe(
            _bundle(
                {
                    "anchor_id": "unmapped",
                    "path": "/runtime/owner.py",
                    "line": 1,
                }
            ),
            include_relationships=False,
        )

    anchor = assert_object(
        assert_array(assert_object(assert_array(packet["bundles"])[0])["anchors"])[0]
    )
    assert assert_object(anchor["resolution"])["state"] == "unresolved"
    assert (
        assert_object(anchor["resolution"])["reason"]
        == "external-path-mapping-required"
    )
    assert _binding(packet, anchor)["evidence"] == []


def test_external_paths_and_mapping_prefixes_fail_closed_on_escape(
    tmp_path: Path,
) -> None:
    (tmp_path / "owner.py").write_text("VALUE = 1\n", encoding="utf-8")
    with CodeMap(tmp_path) as codemap:
        codemap.index.sync()
        with pytest.raises(ValueError, match="must not contain '..'"):
            codemap.correlation.observe(
                _bundle(
                    {
                        "anchor_id": "escape",
                        "path": "/app/../secret.py",
                    }
                ),
                path_mappings=[
                    {
                        "external_prefix": "/app",
                        "repository_prefix": "",
                    }
                ],
            )
        with pytest.raises(ValueError, match="must not contain '..'"):
            codemap.correlation.observe(
                _bundle(
                    {
                        "anchor_id": "safe",
                        "path": "/app/owner.py",
                    }
                ),
                path_mappings=[
                    {
                        "external_prefix": "/app",
                        "repository_prefix": "../outside",
                    }
                ],
            )


def test_bundle_completeness_is_preserved_not_inferred(
    tmp_path: Path,
) -> None:
    (tmp_path / "owner.py").write_text("VALUE = 1\n", encoding="utf-8")
    with CodeMap(tmp_path) as codemap:
        codemap.index.sync()
        packet = codemap.correlation.observe(
            _bundle(
                {"anchor_id": "partial", "path": "owner.py"},
                completeness="incomplete",
            ),
            include_relationships=False,
        )

    assert (
        assert_object(assert_array(packet["bundles"])[0])["completeness"]
        == "incomplete"
    )
    assert packet["completeness"] == {
        "state": "incomplete",
        "scope": "caller-declared-external-observations",
        "authority": "caller-claimed",
        "negative_evidence": "not-admissible",
    }


def test_complete_external_bundle_requires_explicit_non_truncation(
    tmp_path: Path,
) -> None:
    (tmp_path / "owner.py").write_text("VALUE = 1\n", encoding="utf-8")
    bundle = _bundle({"anchor_id": "owner", "path": "owner.py"})[0]
    bundle.pop("truncation")
    with CodeMap(tmp_path) as codemap:
        codemap.index.sync()
        with pytest.raises(
            ValueError,
            match="completeness=complete requires truncation=complete",
        ):
            codemap.correlation.observe([bundle], include_relationships=False)


def test_truncated_external_bundle_cannot_authorize_negative_evidence(
    tmp_path: Path,
) -> None:
    (tmp_path / "owner.py").write_text("VALUE = 1\n", encoding="utf-8")
    bundle = _bundle(
        {"anchor_id": "owner", "path": "owner.py"},
        completeness="incomplete",
    )[0]
    bundle["scope"] = {"stream": "masked-runtime", "window": "bounded-sample"}
    bundle["truncation"] = "truncated"
    with CodeMap(tmp_path) as codemap:
        codemap.index.sync()
        packet = codemap.correlation.observe([bundle], include_relationships=False)

    assert assert_object(assert_array(packet["bundles"])[0])["scope"] == bundle["scope"]
    assert (
        assert_object(assert_array(packet["bundles"])[0])["truncation"] == "truncated"
    )
    assert (
        assert_object(assert_array(packet["bundles"])[0])["producer_authority"]
        == "caller-claimed"
    )
    assert packet["completeness"] == {
        "state": "incomplete",
        "scope": "caller-declared-external-observations",
        "authority": "caller-claimed",
        "negative_evidence": "not-admissible",
    }


def test_complete_scoped_external_bundle_marks_negative_evidence_scope_only(
    tmp_path: Path,
) -> None:
    (tmp_path / "owner.py").write_text("VALUE = 1\n", encoding="utf-8")
    bundle = _bundle({"anchor_id": "owner", "path": "owner.py"})[0]
    bundle["scope"] = {
        "stream": "masked-runtime",
        "window": "2026-09-21T08:00:00Z/2026-09-21T09:00:00Z",
    }
    with CodeMap(tmp_path) as codemap:
        codemap.index.sync()
        packet = codemap.correlation.observe([bundle], include_relationships=False)

    assert packet["completeness"] == {
        "state": "complete",
        "scope": "caller-declared-external-observations",
        "authority": "caller-claimed",
        "negative_evidence": "admissible-within-declared-scopes",
    }
    assert assert_object(assert_array(packet["bundles"])[0])["scope"] == bundle["scope"]


def test_scope_and_truncation_change_definition_identity(
    tmp_path: Path,
) -> None:
    (tmp_path / "owner.py").write_text("VALUE = 1\n", encoding="utf-8")
    first_bundle = _bundle(
        {"anchor_id": "owner", "path": "owner.py"},
        completeness="incomplete",
    )[0]
    first_bundle["scope"] = {"window": "first"}
    first_bundle["truncation"] = "truncated"
    second_bundle = json.loads(json.dumps(first_bundle))
    second_bundle["scope"] = {"window": "second"}
    with CodeMap(tmp_path) as codemap:
        codemap.index.sync()
        first = codemap.correlation.observe([first_bundle], include_relationships=False)
        second = codemap.correlation.observe(
            [second_bundle], include_relationships=False
        )
        delta = codemap.correlation.delta(first, second)

    assert (
        first["evidence_definition_identity"] != second["evidence_definition_identity"]
    )
    assert assert_object(delta["definition"])["state"] == "changed"


def test_bundle_scope_is_bounded_and_json_compatible(tmp_path: Path) -> None:
    with CodeMap(tmp_path) as codemap:
        codemap.index.sync()
        bundle = _bundle(
            {"anchor_id": "missing", "path": "missing.py"},
            completeness="incomplete",
        )[0]
        bundle["scope"] = {"bad": object()}
        with pytest.raises(
            ValueError,
            match="evidence correlation request must contain JSON-compatible values",
        ):
            codemap.correlation.observe([bundle], include_relationships=False)

        bundle["scope"] = {"value": "x" * 9000}
        with pytest.raises(ValueError, match="bundle scope exceeds 8192 encoded bytes"):
            codemap.correlation.observe([bundle], include_relationships=False)


def test_uv_lock_upgrade_delta_reuses_repository_binding_authority(
    tmp_path: Path,
) -> None:
    lock = tmp_path / "uv.lock"
    lock.write_text(
        'version = 1\npackage = "cryptography==46.0.4"\n',
        encoding="utf-8",
    )
    evidence = _bundle(
        {
            "anchor_id": "dependency-lock",
            "path": "uv.lock",
            "metadata": {
                "producer": "uv-tree",
                "package": "cryptography",
                "reported_version": "46.0.4",
            },
        }
    )
    with CodeMap(tmp_path) as codemap:
        codemap.index.sync()
        before = codemap.correlation.observe(evidence, include_relationships=False)
        lock.write_text(
            'version = 1\npackage = "cryptography==47.0.0"\n',
            encoding="utf-8",
        )
        codemap.index.sync(["uv.lock"])
        after = codemap.correlation.observe(
            evidence,
            include_relationships=False,
            previous_correlation=before,
        )

    delta = assert_object(after["delta_from_previous"])
    assert delta["schema"] == "hashmarks.evidence-correlation-delta.v2"
    assert assert_object(delta["definition"])["state"] == "preserved"
    changed = assert_object(
        assert_array(
            assert_object(
                assert_object(delta["repository_evidence_delta"])["bindings"]
            )["changed"]
        )[0]
    )
    assert assert_object(changed["direct_evidence"])["state"] == "changed"
    assert (
        assert_object(
            assert_array(assert_object(changed["direct_evidence"])["changes"])[0]
        )["scope"]
        == "member"
    )
    assert delta["causation"] == "not-inferred"
    assert delta["interpretation_authority"] == "consumer-owned"


def test_previous_correlation_rejects_tampered_top_level_packet(
    tmp_path: Path,
) -> None:
    (tmp_path / "owner.py").write_text("VALUE = 1\n", encoding="utf-8")
    with CodeMap(tmp_path) as codemap:
        codemap.index.sync()
        before = codemap.correlation.observe(
            _bundle({"anchor_id": "owner", "path": "owner.py"}),
            include_relationships=False,
        )
        tampered = dict(before)
        tampered["causation"] = "producer-claimed"
        with pytest.raises(
            ValueError,
            match="correlation_identity does not match packet content",
        ):
            codemap.correlation.observe(
                _bundle({"anchor_id": "owner", "path": "owner.py"}),
                include_relationships=False,
                previous_correlation=tampered,
            )


def test_previous_correlation_rejects_tampered_nested_repository_evidence(
    tmp_path: Path,
) -> None:
    (tmp_path / "owner.py").write_text("VALUE = 1\n", encoding="utf-8")
    with CodeMap(tmp_path) as codemap:
        codemap.index.sync()
        before = codemap.correlation.observe(
            _bundle({"anchor_id": "owner", "path": "owner.py"}),
            include_relationships=False,
        )
        tampered = json.loads(json.dumps(before))
        bindings = tampered["repository_evidence"]["bindings"]
        bindings[0]["evidence"][0]["state"] = "known-absent"
        with pytest.raises(
            ValueError,
            match="bindings identity mismatch",
        ):
            codemap.correlation.observe(
                _bundle({"anchor_id": "owner", "path": "owner.py"}),
                include_relationships=False,
                previous_correlation=tampered,
            )


def test_previous_correlation_rejects_missing_or_malformed_identity(
    tmp_path: Path,
) -> None:
    (tmp_path / "owner.py").write_text("VALUE = 1\n", encoding="utf-8")
    with CodeMap(tmp_path) as codemap:
        codemap.index.sync()
        before = codemap.correlation.observe(
            _bundle({"anchor_id": "owner", "path": "owner.py"}),
            include_relationships=False,
        )
        missing = dict(before)
        missing.pop("correlation_identity")
        with pytest.raises(ValueError, match="correlation_identity must use sha256"):
            codemap.correlation.delta(missing, before)

        malformed = dict(before)
        malformed["correlation_identity"] = "opaque"
        with pytest.raises(ValueError, match="correlation_identity must use sha256"):
            codemap.correlation.delta(before, malformed)


def test_duplicate_bundle_ids_fail_closed_before_correlation(
    tmp_path: Path,
) -> None:
    (tmp_path / "owner.py").write_text("VALUE = 1\n", encoding="utf-8")
    bundle = {
        "bundle_id": "duplicate",
        "producer": {"kind": "test-fixture"},
        "completeness": "complete",
        "scope": {"kind": "test-fixture"},
        "truncation": "complete",
        "anchors": [{"anchor_id": "owner", "path": "owner.py"}],
    }
    with CodeMap(tmp_path) as codemap:
        codemap.index.sync()
        with pytest.raises(ValueError, match="duplicate bundle_id: duplicate"):
            codemap.correlation.observe(
                [bundle, dict(bundle)],
                include_relationships=False,
            )


def test_duplicate_anchor_ids_fail_closed_within_bundle(
    tmp_path: Path,
) -> None:
    (tmp_path / "owner.py").write_text("VALUE = 1\n", encoding="utf-8")
    with CodeMap(tmp_path) as codemap:
        codemap.index.sync()
        with pytest.raises(
            ValueError,
            match="duplicate anchor_id in bundle observation:1: owner",
        ):
            codemap.correlation.observe(
                _bundle(
                    {"anchor_id": "owner", "path": "owner.py"},
                    {"anchor_id": "owner", "path": "owner.py"},
                ),
                include_relationships=False,
            )


def test_previous_correlation_rejects_tampered_authority_definition_and_bounds(
    tmp_path: Path,
) -> None:
    (tmp_path / "owner.py").write_text("VALUE = 1\n", encoding="utf-8")
    with CodeMap(tmp_path) as codemap:
        codemap.index.sync()
        before = codemap.correlation.observe(
            _bundle({"anchor_id": "owner", "path": "owner.py"}),
            include_relationships=False,
        )
        mutations = [
            ("authority", "consumer-owned"),
            ("evidence_definition_identity", "sha256:" + "0" * 64),
            (
                "bounds",
                {"request_max_bytes": 1, "packet_max_bytes": 1, "max_anchors": 1},
            ),
            (
                "path_mappings",
                [{"external_prefix": "/app", "repository_prefix": "src"}],
            ),
        ]
        for field, value in mutations:
            tampered = json.loads(json.dumps(before))
            tampered[field] = value
            with pytest.raises(
                ValueError,
                match="correlation_identity does not match packet content",
            ):
                codemap.correlation.delta(tampered, before)


def test_correlation_replay_reproves_definition_even_after_outer_resign(
    tmp_path: Path,
) -> None:
    (tmp_path / "owner.py").write_text("VALUE = 1\n", encoding="utf-8")
    with CodeMap(tmp_path) as codemap:
        codemap.index.sync()
        before = codemap.correlation.observe(
            _bundle({"anchor_id": "owner", "path": "owner.py"}),
            include_relationships=False,
        )
        changed = _bundle({"anchor_id": "owner", "path": "owner.py"})
        changed[0]["provenance"] = {"producer_revision": "different"}
        after = codemap.correlation.observe(changed, include_relationships=False)
        assert codemap.correlation.delta(before, after)["comparability"] == (
            "not-comparable"
        )

        forged = json.loads(json.dumps(after))
        forged["evidence_definition_identity"] = before["evidence_definition_identity"]
        _resign_correlation(codemap, forged)
        with pytest.raises(ValueError, match="evidence_definition_identity mismatch"):
            codemap.correlation.delta(before, forged)


def test_correlation_replay_reproves_packet_local_projections(
    tmp_path: Path,
) -> None:
    (tmp_path / "owner.py").write_text("VALUE = 1\n", encoding="utf-8")
    with CodeMap(tmp_path) as codemap:
        codemap.index.sync()
        observed = codemap.correlation.observe(
            _bundle({"anchor_id": "owner", "path": "owner.py"}),
            include_relationships=False,
        )
        revision = assert_object(
            assert_array(
                _binding(
                    observed,
                    assert_array(
                        assert_object(assert_array(observed["bundles"])[0])["anchors"]
                    )[0],
                )["evidence"]
            )[0]
        )["member_revision"]
        packet = codemap.correlation.observe(
            _bundle(
                {"anchor_id": "owner", "path": "owner.py", "member_revision": revision}
            ),
            include_relationships=False,
        )
        for field, value, message in (
            (
                "source_equivalence",
                {"state": "mismatch", "basis": []},
                "source equivalence",
            ),
            ("repository_evidence", {"binding_id": "forged"}, "anchor evidence"),
        ):
            forged = json.loads(json.dumps(packet))
            forged["bundles"][0]["anchors"][0][field] = value
            _resign_correlation(codemap, forged)
            with pytest.raises(ValueError, match=message):
                codemap.correlation.delta(forged, packet)

        forged = json.loads(json.dumps(packet))
        forged["completeness"]["state"] = "unknown"
        _resign_correlation(codemap, forged)
        with pytest.raises(ValueError, match="completeness mismatch"):
            codemap.correlation.delta(forged, packet)

        forged = json.loads(json.dumps(packet))
        forged["authority"] = "consumer-owned"
        _resign_correlation(codemap, forged)
        with pytest.raises(ValueError, match="authority or bounds mismatch"):
            codemap.correlation.delta(forged, packet)


def test_empty_correlation_retains_definition_options_and_rejects_v1(
    tmp_path: Path,
) -> None:
    with CodeMap(tmp_path) as codemap:
        codemap.index.sync()
        before = codemap.correlation.observe([], include_relationships=False)
        after = codemap.correlation.observe(
            [], include_relationships=True, relationship_limit_per_path=7
        )
        assert before["definition_options"] == {
            "include_relationships": False,
            "relationship_limit_per_path": None,
        }
        assert after["definition_options"] == {
            "include_relationships": True,
            "relationship_limit_per_path": 7,
        }
        assert codemap.correlation.delta(before, after)["comparability"] == (
            "not-comparable"
        )

        forged = json.loads(json.dumps(after))
        forged["definition_options"] = before["definition_options"]
        _resign_correlation(codemap, forged)
        with pytest.raises(ValueError, match="evidence_definition_identity mismatch"):
            codemap.correlation.delta(forged, after)

        legacy = json.loads(json.dumps(before))
        legacy["schema"] = "hashmarks.evidence-correlation.v1"
        with pytest.raises(
            ValueError, match="must be a hashmarks.evidence-correlation.v2"
        ):
            codemap.correlation.delta(legacy, before)


def test_correlation_requires_exact_relationship_option_types(tmp_path: Path) -> None:
    with CodeMap(tmp_path) as codemap:
        codemap.index.sync()
        with pytest.raises(ValueError, match="include_relationships must be a boolean"):
            codemap.correlation.observe([], include_relationships=cast("bool", 1))
        with pytest.raises(ValueError, match="relationship_limit_per_path must be"):
            codemap.correlation.observe(
                [], relationship_limit_per_path=cast("int", True)
            )


def test_correlation_replay_rejects_swapped_anchor_bindings_and_correspondence(
    tmp_path: Path,
) -> None:
    (tmp_path / "a.py").write_text("A = 1\n", encoding="utf-8")
    (tmp_path / "b.py").write_text("B = 1\n", encoding="utf-8")
    with CodeMap(tmp_path) as codemap:
        codemap.index.sync()
        packet = codemap.correlation.observe(
            _bundle(
                {"anchor_id": "a", "path": "a.py"},
                {"anchor_id": "b", "path": "b.py"},
            ),
            include_relationships=False,
        )
        forged = json.loads(json.dumps(packet))
        anchors = forged["bundles"][0]["anchors"]
        for field in ("repository_evidence_binding_id", "repository_evidence"):
            anchors[0][field], anchors[1][field] = anchors[1][field], anchors[0][field]
        _resign_correlation(codemap, forged)
        with pytest.raises(ValueError, match="anchor binding references mismatch"):
            codemap.correlation.delta(forged, packet)

        second = _bundle({"anchor_id": "second", "path": "a.py"})[0]
        second["bundle_id"] = "observation:2"
        corresponded = codemap.correlation.observe(
            [_bundle({"anchor_id": "first", "path": "a.py"})[0], second],
            include_relationships=False,
        )
        assert corresponded["correspondence"]
        forged = json.loads(json.dumps(corresponded))
        forged["correspondence"] = []
        _resign_correlation(codemap, forged)
        with pytest.raises(ValueError, match="correspondence mismatch"):
            codemap.correlation.delta(forged, corresponded)


def test_correlation_request_reuses_binding_total_bound(
    tmp_path: Path,
) -> None:
    (tmp_path / "owner.py").write_text("VALUE = 1\n", encoding="utf-8")
    anchors = [{"anchor_id": f"a:{index}", "path": "owner.py"} for index in range(257)]
    bundles = [
        {
            "bundle_id": "too-many",
            "producer": {},
            "completeness": "complete",
            "scope": {"kind": "test-fixture"},
            "truncation": "complete",
            "anchors": anchors[:256],
        },
        {
            "bundle_id": "one-more",
            "producer": {},
            "completeness": "complete",
            "scope": {"kind": "test-fixture"},
            "truncation": "complete",
            "anchors": anchors[256:],
        },
    ]
    with CodeMap(tmp_path) as codemap:
        codemap.index.sync()
        with pytest.raises(ValueError, match="256 total anchors"):
            codemap.correlation.observe(bundles, include_relationships=False)


def test_module_lookup_bound_cannot_authorize_absence_after_filtering(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    raw_paths = [f"stale-{index}.py" for index in range(21)] + ["current.py"]

    with CodeMap(tmp_path) as codemap:
        codemap.index.sync()

        def visible_module_paths(module: str, *, limit: int) -> list[str]:
            assert module == "pkg.target"
            assert limit == 21
            return raw_paths[:limit]

        def member_observation(
            _self: RepositorySource, path: str
        ) -> tuple[dict[str, object], dict[str, object]]:
            if path == "current.py":
                return {"state": "known-present"}, {}
            return {"state": "unknown", "reason": "stale-test-candidate"}, {}

        monkeypatch.setattr(codemap.store, "visible_module_paths", visible_module_paths)
        monkeypatch.setattr(
            type(codemap.source),
            "member",
            member_observation,
        )

        resolution = codemap.correlation._resolve_module_only("pkg.target")
        projected = codemap.correlation._resolution_packet(resolution)

    assert resolution.state == "unresolved"
    assert resolution.reason == "module-match-bound-exhausted"
    assert resolution.repository_path is None
    assert projected["candidate_completeness"] == "bounded"


def test_module_lookup_bound_cannot_authorize_uniqueness_after_filtering(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    raw_paths = ["current-a.py", *[f"stale-{index}.py" for index in range(20)]]
    raw_paths.append("current-b.py")

    with CodeMap(tmp_path) as codemap:
        codemap.index.sync()

        def visible_module_paths(module: str, *, limit: int) -> list[str]:
            assert module == "pkg.target"
            assert limit == 21
            return raw_paths[:limit]

        def member_observation(
            _self: RepositorySource, path: str
        ) -> tuple[dict[str, object], dict[str, object]]:
            if path.startswith("current-"):
                return {"state": "known-present"}, {}
            return {"state": "unknown", "reason": "stale-test-candidate"}, {}

        monkeypatch.setattr(codemap.store, "visible_module_paths", visible_module_paths)
        monkeypatch.setattr(
            type(codemap.source),
            "member",
            member_observation,
        )

        resolution = codemap.correlation._resolve_module_only("pkg.target")
        projected = codemap.correlation._resolution_packet(resolution)

    assert resolution.state == "resolved-ambiguous"
    assert resolution.reason == "module-match-bound-exhausted"
    assert resolution.repository_path is None
    assert resolution.module_candidates == ("current-a.py",)
    assert projected["candidate_completeness"] == "bounded"


def test_exhausted_module_lookup_can_still_authorize_absence(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    raw_paths = [f"stale-{index}.py" for index in range(5)]

    with CodeMap(tmp_path) as codemap:
        codemap.index.sync()

        def visible_module_paths(module: str, *, limit: int) -> list[str]:
            assert module == "pkg.target"
            assert limit == 21
            return raw_paths[:limit]

        def member_observation(
            _self: RepositorySource, path: str
        ) -> tuple[dict[str, object], dict[str, object]]:
            assert path in raw_paths
            return {"state": "unknown", "reason": "stale-test-candidate"}, {}

        monkeypatch.setattr(codemap.store, "visible_module_paths", visible_module_paths)
        monkeypatch.setattr(
            type(codemap.source),
            "member",
            member_observation,
        )

        resolution = codemap.correlation._resolve_module_only("pkg.target")
        projected = codemap.correlation._resolution_packet(resolution)

    assert resolution.state == "unresolved"
    assert resolution.reason == "module-not-found"
    assert projected["candidate_completeness"] == "complete"


def test_exact_module_locator_reuses_repository_module_identity(
    tmp_path: Path,
) -> None:
    (tmp_path / "src" / "utils").mkdir(parents=True)
    (tmp_path / "src" / "utils" / "kafka.py").write_text(
        "def publish():\n    return None\n",
        encoding="utf-8",
    )
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname="example"\nversion="0.0.0"\n\n'
        '[tool.setuptools.package-dir]\n""="src"\n',
        encoding="utf-8",
    )
    with CodeMap(tmp_path) as codemap:
        codemap.index.sync()
        packet = codemap.correlation.observe(
            _bundle(
                {"anchor_id": "owned", "module": "utils.kafka"},
                {"anchor_id": "external", "module": "httpx"},
            ),
            include_relationships=False,
        )

    anchors = {
        assert_object(anchor)["anchor_id"]: anchor
        for anchor in assert_array(
            assert_object(assert_array(packet["bundles"])[0])["anchors"]
        )
    }
    owned = assert_object(anchors["owned"])
    external = assert_object(anchors["external"])
    assert assert_object(owned["resolution"])["state"] == "resolved-unique"
    assert assert_object(owned["resolution"])["repository_path"] == "src/utils/kafka.py"
    assert assert_object(owned["resolution"])["reason"] == "module-only"
    assert assert_object(external["resolution"])["state"] == "unresolved"
    assert assert_object(external["resolution"])["reason"] == "module-not-found"


def test_module_claim_conflicting_with_exact_path_stays_conflict(
    tmp_path: Path,
) -> None:
    (tmp_path / "src" / "utils").mkdir(parents=True)
    source = tmp_path / "src" / "utils" / "kafka.py"
    source.write_text("VALUE = 1\n", encoding="utf-8")
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname="example"\nversion="0.0.0"\n\n'
        '[tool.setuptools.package-dir]\n""="src"\n',
        encoding="utf-8",
    )
    with CodeMap(tmp_path) as codemap:
        codemap.index.sync()
        packet = codemap.correlation.observe(
            _bundle(
                {
                    "anchor_id": "conflict",
                    "path": "src/utils/kafka.py",
                    "module": "api.kafka_consumer",
                }
            ),
            include_relationships=False,
        )

    resolution = assert_object(
        assert_object(
            assert_array(assert_object(assert_array(packet["bundles"])[0])["anchors"])[
                0
            ]
        )["resolution"]
    )
    assert resolution["state"] == "claim-conflict"
    assert resolution["reason"] == "module-does-not-match-resolved-path"


def test_repeated_observations_share_one_repository_binding(
    tmp_path: Path,
) -> None:
    source = tmp_path / "worker.py"
    source.write_text(
        "def process_output_data(value: int) -> int:\n    return value + 1\n",
        encoding="utf-8",
    )
    anchors = [
        {
            "anchor_id": f"frame:{index}",
            "path": "worker.py",
            "line": 2,
            "symbol": "process_output_data",
            "metadata": {"event": index},
        }
        for index in range(256)
    ]
    with CodeMap(tmp_path) as codemap:
        codemap.index.sync()
        with codemap.reads.session(diagnostics=True):
            packet = codemap.correlation.observe(
                _bundle(*anchors),
                include_relationships=True,
            )
        diagnostics = assert_object(codemap.reads.diagnostics())

    emitted = assert_array(assert_object(assert_array(packet["bundles"])[0])["anchors"])
    assert (
        len(assert_array(assert_object(packet["repository_evidence"])["bindings"])) == 1
    )
    assert (
        len({assert_object(row)["repository_evidence_binding_id"] for row in emitted})
        == 1
    )
    assert all(
        set(assert_object(assert_object(row)["repository_evidence"]))
        == {
            "binding_id",
            "binding_definition_identity",
            "binding_observation_identity",
        }
        for row in emitted
    )
    encoded = json.dumps(packet, separators=(",", ":")).encode("utf-8")
    assert len(encoded) <= CORRELATION_PACKET_MAX_BYTES
    assert (
        assert_object(diagnostics["store_reads"])["store_symbol_candidates_at_path"]
        == 1
    )


def test_core_packet_budget_fails_closed_for_dense_relationship_evidence(
    tmp_path: Path,
) -> None:
    anchors: list[dict[str, object]] = []
    for file_index in range(40):
        path = tmp_path / f"dense{file_index}.py"
        body = ["def target():\n"]
        body.extend(f"    f{i}()\n" for i in range(120))
        body.append("\n")
        for i in range(120):
            body.extend(
                (
                    f"def f{i}():\n",
                    f"    return {i}\n",
                    "\n",
                )
            )
        path.write_text("".join(body), encoding="utf-8")
        anchors.append(
            {
                "anchor_id": f"dense:{file_index}",
                "path": path.name,
                "line": 2,
                "symbol": "target",
            }
        )

    with CodeMap(tmp_path) as codemap:
        codemap.index.sync()
        with pytest.raises(
            ValueError,
            match="packet exceeds 1048576 encoded bytes",
        ):
            codemap.correlation.observe(
                _bundle(*anchors),
                include_relationships=True,
                relationship_limit_per_path=100,
            )


def test_external_temporal_provenance_is_preserved_but_not_repository_freshness(
    tmp_path: Path,
) -> None:
    (tmp_path / "owner.py").write_text("VALUE = 1\n", encoding="utf-8")
    bundle = _bundle({"anchor_id": "owner", "path": "owner.py"})[0]
    bundle["provenance"] = {
        "event_time": "2026-09-21T08:00:00Z",
        "observed_time": "2026-09-21T08:00:02Z",
        "collected_time": "2026-09-21T08:01:00Z",
        "source": {"service": "worker", "placement": "pod-a"},
    }
    with CodeMap(tmp_path) as codemap:
        codemap.index.sync()
        packet = codemap.correlation.observe([bundle], include_relationships=False)

    emitted = assert_object(assert_array(packet["bundles"])[0])
    assert emitted["provenance"] == bundle["provenance"]
    assert emitted["provenance_authority"] == "caller-claimed"
    assert emitted["repository_freshness_authority"] == "independent"


def test_temporal_provenance_changes_definition_not_repository_delta(
    tmp_path: Path,
) -> None:
    (tmp_path / "owner.py").write_text("VALUE = 1\n", encoding="utf-8")
    first_bundle = _bundle({"anchor_id": "owner", "path": "owner.py"})[0]
    first_bundle["provenance"] = {"observed_time": "2026-09-21T08:00:00Z"}
    second_bundle = json.loads(json.dumps(first_bundle))
    second_bundle["provenance"] = {"observed_time": "2026-09-21T09:00:00Z"}
    with CodeMap(tmp_path) as codemap:
        codemap.index.sync()
        first = codemap.correlation.observe([first_bundle], include_relationships=False)
        second = codemap.correlation.observe(
            [second_bundle], include_relationships=False
        )
        delta = codemap.correlation.delta(first, second)

    assert delta["comparability"] == "not-comparable"
    assert assert_object(delta["definition"])["state"] == "changed"
    assert delta["repository_evidence_delta"] is None


def test_same_definition_keeps_correlation_delta_comparable(tmp_path: Path) -> None:
    path = tmp_path / "owner.py"
    path.write_text("VALUE = 1\n", encoding="utf-8")
    bundle = _bundle({"anchor_id": "owner", "path": "owner.py"})
    with CodeMap(tmp_path) as codemap:
        codemap.index.sync()
        before = codemap.correlation.observe(bundle, include_relationships=False)
        path.write_text("VALUE = 2\n", encoding="utf-8")
        codemap.index.sync(["owner.py"])
        after = codemap.correlation.observe(bundle, include_relationships=False)
        delta = codemap.correlation.delta(before, after)

    assert delta["comparability"] == "comparable"
    assert assert_object(delta["definition"])["state"] == "preserved"
    assert delta["repository_evidence_delta"] is not None


def test_bundle_provenance_is_bounded_and_json_compatible(tmp_path: Path) -> None:
    with CodeMap(tmp_path) as codemap:
        codemap.index.sync()
        bundle = _bundle(
            {"anchor_id": "missing", "path": "missing.py"},
            completeness="incomplete",
        )[0]
        bundle["provenance"] = {"bad": object()}
        with pytest.raises(
            ValueError,
            match="evidence correlation request must contain JSON-compatible values",
        ):
            codemap.correlation.observe([bundle], include_relationships=False)

        bundle["provenance"] = {"value": "x" * 9000}
        with pytest.raises(
            ValueError,
            match="bundle provenance exceeds 8192 encoded bytes",
        ):
            codemap.correlation.observe([bundle], include_relationships=False)


@pytest.mark.parametrize(
    ("external_path", "external_prefix"),
    [
        ("/app/src/owner.py", "/app/src"),
        ("C:\\workspace\\src\\owner.py", "C:\\workspace\\src"),
        ("C:/workspace/src/owner.py", "C:/workspace/src"),
        ("/mnt/c/workspace/src/owner.py", "/mnt/c/workspace/src"),
    ],
)
def test_path_mapping_portability_preserves_repository_identity(
    tmp_path: Path,
    external_path: str,
    external_prefix: str,
) -> None:
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "owner.py").write_text("VALUE = 1\n", encoding="utf-8")
    with CodeMap(tmp_path) as codemap:
        codemap.index.sync()
        packet = codemap.correlation.observe(
            _bundle({"anchor_id": "portable", "path": external_path}),
            path_mappings=[
                {"external_prefix": external_prefix, "repository_prefix": "src"}
            ],
            include_relationships=False,
        )

    resolution = assert_object(
        assert_object(
            assert_array(assert_object(assert_array(packet["bundles"])[0])["anchors"])[
                0
            ]
        )["resolution"]
    )
    assert resolution["state"] == "resolved-unique"
    assert resolution["repository_path"] == "src/owner.py"
    assert resolution["path_origin"] == "explicit-path-mapping"


def test_longest_path_mapping_prefix_wins_deterministically(tmp_path: Path) -> None:
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "owner.py").write_text("VALUE = 1\n", encoding="utf-8")
    mappings = [
        {"external_prefix": "/app", "repository_prefix": ""},
        {"external_prefix": "/app/pkg", "repository_prefix": "src"},
    ]
    with CodeMap(tmp_path) as codemap:
        codemap.index.sync()
        packet = codemap.correlation.observe(
            _bundle({"anchor_id": "owner", "path": "/app/pkg/owner.py"}),
            path_mappings=list(reversed(mappings)),
            include_relationships=False,
        )

    resolution = assert_object(
        assert_object(
            assert_array(assert_object(assert_array(packet["bundles"])[0])["anchors"])[
                0
            ]
        )["resolution"]
    )
    assert resolution["repository_path"] == "src/owner.py"


def test_source_equivalence_requires_independent_repository_identity(
    tmp_path: Path,
) -> None:
    source = tmp_path / "owner.py"
    source.write_text("VALUE = 1\n", encoding="utf-8")
    with CodeMap(tmp_path) as codemap:
        codemap.index.sync()
        observed, _raw = codemap.source.member("owner.py")
        revision = observed["member_revision"]
        proven = codemap.correlation.observe(
            _bundle(
                {
                    "anchor_id": "proven",
                    "path": "owner.py",
                    "member_revision": revision,
                    "metadata": {
                        "commit": "opaque-producer-label",
                        "image": "sha256:not-repository-identity",
                    },
                }
            ),
            include_relationships=False,
        )
        mismatch = codemap.correlation.observe(
            _bundle(
                {
                    "anchor_id": "mismatch",
                    "path": "owner.py",
                    "member_revision": "0" * 64,
                }
            ),
            include_relationships=False,
        )
        unknown = codemap.correlation.observe(
            _bundle(
                {
                    "anchor_id": "unknown",
                    "path": "owner.py",
                    "metadata": {"commit": revision, "version": "1.2.3"},
                }
            ),
            include_relationships=False,
        )

    assert (
        assert_object(
            assert_object(
                assert_array(
                    assert_object(assert_array(proven["bundles"])[0])["anchors"]
                )[0]
            )["source_equivalence"]
        )["state"]
        == "proven"
    )
    assert (
        assert_object(
            assert_object(
                assert_array(
                    assert_object(assert_array(mismatch["bundles"])[0])["anchors"]
                )[0]
            )["source_equivalence"]
        )["state"]
        == "mismatch"
    )
    assert assert_object(
        assert_array(assert_object(assert_array(unknown["bundles"])[0])["anchors"])[0]
    )["source_equivalence"] == {
        "state": "unknown",
        "basis": [],
    }


def test_member_revision_and_span_identity_disagreement_is_mismatch(
    tmp_path: Path,
) -> None:
    source = tmp_path / "owner.py"
    source.write_text("VALUE = 1\n", encoding="utf-8")
    with CodeMap(tmp_path) as codemap:
        codemap.index.sync()
        baseline = codemap.correlation.observe(
            _bundle({"anchor_id": "baseline", "path": "owner.py", "line": 1}),
            include_relationships=False,
        )
        anchor = assert_object(
            assert_array(
                assert_object(assert_array(baseline["bundles"])[0])["anchors"]
            )[0]
        )
        binding_id = anchor["repository_evidence_binding_id"]
        binding = assert_object(
            next(
                row
                for row in assert_array(
                    assert_object(baseline["repository_evidence"])["bindings"]
                )
                if assert_object(row)["binding_id"] == binding_id
            )
        )
        evidence = assert_object(assert_array(binding["evidence"])[0])
        packet = codemap.correlation.observe(
            _bundle(
                {
                    "anchor_id": "conflict",
                    "path": "owner.py",
                    "line": 1,
                    "member_revision": evidence["member_revision"],
                    "span_identity": "sha256:" + "0" * 64,
                }
            ),
            include_relationships=False,
        )

    equivalence = assert_object(
        assert_object(
            assert_array(assert_object(assert_array(packet["bundles"])[0])["anchors"])[
                0
            ]
        )["source_equivalence"]
    )
    assert equivalence["state"] == "mismatch"
    assert {
        assert_object(row)["kind"] for row in assert_array(equivalence["basis"])
    } == {
        "member-revision",
        "span-identity",
    }


def test_source_equivalence_requires_every_supplied_identity_to_be_checked(
    tmp_path: Path,
) -> None:
    (tmp_path / "owner.py").write_text("VALUE = 1\n", encoding="utf-8")
    with CodeMap(tmp_path) as codemap:
        codemap.index.sync()
        member, _raw = codemap.source.member("owner.py")
        revision = member["member_revision"]
        observed_span = codemap.correlation.observe(
            _bundle({"anchor_id": "line", "path": "owner.py", "line": 1}),
            include_relationships=False,
        )
        span_anchor = assert_array(
            assert_object(assert_array(observed_span["bundles"])[0])["anchors"]
        )[0]
        span_identity = assert_object(
            assert_array(_binding(observed_span, span_anchor)["evidence"])[0]
        )["span_identity"]
        claims = (
            {
                "anchor_id": "partial",
                "path": "owner.py",
                "member_revision": revision,
                "span_identity": "sha256:" + "0" * 64,
            },
            {
                "anchor_id": "mismatch",
                "path": "owner.py",
                "member_revision": "0" * 64,
                "span_identity": "sha256:" + "0" * 64,
            },
            {
                "anchor_id": "unchecked",
                "path": "owner.py",
                "span_identity": "sha256:" + "0" * 64,
            },
            {
                "anchor_id": "full",
                "path": "owner.py",
                "line": 1,
                "member_revision": revision,
                "span_identity": span_identity,
            },
        )
        packet = codemap.correlation.observe(
            _bundle(*claims), include_relationships=False
        )

    equivalences = {
        assert_object(row)["anchor_id"]: assert_object(row)["source_equivalence"]
        for row in assert_array(
            assert_object(assert_array(packet["bundles"])[0])["anchors"]
        )
    }
    assert equivalences["partial"] == {
        "state": "unknown",
        "basis": [{"kind": "member-revision", "matched": True}],
    }
    assert equivalences["mismatch"] == {
        "state": "mismatch",
        "basis": [{"kind": "member-revision", "matched": False}],
    }
    assert equivalences["unchecked"] == {"state": "unknown", "basis": []}
    assert equivalences["full"] == {
        "state": "proven",
        "basis": [
            {"kind": "member-revision", "matched": True},
            {"kind": "span-identity", "matched": True},
        ],
    }


@pytest.mark.parametrize(
    ("producer_kind", "metadata"),
    [
        ("pytest", {"test": "tests/test_owner.py::test_owner", "outcome": "failed"}),
        ("ruff", {"code": "F821", "message": "undefined name"}),
        ("type-checker", {"diagnostic": "incompatible-return-value"}),
        ("compiler", {"diagnostic": "syntax-error"}),
        ("coverage", {"covered": False, "line": 1}),
        ("sbom-scanner", {"component": "example", "finding": "observed"}),
        ("splunk-style", {"logger": "worker", "event_id": "opaque"}),
        ("loki-style", {"stream": "worker", "event_id": "opaque"}),
        ("cloudwatch-style", {"log_group": "worker", "event_id": "opaque"}),
        ("sentry-style", {"event_id": "opaque", "issue": "caller-claimed"}),
        ("otel-style", {"trace_id": "opaque", "span_id": "opaque"}),
    ],
)
def test_producer_neutral_evidence_uses_same_repository_correlation_owner(
    tmp_path: Path,
    producer_kind: str,
    metadata: dict[str, object],
) -> None:
    (tmp_path / "owner.py").write_text("VALUE = 1\n", encoding="utf-8")
    bundle = _bundle(
        {
            "anchor_id": producer_kind,
            "path": "owner.py",
            "line": 1,
            "metadata": metadata,
        }
    )[0]
    bundle["producer"] = {"kind": producer_kind}
    with CodeMap(tmp_path) as codemap:
        codemap.index.sync()
        packet = codemap.correlation.observe([bundle], include_relationships=False)

    emitted = assert_object(assert_array(packet["bundles"])[0])
    anchor = assert_object(assert_array(emitted["anchors"])[0])
    assert emitted["producer"] == {"kind": producer_kind}
    assert emitted["producer_authority"] == "caller-claimed"
    assert assert_object(anchor["resolution"])["state"] == "resolved-unique"
    assert assert_object(anchor["resolution"])["repository_path"] == "owner.py"
    assert packet["causation"] == "not-inferred"
    assert packet["interpretation_authority"] == "consumer-owned"


def test_evidence_payload_is_not_operational_telemetry(tmp_path: Path) -> None:
    (tmp_path / "owner.py").write_text("VALUE = 1\n", encoding="utf-8")
    secret_marker = "evidence-payload-must-not-be-telemetry"
    with CodeMap(tmp_path) as codemap:
        codemap.index.sync()
        packet = codemap.correlation.observe(
            _bundle(
                {
                    "anchor_id": "otel",
                    "path": "owner.py",
                    "metadata": {"message": secret_marker},
                }
            ),
            include_relationships=False,
        )

    assert (
        assert_object(
            assert_object(
                assert_object(
                    assert_array(
                        assert_object(assert_array(packet["bundles"])[0])["anchors"]
                    )[0]
                )["claims"]
            )["metadata"]
        )["message"]
        == secret_marker
    )
    assert packet["storage"] == "request-scoped-not-persisted"
    assert packet["execution_effect"] == "none"


def test_cross_bundle_correspondence_reports_same_target_without_incident_or_cause(
    tmp_path: Path,
) -> None:
    (tmp_path / "owner.py").write_text(
        "def target():\n    return 1\n",
        encoding="utf-8",
    )
    bundles = []
    for bundle_id, producer in (("tests", "pytest"), ("logs", "otel-style")):
        bundle = _bundle(
            {
                "anchor_id": f"{bundle_id}:target",
                "path": "owner.py",
                "line": 1,
                "symbol": "target",
                "metadata": {"producer_event": bundle_id},
            }
        )[0]
        bundle["bundle_id"] = bundle_id
        bundle["producer"] = {"kind": producer}
        bundles.append(bundle)

    with CodeMap(tmp_path) as codemap:
        codemap.index.sync()
        packet = codemap.correlation.observe(bundles, include_relationships=False)

    assert packet["correspondence"] == [
        {
            "state": "same-repository-target",
            "scope": "symbol",
            "repository_path": "owner.py",
            "symbol": "target",
            "start_line": 1,
            "end_line": 2,
            "observations": [
                {"bundle_id": "logs", "anchor_id": "logs:target"},
                {"bundle_id": "tests", "anchor_id": "tests:target"},
            ],
            "causation": "not-inferred",
            "incident_identity": "not-inferred",
        }
    ]


def test_cross_bundle_correspondence_excludes_ambiguous_and_unresolved(
    tmp_path: Path,
) -> None:
    (tmp_path / "one.py").write_text(
        "def duplicate():\n    return 1\n", encoding="utf-8"
    )
    (tmp_path / "two.py").write_text(
        "def duplicate():\n    return 2\n", encoding="utf-8"
    )
    first = _bundle({"anchor_id": "ambiguous", "symbol": "duplicate"})[0]
    first["bundle_id"] = "first"
    second = _bundle({"anchor_id": "missing", "path": "missing.py"})[0]
    second["bundle_id"] = "second"
    with CodeMap(tmp_path) as codemap:
        codemap.index.sync()
        packet = codemap.correlation.observe(
            [first, second], include_relationships=False
        )

    assert packet["correspondence"] == []


@pytest.mark.parametrize("anchor_count", [1, 10, 100, 256])
def test_final_correlation_scale_matrix_is_bounded_and_deterministic(
    tmp_path: Path,
    anchor_count: int,
) -> None:
    (tmp_path / "owner.py").write_text("VALUE = 1\n", encoding="utf-8")
    anchors = [
        {
            "anchor_id": f"anchor:{index:03d}",
            "path": "owner.py",
            "line": 1,
            "metadata": {"index": index, "text": "x" * 32},
        }
        for index in range(anchor_count)
    ]
    bundles = _bundle(*anchors)
    with CodeMap(tmp_path) as codemap:
        codemap.index.sync()
        first = codemap.correlation.observe(bundles, include_relationships=False)
        replay = codemap.correlation.observe(
            list(reversed(bundles)),
            include_relationships=False,
        )

    assert (
        len(assert_array(assert_object(assert_array(first["bundles"])[0])["anchors"]))
        == anchor_count
    )
    assert (
        len(assert_array(assert_object(first["repository_evidence"])["bindings"])) == 1
    )
    assert first["correlation_identity"] == replay["correlation_identity"]
    assert len(json.dumps(first, separators=(",", ":")).encode("utf-8")) <= 1_048_576


def test_cross_bundle_correspondence_is_identity_bound_and_tamper_detected(
    tmp_path: Path,
) -> None:
    (tmp_path / "owner.py").write_text("VALUE = 1\n", encoding="utf-8")
    bundles = []
    for bundle_id in ("a", "b"):
        bundle = _bundle({"anchor_id": bundle_id, "path": "owner.py"})[0]
        bundle["bundle_id"] = bundle_id
        bundles.append(bundle)
    with CodeMap(tmp_path) as codemap:
        codemap.index.sync()
        packet = codemap.correlation.observe(bundles, include_relationships=False)
        tampered = json.loads(json.dumps(packet))
        tampered["correspondence"][0]["causation"] = "same-cause"
        with pytest.raises(
            ValueError,
            match="correlation_identity does not match packet content",
        ):
            codemap.correlation.delta(packet, tampered)


def test_external_evidence_correlation_cannot_create_edit_ownership(
    tmp_path: Path,
) -> None:
    (tmp_path / "owner.py").write_text(
        "def publish_result(value):\n    return value\n", encoding="utf-8"
    )
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests/test_owner.py").write_text(
        "from owner import publish_result\n"
        "def test_publish(): assert publish_result('x') == 'x'\n",
        encoding="utf-8",
    )
    task = "Fix publish_result behavior"
    with CodeMap(tmp_path) as codemap:
        codemap.index.sync()
        before = codemap.tasks.action_map(task)
        correlated = codemap.correlation.observe(
            _bundle(
                {
                    "anchor_id": "runtime-frame",
                    "path": "owner.py",
                    "symbol": "publish_result",
                    "metadata": {"runtime": "observed"},
                }
            ),
            include_relationships=False,
        )
        after = codemap.tasks.action_map(task)

    assert correlated["authority"] == "repository-intelligence-only"
    assert correlated["interpretation_authority"] == "consumer-owned"
    assert before["ownership_authority"] == after["ownership_authority"]


def test_external_evidence_conflict_is_retained_without_mutating_owner(
    tmp_path: Path,
) -> None:
    (tmp_path / "owner.py").write_text(
        "def first():\n    return 1\n\ndef second():\n    return 2\n",
        encoding="utf-8",
    )
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests/test_owner.py").write_text(
        "from owner import first\ndef test_first(): assert first() == 1\n",
        encoding="utf-8",
    )
    with CodeMap(tmp_path) as codemap:
        codemap.index.sync()
        before = codemap.tasks.action_map("Fix first")
        correlated = codemap.correlation.observe(
            _bundle(
                {
                    "anchor_id": "conflict",
                    "path": "owner.py",
                    "line": 1,
                    "symbol": "second",
                }
            ),
            include_relationships=False,
        )
        after = codemap.tasks.action_map("Fix first")

    anchor = assert_object(
        assert_array(assert_object(assert_array(correlated["bundles"])[0])["anchors"])[
            0
        ]
    )
    assert assert_object(anchor["resolution"])["state"] == "claim-conflict"
    assert before["ownership_authority"] == after["ownership_authority"]


def test_correlation_delta_rejects_foreign_repository_packet(tmp_path: Path) -> None:
    left = tmp_path / "left"
    right = tmp_path / "right"
    left.mkdir()
    right.mkdir()
    for repo in (left, right):
        (repo / "owner.py").write_text("VALUE = 1\n", encoding="utf-8")

    with CodeMap(left) as codemap:
        codemap.index.sync()
        before = codemap.correlation.observe(
            _bundle({"anchor_id": "member", "path": "owner.py"}),
            include_relationships=False,
        )
    with CodeMap(right) as codemap:
        codemap.index.sync()
        after = codemap.correlation.observe(
            _bundle({"anchor_id": "member", "path": "owner.py"}),
            include_relationships=False,
        )
        with pytest.raises(ValueError, match="before correlation repository-mismatch"):
            codemap.correlation.delta(before, after)


def test_previous_correlation_from_foreign_repository_fails_closed(
    tmp_path: Path,
) -> None:
    left = tmp_path / "left"
    right = tmp_path / "right"
    left.mkdir()
    right.mkdir()
    for repo in (left, right):
        (repo / "owner.py").write_text("VALUE = 1\n", encoding="utf-8")

    with CodeMap(left) as codemap:
        codemap.index.sync()
        previous = codemap.correlation.observe(
            _bundle({"anchor_id": "member", "path": "owner.py"}),
            include_relationships=False,
        )
    with CodeMap(right) as codemap:
        codemap.index.sync()
        with pytest.raises(ValueError, match="before correlation repository-mismatch"):
            codemap.correlation.observe(
                _bundle({"anchor_id": "member", "path": "owner.py"}),
                include_relationships=False,
                previous_correlation=previous,
            )


def test_correlation_delta_rejects_nested_repository_evidence_tampering(
    tmp_path: Path,
) -> None:
    (tmp_path / "owner.py").write_text("VALUE = 1\n", encoding="utf-8")
    with CodeMap(tmp_path) as codemap:
        codemap.index.sync()
        packet = codemap.correlation.observe(
            _bundle({"anchor_id": "member", "path": "owner.py"}),
            include_relationships=False,
        )
        tampered = json.loads(json.dumps(packet))
        tampered["repository_evidence"]["bindings"][0]["binding_id"] = (
            "repository-evidence:forged"
        )
        tampered["correlation_identity"] = "sha256:" + packet_digest(
            "hashmarks.evidence-correlation.v2",
            {
                key: value
                for key, value in tampered.items()
                if key not in {"correlation_identity", "delta_from_previous"}
            },
        )

        with pytest.raises(ValueError, match="bindings identity mismatch"):
            codemap.correlation.delta(tampered, packet)


def test_correlation_definition_identity_is_bundle_order_invariant(
    tmp_path: Path,
) -> None:
    (tmp_path / "a.py").write_text("A = 1\n", encoding="utf-8")
    (tmp_path / "b.py").write_text("B = 1\n", encoding="utf-8")
    first = _bundle({"anchor_id": "a", "path": "a.py"})[0]
    second = _bundle({"anchor_id": "b", "path": "b.py"})[0]
    second["bundle_id"] = "observation:2"

    with CodeMap(tmp_path) as codemap:
        codemap.index.sync()
        forward = codemap.correlation.observe(
            [first, second], include_relationships=False
        )
        reverse = codemap.correlation.observe(
            [second, first], include_relationships=False
        )

    assert (
        forward["evidence_definition_identity"]
        == reverse["evidence_definition_identity"]
    )


def test_incomplete_correlation_never_admits_negative_evidence(tmp_path: Path) -> None:
    with CodeMap(tmp_path) as codemap:
        codemap.index.sync()
        packet = codemap.correlation.observe(
            _bundle(
                {"anchor_id": "missing", "path": "missing.py"},
                completeness="incomplete",
            ),
            include_relationships=False,
        )

    assert assert_object(packet["completeness"])["state"] == "incomplete"
    assert (
        assert_object(packet["completeness"])["negative_evidence"] == "not-admissible"
    )
