"""Cached optional columns cannot strengthen malformed source evidence."""

from __future__ import annotations

import hashlib
import json
from contextlib import closing
from dataclasses import dataclass, replace
from pathlib import Path
from typing import cast
from unittest.mock import patch

import pytest
from contract_assertions import assert_records

from hashmarks.codemap import CodeMap, parsers, repository_index_store
from hashmarks.codemap.model import CODEMAP_SCHEMA, ParsedArtifact, SymbolRecord
from hashmarks.codemap.providers import ProviderStatus
from hashmarks.codemap.repository_index_store import ArtifactStore

_SOURCE = b"value = 1; other = 2\n"
_INVALID_COLUMNS = [
    (False, 9),
    (0, True),
    (0.0, 9.0),
    ("0", "9"),
    (None, 9),
    (0, None),
    (-1, 9),
    (0, -1),
    (9, 0),
    (9, 9),
    (0, 100),
    (0, 2**64),
    (-(2**64), 9),
]


@dataclass(frozen=True)
class ColumnProvider:
    columns: tuple[object, object]
    end_line: int = 1

    def signature(self, language: str) -> str:
        return f"source-column-fixture:{self.columns!r}:{self.end_line}"

    def status(self) -> ProviderStatus:
        return ProviderStatus("source-column-fixture", True)

    def enrich(
        self, artifact: ParsedArtifact, source: str | bytes, language: str
    ) -> ParsedArtifact:
        return replace(
            artifact,
            symbols=tuple(
                replace(
                    row,
                    end_line=self.end_line,
                    start_byte_column=cast("int | None", self.columns[0]),
                    end_byte_column=cast("int | None", self.columns[1]),
                )
                if row.name == "value"
                else row
                for row in artifact.symbols
            ),
        )


def _write_pair(root: Path, source: bytes = _SOURCE) -> None:
    workspace = root / "repo"
    workspace.mkdir()
    for path in ("a.py", "b.py"):
        (workspace / path).write_bytes(source)


def _codemap(root: Path, provider: ColumnProvider, state: str = "state") -> CodeMap:
    return CodeMap(
        root / "repo",
        state_dir=root / state,
        artifact_db=root / "artifacts.sqlite3",
        range_provider=provider,
    )


def _assert_unknown_literal_owner(cm: CodeMap, path: str, literal: str = ";") -> None:
    packet = cm.source.observe(path, literal=literal)
    assert packet["completeness"] == "complete"
    assert packet["observed_match_count"] == 1
    (hit,) = assert_records(packet["occurrences"])
    assert hit["line"] == 1 and hit["column"] == _SOURCE.decode().index(literal) + 1
    assert hit["enclosing_symbol"] is None and hit["symbol_basis"] == "unknown"


def _assert_refused_columns(cm: CodeMap) -> None:
    for path in ("a.py", "b.py"):
        with pytest.raises(ValueError, match="invalid declaration byte columns"):
            cm.source.read(f"{path}::value")
        with pytest.raises(ValueError, match="invalid declaration byte columns"):
            cm.source.slice(path, 1, 1, qualname="value")
        assert cm.source.read(f"{path}::other")["content"] == "other = 2"
        assert cm.source.slice(path, 1, 1) == _SOURCE.decode().rstrip("\n")
        _assert_unknown_literal_owner(cm, path)


@pytest.mark.parametrize("columns", [*_INVALID_COLUMNS, (0, 9), (None, None)])
def test_artifact_retains_optional_column_values_and_types(
    tmp_path: Path, columns: tuple[object, object]
) -> None:
    artifact = parsers.parse_source(
        _SOURCE,
        file_digest="fixture-digest",
        language="python",
        range_provider=ColumnProvider(columns),
    )
    with closing(ArtifactStore(tmp_path / "artifacts.sqlite3")) as store:
        store.put(artifact)
        decoded = store.get(artifact.artifact_key)
    assert decoded is not None
    (symbol,) = [row for row in decoded.symbols if row.name == "value"]
    actual = symbol.start_byte_column, symbol.end_byte_column
    assert actual == columns
    assert tuple(type(value) for value in actual) == tuple(
        type(value) for value in columns
    )


@pytest.mark.parametrize("columns", _INVALID_COLUMNS)
def test_invalid_columns_cannot_disclose_source_or_claim_literal_ownership(
    tmp_path: Path, columns: tuple[object, object]
) -> None:
    _write_pair(tmp_path)
    for phase, state in enumerate(("state", "state", "fresh-state")):
        with _codemap(tmp_path, ColumnProvider(columns), state) as cm:
            sync = cm.index.sync()
            assert sync.parsed_artifacts == (1 if phase == 0 else 0)
            assert sync.reused_artifacts == (1 if phase == 0 else 2)
            _assert_refused_columns(cm)


