"""Parser configuration qualifies measurements independently of package bytes."""

from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from contract_assertions import assert_array, assert_object

from hashmarks import python_ast_cache
from hashmarks.client import RepositoryObservation
from hashmarks.codemap import CodeMap
from hashmarks.codemap.providers import ProviderStatus, TreeSitterRangeProvider
from hashmarks.codemap.structural_locality_delta import structural_locality_delta
from hashmarks.codemap.structural_locality_model import (
    locality_identity,
    locality_measurement_identity,
    locality_parser_provenance,
)
from hashmarks.observation import ObservationState

if TYPE_CHECKING:
    from hashmarks.codemap.model import ParsedArtifact
    from hashmarks.codemap.providers import SourceRangeProvider


def _codemap(root: Path, provider: SourceRangeProvider | None = None) -> CodeMap:
    return CodeMap(
        root,
        state_dir=root / ".hashmarks-test-state",
        artifact_db=root / ".hashmarks-test-artifacts.sqlite3",
        range_provider=TreeSitterRangeProvider(None) if provider is None else provider,
    )


def _seal(packet: dict[str, object]) -> dict[str, object]:
    packet["evidence_identity"] = locality_identity(
        {key: value for key, value in packet.items() if key != "evidence_identity"}
    )
    return packet


@pytest.fixture(scope="module")
def comparable_endpoints(
    tmp_path_factory: pytest.TempPathFactory,
) -> tuple[dict[str, object], dict[str, object]]:
    root = tmp_path_factory.mktemp("parser-endpoints")
    (root / "owner.py").write_text("def owner(): return 1\n")
    note = root / "note.py"
    note.write_text("# before\n")
    with _codemap(root) as cm:
        before = cm.structure.locality("owner.py::owner", max_depth=1)
        note.write_text("# after\n")
        after = cm.structure.locality("owner.py::owner", max_depth=1)
    return before, after


def test_profile_and_locality_share_canonical_parser_provenance(tmp_path: Path) -> None:
    (tmp_path / "owner.py").write_text("def owner(): return 1\n")
    with _codemap(tmp_path) as cm:
        profile = cm.structure.navigation_profile(["owner.py::owner"])
        locality = cm.structure.locality("owner.py::owner", max_depth=1)
        expected = locality_parser_provenance(cm.index.range_provider)
    assert profile["parser_provenance"] == locality["parser_provenance"] == expected
    assert expected["python_grammar"] == python_ast_cache.python_ast_signature()
    for packet in (profile, locality):
        assert packet[
            "measurement_configuration_identity"
        ] == locality_measurement_identity(assert_object(packet["bounds"]), expected)
    assert len(json.dumps(expected)) < 512


@pytest.mark.parametrize("partial", [False, True])
@pytest.mark.parametrize("enable", [False, True])
def test_reopen_requalifies_reverse_edges_when_native_parser_changes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, partial: bool, enable: bool
) -> None:
    pytest.importorskip("tree_sitter_language_pack")
    owner = "owner.py::run"
    caller = "tests/owner.test.ts"
    (tmp_path / "tests").mkdir()
    (tmp_path / "owner.py").write_text("def run(): return 1\n")
    (tmp_path / caller).write_text("import '../owner.py';\n")
    note = tmp_path / "comment.py"

    def observe() -> RepositoryObservation:
        # A clean identity generation witnesses bytes, not parser configuration.
        return RepositoryObservation(
            ObservationState.CLEAN, 2 if note.exists() else 1, (), True, 0
        )

    native = TreeSitterRangeProvider.auto()
    with _codemap(tmp_path, None if enable else native) as cm:
        monkeypatch.setattr(cm._observation_source, "observe", observe)
        first = cm.structure.locality(owner)
        assert first["verification_paths"] == ([] if enable else [caller])

    with _codemap(tmp_path, native if enable else None) as cm:
        monkeypatch.setattr(cm._observation_source, "observe", observe)
        if partial:
            cm.index.sync(["owner.py"])
        before = cm.structure.locality(owner, refresh=False)
        assert first["parser_provenance"] != before["parser_provenance"]
        assert before["verification_paths"] == ([caller] if enable else [])
        assert not cm.index.needs_reconcile(caller)
        assert cm.index.sync(["owner.py"]).discovered == 1
        note.write_text("# unrelated change\n")
        cm.index.sync()
        after = cm.structure.locality(owner, refresh=False)
    delta = structural_locality_delta(before, after)
    assert delta["comparable"] is True
    assert (
        delta["verification_paths_added"] == delta["verification_paths_removed"] == []
    )


