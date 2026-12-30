"""Indexed overlap shortcuts still require admitted source and complete coverage."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

from contract_assertions import assert_integer, assert_object
from test_navigation_diagnostics import _read
from test_navigation_overlap_byte_budget import _RecoveringProvider, _repository
from test_structural_locality import _codemap, _write

from hashmarks.codemap import navigation_overlap as overlap
from hashmarks.navigation_table import navigation_table


def _inputs(report: dict[str, object]) -> dict[str, object]:
    return assert_object(assert_object(_read(report)["python_parsing"])["inputs"])


def test_indexed_only_preserves_evidence_and_read_bounds(tmp_path: Path) -> None:
    plain = "Alias = int\r\nclass Record:\r\n    value: Alias\r\n"
    _write(tmp_path, "src/a.py", plain)
    _write(tmp_path, "src/b.py", "class Record:\n    flag: bool = True\n")
    _write(tmp_path, "src/c.py", "def read(flag=True): return flag\n")
    _write(tmp_path, "src/d.py", "def other(): return 1\n")
    with _codemap(tmp_path) as cm:
        cm.index.sync()
        profile = cm.structure.navigation_profile
        first = profile(path="src", limit=1, overlap=True, result_mode="diagnostics")
        warm = profile(path="src", limit=1, overlap=True, result_mode="diagnostics")
        assert profile(path="src", limit=1, overlap=True) == first["profile"]
    with _codemap(tmp_path) as cm:
        profile = cm.structure.navigation_profile
        with patch.object(overlap, "_overlap_origin", return_value="overlap_unproven"):
            reference = profile(
                path="src", limit=1, overlap=True, result_mode="diagnostics"
            )
        cm.structure._navigation_overlap_snapshot = None
        assert profile(path="src", limit=1, overlap=True) == first["profile"]
    assert first["profile"] == reference["profile"] == warm["profile"]
    assert _read(first)["store_reads"] == _read(reference)["store_reads"]
    inputs = _inputs(first)
    assert inputs["overlap_indexed_only"] == {"files": 1, "bytes": len(plain)}
    misses = assert_object(inputs["overlap_misses"])
    assert set(misses) == {"function", "assignment"}
    total = assert_object(assert_object(inputs["by_origin"])["overlap"])
    for key in ("bytes", "misses"):
        assert (
            sum(assert_integer(assert_object(row)[key]) for row in misses.values())
            == total[key]
        )
    assert "Overlap parse misses" in navigation_table(first)
    assert "Overlap from index only" in navigation_table(first)
    assert "Overlap from index only" not in navigation_table(warm)


def test_edits_invalidate_indexed_only_even_at_same_size(tmp_path: Path) -> None:
    path = "src/settings.py"
    _write(tmp_path, path, "limit = 2\n")
    with _codemap(tmp_path) as cm:
        profile = cm.structure.navigation_profile
        first = profile(path="src", overlap=True, result_mode="diagnostics")
        _write(tmp_path, path, "LIMIT = 2\n")
        changed = profile(path="src", overlap=True, result_mode="diagnostics")
        _write(tmp_path, path, "def limit(n=2): return n\n")
        function = profile(path="src", overlap=True, result_mode="diagnostics")
    assert _inputs(first)["overlap_indexed_only"] == {"files": 1, "bytes": 10}
    for report in (changed, function):
        assert assert_object(_read(report)["overlap_work"])["python_parse"]
        assert report["profile"] != first["profile"]


def test_unqualified_or_incomplete_rows_cannot_hide_work(tmp_path: Path) -> None:
    raw = b"alias = int\n"
    with _codemap(tmp_path) as cm:
        _write(tmp_path, "a.py", raw.decode())
        cm.index.sync()
        row = cm.structure.reads.file_row("a.py")
        assert row
        revision = row["file_digest"]
        rows = cm.structure.reads.symbols_for_path("a.py")
        assert (
            overlap._overlap_origin(cm.structure, "a.py", revision, row, raw, rows)
            is None
        )
        assert overlap._overlap_origin(cm.structure, "a.py", "old", row, raw, rows)
        assert overlap._overlap_origin(
            cm.structure, "a.py", revision, dict(row, artifact_key="old"), raw, rows
        )
        assert overlap._overlap_origin(cm.structure, "a.py", revision, row, raw, [])
        assert overlap._overlap_origin(
            cm.structure, "a.py", revision, row, b"def f(): pass", []
        )
    for other in (
        b"alias: int = 1",
        b"alias = LIMIT = 1",
        b"alias = int; LIMIT = 2",
        b"alias = int\nclass C:\n    x: int = 1",
        b"alias = int\rLIMIT = 1",
    ):
        assert not overlap._plain_bindings_cover_equals(other, rows * 2)


def test_recovered_syntax_cannot_authorize_indexed_only(tmp_path: Path) -> None:
    with _repository(tmp_path, {"bad.py": b"if :\n"}, _RecoveringProvider()) as cm:
        packet = cm.structure.navigation_profile(overlap=True)
    assert assert_object(packet["overlap"])["skip_reasons"] == {"parse-failed": 1}
