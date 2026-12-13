"""Artifact reuse must not strengthen malformed producer coordinates."""

from __future__ import annotations

import hashlib
import json
from contextlib import closing
from dataclasses import dataclass, replace
from pathlib import Path
from typing import cast
from unittest.mock import patch

import pytest
from contract_assertions import assert_object, assert_records

from hashmarks.codemap import CodeMap, parsers, repository_index_store
from hashmarks.codemap.model import CODEMAP_SCHEMA, ParsedArtifact, SymbolRecord
from hashmarks.codemap.providers import (
    ProviderStatus,
    SourceRangeProvider,
    TreeSitterRangeProvider,
)
from hashmarks.codemap.repository_index_store import ArtifactStore

_SOURCE = (
    b"TIMEOUT = 1\n\n"
    b"def load_invoice(limit=1):\n    value = limit\n    return value\n\n"
    b"def entry():\n    return 1\n"
)


@dataclass(frozen=True)
class SpanProvider:
    span: tuple[int | float, int | float] = (3.5, 5.5)

    def signature(self, language: str) -> str:
        return f"artifact-coordinate-fixture:{self.span}"

    def status(self) -> ProviderStatus:
        return ProviderStatus("artifact-coordinate-fixture", True)

    def enrich(
        self, artifact: ParsedArtifact, source: str | bytes, language: str
    ) -> ParsedArtifact:
        return replace(
            artifact,
            symbols=tuple(
                replace(row, start_line=self.span[0], end_line=self.span[1])
                if row.name == "load_invoice"
                else row
                for row in artifact.symbols
            ),
        )


def _codemap(
    root: Path, provider: SourceRangeProvider, *, state: str = "state"
) -> CodeMap:
    return CodeMap(
        root / "repo",
        state_dir=root / state,
        artifact_db=root / "artifacts.sqlite3",
        range_provider=provider,
    )


def _write_pair(root: Path, raw: bytes = _SOURCE, suffix: str = "py") -> None:
    workspace = root / "repo"
    workspace.mkdir()
    for name in ("a", "b"):
        (workspace / f"{name}.{suffix}").write_bytes(raw)


def _reject_fractional_profiles(cm: CodeMap) -> None:
    for path in ("a.py", "b.py"):
        with pytest.raises(ValueError, match="valid declaration span"):
            cm.structure.navigation_profile([f"{path}::load_invoice"])
        packet = cm.structure.navigation_profile(path=path, limit=1)
        assert assert_object(packet["selection"])["eligible_count"] == 1
        (row,) = assert_records(packet["targets"])
        assert row["target"] == f"{path}::entry"
        assert packet["negative_evidence_admissible"] is False


@pytest.mark.parametrize("span", [(3, 5), (3.5, 5.5)])
def test_artifact_round_trip_preserves_serialized_coordinate_values(
    tmp_path: Path, span: tuple[int | float, int | float]
) -> None:
    artifact = parsers.parse_source(
        _SOURCE,
        file_digest="fixture-digest",
        language="python",
        range_provider=SpanProvider(span),
    )
    path = tmp_path / "artifacts.sqlite3"
    with closing(ArtifactStore(path)) as store:
        store.put(artifact)
    with closing(ArtifactStore(path)) as reopened:
        decoded = reopened.get(artifact.artifact_key)
    assert decoded == artifact


@pytest.mark.parametrize("phase", ["cold", "reopened", "fresh-state"])
def test_fractional_spans_stay_invalid_across_shared_artifacts_and_reopen(
    tmp_path: Path, phase: str
) -> None:
    _write_pair(tmp_path)
    provider = SpanProvider()
    with _codemap(tmp_path, provider) as cm:
        first = cm.index.sync()
        assert first.parsed_artifacts == first.reused_artifacts == 1
        if phase == "cold":
            _reject_fractional_profiles(cm)
            return
    state = "fresh-state" if phase == "fresh-state" else "state"
    with _codemap(tmp_path, provider, state=state) as reopened:
        sync = reopened.index.sync()
        assert sync.parsed_artifacts == 0
        assert sync.reused_artifacts == 2
        _reject_fractional_profiles(reopened)


@pytest.mark.parametrize("suffix", ["py", "ts"])
def test_native_integer_spans_retain_cold_and_warm_artifact_reuse(
    tmp_path: Path, suffix: str
) -> None:
    pytest.importorskip("tree_sitter_language_pack")
    provider = TreeSitterRangeProvider.auto()
    assert provider.available
    raw = (
        b"def helper():\n    value = 1\n    return value\n"
        if suffix == "py"
        else b"export function helper() {\n  return 1;\n}\n"
    )
    _write_pair(tmp_path, raw, suffix)
    targets = [f"{name}.{suffix}::helper" for name in ("a", "b")]
    with _codemap(tmp_path, provider) as cm:
        first = cm.index.sync()
        assert first.parsed_artifacts == first.reused_artifacts == 1
        rows = assert_records(cm.structure.navigation_profile(targets)["targets"])
        assert [row["lines"] for row in rows] == [[1, 3], [1, 3]]
        warm = cm.index.sync()
        assert warm.parsed_artifacts == 0
        assert warm.reused_artifacts == 2
    with _codemap(tmp_path, provider, state="fresh-state") as reopened:
        sync = reopened.index.sync()
        assert sync.parsed_artifacts == 0
        assert sync.reused_artifacts == 2
        rows = assert_records(reopened.structure.navigation_profile(targets)["targets"])
        assert [row["lines"] for row in rows] == [[1, 3], [1, 3]]


def _legacy_artifact_key(
    file_digest: str, language: str, grammar: str, parser: str
) -> str:
    payload = json.dumps(
        {
            "schema": CODEMAP_SCHEMA,
            "parser": parser,
            "grammar": grammar,
            "file_digest": file_digest,
            "language": language,
        },
        sort_keys=True,
        separators=(",", ":"),
    ).encode()
    return hashlib.sha256(b"hashmarks.codemap-artifact.v2\0" + payload).hexdigest()


def test_upgrade_rebuilds_previously_coerced_workspace_coordinates(
    tmp_path: Path,
) -> None:
    _write_pair(tmp_path)
    provider = SpanProvider()
    decode = repository_index_store._symbol_from

    def legacy_decode(value: dict[str, object]) -> SymbolRecord:
        lines = cast("list[int | float]", value["lines"])
        return decode({**value, "lines": [int(line) for line in lines]})

    with (
        patch.object(parsers, "_artifact_key", _legacy_artifact_key),
        patch.object(repository_index_store, "_symbol_from", legacy_decode),
        _codemap(tmp_path, provider) as previous,
    ):
        previous.index.sync()
        (row,) = assert_records(
            previous.structure.navigation_profile(["b.py::load_invoice"])["targets"]
        )
        assert row["lines"] == [3, 5]
    with _codemap(tmp_path, provider) as upgraded:
        sync = upgraded.index.sync()
        assert sync.parsed_artifacts == sync.reused_artifacts == 1
        _reject_fractional_profiles(upgraded)
    with _codemap(tmp_path, provider) as warm:
        sync = warm.index.sync()
        assert sync.parsed_artifacts == 0
        assert sync.reused_artifacts == 2
        _reject_fractional_profiles(warm)
