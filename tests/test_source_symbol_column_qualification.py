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


_RUST_VALUE = "fn value() { /* 界\rcomment */ }"
_RUST_LINE = _RUST_VALUE + " fn other() {}"
_RUST_END = len(_RUST_VALUE.encode())


@pytest.mark.parametrize(
    "columns",
    [
        (False, _RUST_END),
        (0, None),
        (None, _RUST_END),
        (0, _RUST_VALUE.encode().index("界".encode()) + 1),
        (0, len(_RUST_LINE.encode()) + 1),
    ],
)
def test_non_python_named_reads_reject_malformed_columns_without_losing_neighbors(
    tmp_path: Path, columns: tuple[object, object]
) -> None:
    path = "source.rs"
    (tmp_path / path).write_bytes((_RUST_LINE + "\r\nfn keep() {}\r\n").encode())
    with CodeMap(tmp_path, range_provider=ColumnProvider(columns)) as cm:
        cm.index.sync()
        with pytest.raises(ValueError, match="invalid declaration byte columns"):
            cm.source.read(f"{path}::value")
        with pytest.raises(ValueError, match="invalid declaration byte columns"):
            cm.source.slice(path, 1, 1, qualname="value")
        assert cm.source.slice(path, 1, 1) == _RUST_LINE
        assert cm.source.read(f"{path}::keep")["content"] == "fn keep() {}"
        (hit,) = assert_records(cm.source.observe(path, literal="keep")["occurrences"])
        assert hit["enclosing_symbol"] == "keep"


@pytest.mark.parametrize("columns", [(0, _RUST_END), (None, None)])
def test_non_python_columns_use_physical_lines_and_utf8_bytes(
    tmp_path: Path, columns: tuple[object, object]
) -> None:
    path = "source.rs"
    (tmp_path / path).write_bytes((_RUST_LINE + "\r\n").encode())
    with CodeMap(tmp_path, range_provider=ColumnProvider(columns)) as cm:
        cm.index.sync()
        expected = _RUST_VALUE if columns[0] is not None else _RUST_LINE
        assert cm.source.read(f"{path}::value")["content"] == expected
        assert cm.source.slice(path, 1, 1, qualname="value") == expected


@pytest.mark.parametrize("columns", [(0, 21), (False, 21), (0, 100)])
def test_invalid_columns_cannot_remove_a_competing_literal_owner(
    tmp_path: Path, columns: tuple[object, object]
) -> None:
    (tmp_path / "source.py").write_text(
        "value, other = (1, 2); keep = 3\n", encoding="utf-8"
    )
    with CodeMap(tmp_path, range_provider=ColumnProvider(columns)) as cm:
        cm.index.sync()
        packet = cm.source.observe("source.py", literal="value")
        assert packet["observed_match_count"] == 1
        (hit,) = assert_records(packet["occurrences"])
        assert hit["enclosing_symbol"] is None and hit["symbol_basis"] == "unknown"
        assert cm.source.read("source.py::keep")["content"] == "keep = 3"


@pytest.mark.parametrize("end_line", [2, 100])
def test_invalid_child_span_cannot_promote_an_outer_symbol(
    tmp_path: Path,
    end_line: int,
) -> None:
    (tmp_path / "source.py").write_text(
        "class Outer:\n    def value(self): return 1\n    def keep(self): return 2\n",
        encoding="utf-8",
    )
    with CodeMap(
        tmp_path, range_provider=ColumnProvider((4, 100), end_line=end_line)
    ) as cm:
        cm.index.sync()
        (hit,) = assert_records(
            cm.source.observe("source.py", literal="value")["occurrences"]
        )
        assert hit["enclosing_symbol"] is None and hit["symbol_basis"] == "unknown"
        (header,) = assert_records(
            cm.source.observe("source.py", literal="Outer")["occurrences"]
        )
        assert header["enclosing_symbol"] == "Outer"
        if end_line == 2:
            (neighbor,) = assert_records(
                cm.source.observe("source.py", literal="keep")["occurrences"]
            )
            assert neighbor["enclosing_symbol"] == "Outer.keep"


@pytest.mark.parametrize("partial", [False, True])
def test_artifact_upgrade_invalidates_cached_source_even_with_the_same_provider(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, partial: bool
) -> None:
    from hashmarks.client import RepositoryObservation
    from hashmarks.observation import ObservationState

    def observe() -> RepositoryObservation:
        # A stable byte observation cannot witness the index projection version.
        return RepositoryObservation(ObservationState.CLEAN, 1, (), True, 0)

    repo = tmp_path / "repo"
    repo.mkdir()
    line = "value = 1; keep = 12345678901234567890"
    (repo / "source.py").write_text(line + "\n", encoding="utf-8")
    (repo / "note.py").write_text("# unrelated\n", encoding="utf-8")
    provider = ColumnProvider(("0", str(len(line))))
    with (
        # The v5 scope used the unprefixed digest of grammar signatures.
        patch.object(parsers, "_ARTIFACT_KEY_DOMAIN", b""),
        patch.object(parsers, "_artifact_key", _previous_artifact_key),
        patch.object(repository_index_store, "_stored_columns", lambda a, b: (a, b)),
        _codemap(tmp_path, provider) as previous,
    ):
        monkeypatch.setattr(previous._observation_source, "observe", observe)
        previous.index.sync()
        original = previous.context.build("value", limit=1)
        assert any(item.content == line for item in original.items)
        assert previous.context.build("value", limit=1).cache_hit

    with _codemap(tmp_path, provider) as upgraded:
        monkeypatch.setattr(upgraded._observation_source, "observe", observe)
        if partial:
            assert upgraded.index.sync(["note.py"]).discovered == 2
        current = upgraded.context.build("value", limit=1)
        assert not current.cache_hit
        assert current.generation > original.generation
        assert not upgraded.index.needs_reconcile("source.py")
        assert all("keep" not in item.content for item in current.items)
        with pytest.raises(ValueError, match="invalid declaration byte columns"):
            upgraded.source.read("source.py::value")
        assert upgraded.context.build("value", limit=1).cache_hit
        assert upgraded.index.sync(["note.py"]).discovered == 1
