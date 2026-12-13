"""Workspace affinity must not promote invalid producer coordinates."""

from __future__ import annotations

import hashlib
import json
from contextlib import closing
from dataclasses import dataclass, replace
from functools import partial
from pathlib import Path
from typing import cast
from unittest.mock import patch

import pytest
from contract_assertions import assert_object, assert_records

from hashmarks.codemap import (
    CodeMap,
    parsers,
    repository_index_store,
    structural_locality_measurement,
)
from hashmarks.codemap.model import CODEMAP_SCHEMA, ParsedArtifact
from hashmarks.codemap.providers import ProviderStatus
from hashmarks.codemap.repository_index_store import ArtifactStore
from hashmarks.codemap.structural_locality_delta import structural_locality_delta
from hashmarks.codemap.structural_locality_model import locality_identity

_SOURCE = (
    b"TIMEOUT = 1\n\n"
    b"def helper(limit=1):\n    value = limit\n    return value\n\n"
    b"def entry():\n    return 1\n"
)
_INVALID_SPANS = [(True, 5), (3, True), (3.0, 5.0), (3.5, 5.5), ("3", "5")]


@dataclass
class SpanProvider:
    span: tuple[object, object]

    def signature(self, language: str) -> str:
        return f"workspace-coordinate-fixture:{self.span!r}"

    def status(self) -> ProviderStatus:
        return ProviderStatus("workspace-coordinate-fixture", True)

    def enrich(
        self, artifact: ParsedArtifact, source: str | bytes, language: str
    ) -> ParsedArtifact:
        return replace(
            artifact,
            symbols=tuple(
                replace(
                    row,
                    start_line=cast("int", self.span[0]),
                    end_line=cast("int", self.span[1]),
                )
                if row.name == "helper"
                else row
                for row in artifact.symbols
            ),
        )


def _write_pair(root: Path, source: bytes = _SOURCE) -> None:
    workspace = root / "repo"
    workspace.mkdir()
    for path in ("a.py", "b.py"):
        (workspace / path).write_bytes(source)


def _codemap(root: Path, span: tuple[object, object], state: str = "state") -> CodeMap:
    return CodeMap(
        root / "repo",
        state_dir=root / state,
        artifact_db=root / "artifacts.sqlite3",
        range_provider=SpanProvider(span),
    )


def _assert_unmeasurable(cm: CodeMap, *, controls: bool = True) -> None:
    for path in ("a.py", "b.py"):
        nomination = cm.structure.store.symbol_at(path, "helper")
        assert nomination is not None
        assert (nomination["start_line"], nomination["end_line"]) == (0, 0)
        for rows in (
            cm.structure.store.symbols_containing_line(path, 1),
            cm.structure.store.symbols_overlapping_lines(path, 1, 6),
        ):
            assert [row["qualname"] for row in rows] == (
                ["TIMEOUT"] if controls else []
            )
        with pytest.raises(ValueError, match="valid declaration span"):
            cm.structure.navigation_profile([f"{path}::helper"])
        packet = cm.structure.navigation_profile(path=path, limit=1)
        expected = [f"{path}::entry"] if controls else []
        assert assert_object(packet["selection"])["eligible_count"] == len(expected)
        assert [row["target"] for row in assert_records(packet["targets"])] == expected
        assert packet["negative_evidence_admissible"] is False


@pytest.mark.parametrize("span", [*_INVALID_SPANS, (3, 5)])
def test_artifact_retains_coordinate_values_and_types(
    tmp_path: Path, span: tuple[object, object]
) -> None:
    artifact = parsers.parse_source(
        _SOURCE,
        file_digest="fixture-digest",
        language="python",
        range_provider=SpanProvider(span),
    )
    with closing(ArtifactStore(tmp_path / "artifacts.sqlite3")) as store:
        store.put(artifact)
        decoded = store.get(artifact.artifact_key)
    assert decoded is not None
    (symbol,) = [row for row in decoded.symbols if row.name == "helper"]
    assert (symbol.start_line, symbol.end_line) == span
    assert (type(symbol.start_line), type(symbol.end_line)) == tuple(
        type(value) for value in span
    )


def test_mixed_coordinate_types_retain_deterministic_occurrence_identity() -> None:
    source = b"TIMEOUT = 1\n\ndef helper(): return 1\n\ndef helper(): return 2\n"
    observed = [
        parsers.parse_source(
            source,
            file_digest="fixture-digest",
            language="python",
            range_provider=SpanProvider(("3", "3")),
        )
        for _ in range(2)
    ]
    assert observed[0] == observed[1]
    helpers = [row for row in observed[0].symbols if row.name == "helper"]
    assert [row.qualname for row in helpers] == ["helper", "helper@L5"]
    assert [(row.start_line, row.end_line) for row in helpers] == [("3", "3")] * 2
    (binding,) = [row for row in observed[0].symbols if row.name == "TIMEOUT"]
    assert (binding.start_line, binding.end_line) == (1, 1)