def test_python_grammar_qualifies_non_python_target_and_reverse_evidence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "owner.go").write_text("package example\nfunc Run() {}\n")
    (tmp_path / "caller.py").write_text("def caller(): return Run()\n")
    note = tmp_path / "note.py"
    note.write_text("# before\n")
    with _codemap(tmp_path) as cm:
        profile_before = cm.structure.navigation_profile(["owner.go::Run"])
        before = cm.structure.locality("owner.go::Run", max_depth=1)
        assert any(row["kind"] == "call" for row in cm.store.refs("Run"))
        monkeypatch.setattr(
            python_ast_cache,
            "python_ast_signature",
            lambda: "hashmarks.python-source.v3:cpython:3.99.0",
        )
        note.write_text("# unrelated comment changed\n")
        profile_after = cm.structure.navigation_profile(["owner.go::Run"])
        after = cm.structure.locality("owner.go::Run", max_depth=1)
    for first, second in ((before, after), (profile_before, profile_after)):
        assert (
            first["provider_implementation_identity"]
            == second["provider_implementation_identity"]
        )
        assert first["parser_provenance"] != second["parser_provenance"]
        assert (
            first["measurement_configuration_identity"]
            != second["measurement_configuration_identity"]
        )
    assert before["source_identity"] == after["source_identity"]
    assert before["dimensions"] == after["dimensions"]
    delta = structural_locality_delta(before, after)
    assert delta["comparable"] is False
    assert "parser-configuration-changed" in assert_array(
        delta["incomparability_reasons"]
    )


def test_member_write_under_another_parser_cannot_inherit_prior_scope(
    tmp_path: Path,
) -> None:
    pytest.importorskip("tree_sitter_language_pack")
    (tmp_path / "owner.py").write_text("def run(): return 1\n")
    caller = "owner.test.ts"
    (tmp_path / caller).write_text("import './owner.py';\n")
    native = TreeSitterRangeProvider.auto()
    with _codemap(tmp_path, native) as cm:
        cm.index.sync()
        assert cm.relationships.tests("owner.py")["tests"] == [caller]
    with _codemap(tmp_path) as cm:
        cm.index.reconcile_path(caller)
        assert not cm.index.needs_reconcile(caller)
    with _codemap(tmp_path, native) as cm:
        cm.index.sync(["owner.py"])
        assert not cm.index.needs_reconcile(caller)
        assert cm.relationships.tests("owner.py")["tests"] == [caller]


class _ConfiguredProvider:
    def __init__(self) -> None:
        self.signatures = {"typescript": "typescript-stable", "tsx": "tsx-before"}
        self.queried: set[str] = set()

    def signature(self, language: str) -> str | None:
        self.queried.add(language)
        return self.signatures.get(language)

    def enrich(
        self, artifact: ParsedArtifact, source: str | bytes, language: str
    ) -> ParsedArtifact:
        return artifact

    def status(self) -> ProviderStatus:
        return ProviderStatus("fixture", True)


@pytest.mark.parametrize("grammar", ["tsx", "javascript"])
def test_custom_native_drift_is_bound_without_disclosing_provider_details(
    tmp_path: Path, grammar: str
) -> None:
    (tmp_path / "owner.py").write_text("def owner(): return 1\n")
    note = tmp_path / "note.py"
    note.write_text("# before\n")
    provider = _ConfiguredProvider()
    with _codemap(tmp_path, provider) as cm:
        before = cm.structure.locality("owner.py::owner", max_depth=1)
        provider.signatures[grammar] = "provider-internal-detail:" + "x" * 4096
        note.write_text("# unrelated comment changed\n")
        after = cm.structure.locality("owner.py::owner", max_depth=1)
    first = assert_object(before["parser_provenance"])
    second = assert_object(after["parser_provenance"])
    assert {"python", "typescript", "tsx", "text"} <= provider.queried
    assert provider.signatures["typescript"] == "typescript-stable"
    assert first["python_grammar"] == second["python_grammar"]
    assert (
        first["parser_configuration_identity"]
        != second["parser_configuration_identity"]
    )
    assert (
        before["provider_implementation_identity"]
        == after["provider_implementation_identity"]
    )
    assert before["dimensions"] == after["dimensions"]
    assert "provider-internal-detail" not in json.dumps(second)
    assert len(json.dumps(second)) < 512
    delta = structural_locality_delta(before, after)
    assert delta["comparable"] is False
    assert "parser-configuration-changed" in assert_array(
        delta["incomparability_reasons"]
    )