def test_beyond_eof_lines_cannot_claim_literal_ownership(tmp_path: Path) -> None:
    _write_pair(tmp_path)
    with _codemap(tmp_path, ColumnProvider((0, 9), end_line=100)) as cm:
        cm.index.sync()
        for path in ("a.py", "b.py"):
            _assert_unknown_literal_owner(cm, path)
            with pytest.raises(ValueError, match="declaration span exceeds source"):
                cm.source.read(f"{path}::value")


@pytest.mark.parametrize("columns", [(0, 9), (None, None)])
def test_valid_or_absent_columns_keep_source_reuse(
    tmp_path: Path, columns: tuple[object, object]
) -> None:
    _write_pair(tmp_path)
    expected = "value = 1" if columns[0] == 0 else _SOURCE.decode().rstrip("\n")
    for state in ("state", "state", "fresh-state"):
        with _codemap(tmp_path, ColumnProvider(columns), state) as cm:
            cm.index.sync()
            for path in ("a.py", "b.py"):
                assert cm.source.read(f"{path}::value")["content"] == expected


@pytest.mark.parametrize("newline", [b"\n", b"\r\n", b"\r"])
def test_multiline_utf8_columns_keep_independent_boundary_line_offsets(
    tmp_path: Path, newline: bytes
) -> None:
    prefix, first, last = "prefix = '界'; ", "value = (", "    'é')"
    raw = newline.join(
        ((prefix + first).encode(), (last + "; other = 2").encode(), b"")
    )
    _write_pair(tmp_path, raw)
    columns = len(prefix.encode()), len(last.encode())
    assert columns[0] > columns[1]
    with _codemap(tmp_path, ColumnProvider(columns, end_line=2)) as cm:
        cm.index.sync()
        for path in ("a.py", "b.py"):
            assert cm.source.read(f"{path}::value")["content"] == first + "\n" + last
            packet = cm.source.observe(path, literal="é")
            (hit,) = assert_records(packet["occurrences"])
            assert hit["enclosing_symbol"] == "value"
            assert hit["symbol_basis"] == "indexed-containing-range"


@pytest.mark.parametrize("columns", [(10, 13), (0, 10)])
def test_byte_columns_cannot_split_a_utf8_character(
    tmp_path: Path, columns: tuple[int, int]
) -> None:
    _write_pair(tmp_path, 'value = "界"; other = 2\n'.encode())
    with _codemap(tmp_path, ColumnProvider(columns)) as cm:
        cm.index.sync()
        for path in ("a.py", "b.py"):
            with pytest.raises(ValueError, match="invalid declaration byte columns"):
                cm.source.read(f"{path}::value")
            assert cm.source.read(f"{path}::other")["content"] == "other = 2"


def _previous_artifact_key(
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
    return hashlib.sha256(b"hashmarks.codemap-artifact.v5\0" + payload).hexdigest()


@pytest.mark.parametrize("columns", [("0", "9"), (None, 9)])
@pytest.mark.parametrize("state", ["state", "fresh-state"])
def test_upgrade_retires_coerced_and_lost_optional_columns(
    tmp_path: Path, columns: tuple[object, object], state: str
) -> None:
    _write_pair(tmp_path)
    provider = ColumnProvider(columns)
    serialize = SymbolRecord.as_dict

    def legacy_columns(symbol: SymbolRecord) -> dict[str, object]:
        value = serialize(symbol)
        if symbol.start_byte_column is None:
            value.pop("start_byte_column", None)
            value.pop("end_byte_column", None)
        return value

    with (
        patch.object(parsers, "_artifact_key", _previous_artifact_key),
        patch.object(SymbolRecord, "as_dict", legacy_columns),
        patch.object(
            repository_index_store, "_stored_columns", lambda start, end: (start, end)
        ),
        _codemap(tmp_path, provider) as previous,
    ):
        previous.index.sync()
        row = previous.store.symbol_at("b.py", "value")
        assert row is not None
        assert (row["start_byte_column"], row["end_byte_column"]) == (
            (0, 9) if columns[0] is not None else (None, None)
        )
    with _codemap(tmp_path, provider, state) as upgraded:
        generation = upgraded.store.generation()
        for path in ("a.py", "b.py"):
            _assert_unknown_literal_owner(upgraded, path)
            _assert_unknown_literal_owner(upgraded, path, "value")
        assert upgraded.store.generation() == generation
        sync = upgraded.index.sync()
        assert sync.parsed_artifacts == sync.reused_artifacts == 1
        _assert_refused_columns(upgraded)
    with _codemap(tmp_path, provider, state) as warm:
        sync = warm.index.sync()
        assert sync.parsed_artifacts == 0 and sync.reused_artifacts == 2
        _assert_refused_columns(warm)