@pytest.mark.parametrize("span", _INVALID_SPANS)
@pytest.mark.parametrize("phase", ["cold", "reopened", "fresh-state"])
def test_workspace_and_artifact_reuse_cannot_promote_invalid_coordinates(
    tmp_path: Path, span: tuple[object, object], phase: str
) -> None:
    _write_pair(tmp_path)
    with _codemap(tmp_path, span) as cm:
        first = cm.index.sync()
        assert first.parsed_artifacts == first.reused_artifacts == 1
        if phase == "cold":
            _assert_unmeasurable(cm)
            return
    state = "fresh-state" if phase == "fresh-state" else "state"
    with _codemap(tmp_path, span, state) as reopened:
        sync = reopened.index.sync()
        assert sync.parsed_artifacts == 0
        assert sync.reused_artifacts == 2
        _assert_unmeasurable(reopened)


@pytest.mark.parametrize("span", _INVALID_SPANS)
@pytest.mark.parametrize("automatic", [False, True])
def test_invalid_workspace_callee_fails_the_whole_measurement(
    tmp_path: Path, span: tuple[object, object], automatic: bool
) -> None:
    _write_pair(tmp_path)
    (tmp_path / "repo" / "caller.py").write_text(
        "from a import helper\ndef run(): return helper()\n"
    )
    with _codemap(tmp_path, span) as cm:
        with pytest.raises(ValueError, match="valid declaration span"):
            if automatic:
                cm.structure.navigation_profile(path="caller.py", limit=1)
            else:
                cm.structure.navigation_profile(["caller.py::run"])


@pytest.mark.parametrize("span", _INVALID_SPANS)
def test_overlap_retains_names_only_at_qualified_workspace_locations(
    tmp_path: Path, span: tuple[object, object]
) -> None:
    _write_pair(tmp_path)
    with _codemap(tmp_path, span) as cm:
        packet = cm.structure.navigation_profile(
            ["a.py::entry", "b.py::entry"], overlap=True
        )
    overlap = assert_object(packet["overlap"])
    assert overlap["invalid_symbol_span_count"] == 2
    (group,) = assert_records(assert_object(overlap["symbol_names"])["groups"])
    assert group["shared_terms"] == "entry"
    assert [row["line"] for row in assert_records(group["sites"])] == [7, 7]
    assert assert_records(assert_object(overlap["python_bodies"])["groups"])
    assert overlap["files_observed"] == 2
    assert overlap["files_skipped"] == 0