def test_same_parser_comment_change_remains_comparable(
    comparable_endpoints: tuple[dict[str, object], dict[str, object]],
) -> None:
    before, after = comparable_endpoints
    delta = structural_locality_delta(before, after)
    assert delta["comparable"] is True
    assert delta["incomparability_reasons"] == []
    assert all(value == 0 for value in assert_object(delta["dimension_delta"]).values())


@pytest.mark.parametrize("endpoint", ["before", "after"])
@pytest.mark.parametrize(
    "invalid",
    [
        None,
        {},
        {"python_grammar": "hashmarks.python-source.v3:cpython:3.14.0"},
        {
            "python_grammar": "unknown",
            "parser_configuration_identity": "sha256:" + "a" * 64,
        },
        {
            "python_grammar": "x" * 257,
            "parser_configuration_identity": "sha256:" + "a" * 64,
        },
        {
            "python_grammar": "hashmarks.python-source.v3:cpython:3.14.0",
            "parser_configuration_identity": None,
        },
        {
            "python_grammar": "hashmarks.python-source.v3:cpython:3.14.0",
            "parser_configuration_identity": "sha256:bad",
        },
        {
            "python_grammar": "hashmarks.python-source.v3:cpython:3.14.0",
            "parser_configuration_identity": "sha256:" + "A" * 64,
        },
        {
            "python_grammar": "hashmarks.python-source.v3:cpython:3.14.0",
            "parser_configuration_identity": "sha256:" + "a" * 64,
            "extra": "unsupported",
        },
    ],
)
def test_missing_or_malformed_parser_authority_is_incomparable(
    comparable_endpoints: tuple[dict[str, object], dict[str, object]],
    endpoint: str,
    invalid: object,
) -> None:
    before, after = deepcopy(comparable_endpoints)
    packet = before if endpoint == "before" else after
    if invalid is None:
        packet.pop("parser_provenance")
    else:
        packet["parser_provenance"] = invalid
    _seal(packet)
    delta = structural_locality_delta(before, after)
    assert delta["comparable"] is False
    assert f"{endpoint}-parser-provenance-unqualified" in assert_array(
        delta["incomparability_reasons"]
    )
    assert f"{endpoint}-evidence-identity" not in assert_array(
        delta["incomparability_reasons"]
    )


@pytest.mark.parametrize("endpoint", ["before", "after"])
@pytest.mark.parametrize(
    "field",
    ["parser_configuration_identity", "bounds", "measurement_configuration_identity"],
)
def test_parser_authority_must_be_bound_to_measurement_configuration(
    comparable_endpoints: tuple[dict[str, object], dict[str, object]],
    endpoint: str,
    field: str,
) -> None:
    before, after = deepcopy(comparable_endpoints)
    packet = before if endpoint == "before" else after
    if field == "parser_configuration_identity":
        assert_object(packet["parser_provenance"])[field] = "sha256:" + "0" * 64
    elif field == "bounds":
        packet["bounds"] = []
    else:
        packet[field] = "sha256:" + "0" * 64
    _seal(packet)
    delta = structural_locality_delta(before, after)
    assert delta["comparable"] is False
    assert f"{endpoint}-parser-provenance-unqualified" in assert_array(
        delta["incomparability_reasons"]
    )


def test_legacy_pair_cannot_prove_matching_parser_authority(
    comparable_endpoints: tuple[dict[str, object], dict[str, object]],
) -> None:
    before, after = deepcopy(comparable_endpoints)
    for packet in (before, after):
        packet.pop("parser_provenance")
        packet["measurement_configuration_identity"] = locality_identity(
            assert_object(packet["bounds"])
        )
        _seal(packet)
    delta = structural_locality_delta(before, after)
    assert delta["comparable"] is False
    assert "before-parser-provenance-unqualified" in assert_array(
        delta["incomparability_reasons"]
    )
    assert "after-parser-provenance-unqualified" in assert_array(
        delta["incomparability_reasons"]
    )