def _previous_artifact_key(
    file_digest: str, language: str, grammar: str, parser: str, *, version: int = 3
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
    domain = f"hashmarks.codemap-artifact.v{version}\0".encode()
    return hashlib.sha256(domain + payload).hexdigest()


@pytest.mark.parametrize("span", [(True, 5), (3.0, 5.0), ("3", "5")])
@pytest.mark.parametrize("state", ["state", "fresh-state"])
def test_upgrade_replaces_previously_coerced_workspace_and_artifact_projections(
    tmp_path: Path, span: tuple[object, object], state: str
) -> None:
    # A single-symbol source reaches the old SQLite write with string coordinates;
    # mixed string/integer symbols previously failed during occurrence ordering.
    _write_pair(
        tmp_path,
        b"def helper():\n    value = 1\n    value += 1\n    value += 1\n    return value\n",
    )
    with (
        patch.object(parsers, "_artifact_key", _previous_artifact_key),
        patch.object(
            repository_index_store, "_stored_span", lambda start, end: (start, end)
        ),
        _codemap(tmp_path, span) as previous,
    ):
        previous.index.sync()
        rows = assert_records(
            previous.structure.navigation_profile(["a.py::helper", "b.py::helper"])[
                "targets"
            ]
        )
        expected = [int(cast("int | str | float", value)) for value in span]
        assert all(row["lines"] == expected for row in rows)
    with _codemap(tmp_path, span, state) as upgraded:
        sync = upgraded.index.sync()
        assert sync.parsed_artifacts == sync.reused_artifacts == 1
        _assert_unmeasurable(upgraded, controls=False)
    with _codemap(tmp_path, span, state) as warm:
        sync = warm.index.sync()
        assert sync.parsed_artifacts == 0
        assert sync.reused_artifacts == 2
        _assert_unmeasurable(warm, controls=False)


def test_native_integer_coordinates_remain_reusable_and_measurable(
    tmp_path: Path,
) -> None:
    _write_pair(tmp_path)
    for state in ("state", "state", "fresh-state"):
        with _codemap(tmp_path, (3, 5), state) as cm:
            cm.index.sync()
            rows = assert_records(
                cm.structure.navigation_profile(["a.py::helper", "b.py::helper"])[
                    "targets"
                ]
            )
            assert [row["lines"] for row in rows] == [[3, 5], [3, 5]]


@pytest.mark.parametrize("span", [(0, 5), (-1, 5), (5, 3), (1, 2**64), (-(2**64), 1)])
def test_invalid_integer_span_cannot_match_lines_or_hide_valid_siblings(
    tmp_path: Path, span: tuple[int, int]
) -> None:
    _write_pair(tmp_path)
    for state in ("state", "state", "fresh-state"):
        with _codemap(tmp_path, span, state) as cm:
            cm.index.sync()
            _assert_unmeasurable(cm)
            assert cm.source.read("a.py::entry")["lines"] == [7, 8]
            assert (
                assert_object(cm.structure.locality("a.py::entry")["dimensions"])[
                    "context_lines"
                ]
                == 2
            )


@pytest.mark.parametrize("span", [(3.0, 5.0), (0, 5), (5, 3), (1, 100)])
def test_locality_and_named_source_reject_unmeasurable_declarations(
    tmp_path: Path, span: tuple[object, object]
) -> None:
    _write_pair(tmp_path)
    (tmp_path / "repo" / "caller.py").write_text(
        "from a import helper\ndef middle(): return helper()\ndef run(): return middle()\n"
    )
    with _codemap(tmp_path, span) as cm:
        cm.index.sync()
        for target in ("a.py::helper", "caller.py::middle", "caller.py::run"):
            with pytest.raises(ValueError, match="declaration span"):
                cm.structure.locality(target, refresh=False)
        with pytest.raises(ValueError, match="declaration span"):
            cm.source.read("a.py::helper")
        with pytest.raises(ValueError, match="declaration span"):
            cm.source.slice("a.py", 1, 1, qualname="helper")
        with patch.object(
            structural_locality_measurement,
            "locality_file_metrics",
            wraps=structural_locality_measurement.locality_file_metrics,
        ) as reads:
            bounded = cm.structure.locality("caller.py::run", max_depth=1)
        assert assert_object(bounded["dimensions"])["context_lines"] == 2
        assert [call.args[1] for call in reads.call_args_list] == ["caller.py"]


def test_upgrade_retires_partial_integer_ranges_from_v4(tmp_path: Path) -> None:
    _write_pair(tmp_path)
    span = (0, 5)
    with (
        patch.object(
            parsers, "_artifact_key", partial(_previous_artifact_key, version=4)
        ),
        patch.object(
            repository_index_store, "_stored_span", lambda start, end: (start, end)
        ),
        _codemap(tmp_path, span) as previous,
    ):
        previous.index.sync()
        assert previous.store.symbols_containing_line("a.py", 2)
    with _codemap(tmp_path, span) as upgraded:
        upgraded.index.sync()
        _assert_unmeasurable(upgraded)


@pytest.mark.parametrize("lines", [[0, 0], [1, False], [3.0, 5.0], [5, 3], [3]])
def test_resealed_invalid_locality_span_cannot_be_compared(
    tmp_path: Path, lines: list[object]
) -> None:
    _write_pair(tmp_path)
    with _codemap(tmp_path, (3, 5)) as cm:
        before = cm.structure.locality("a.py::helper")
        (tmp_path / "repo" / "a.py").write_bytes(_SOURCE + b"# edit\n")
        after = cm.structure.locality("a.py::helper")
    assert structural_locality_delta(before, after)["comparable"] is True
    assert_records(after["nodes"])[0]["lines"] = lines
    after["evidence_identity"] = locality_identity(
        {key: value for key, value in after.items() if key != "evidence_identity"}
    )
    delta = structural_locality_delta(before, after)
    assert delta["comparable"] is False
    assert delta["incomparability_reasons"] == ["after-declaration-spans"]


@pytest.mark.parametrize("lines", [None, [], [3], [3, 5, 6], "35"])
def test_missing_or_malformed_artifact_range_cannot_supply_a_location(
    lines: object,
) -> None:
    symbol = (
        parsers.parse_source(_SOURCE, file_digest="fixture-digest", language="python")
        .symbols[0]
        .as_dict()
    )
    if lines is None:
        del symbol["lines"]
    else:
        symbol["lines"] = lines
    decoded = repository_index_store._symbol_from(symbol)
    assert decoded.name == symbol["name"]
    assert (decoded.start_line, decoded.end_line) == (0, 0)
