"""Physical file metrics agree with declaration lines without rewriting bytes."""

from __future__ import annotations

from pathlib import Path

import pytest
from contract_assertions import assert_object, assert_records
from test_structural_locality import _codemap

from hashmarks.codemap.navigation_profile import _file_metrics


@pytest.mark.parametrize(
    "newlines",
    [
        (b"\n", b"\n", b"\n"),
        (b"\r\n", b"\r\n", b"\r\n"),
        (b"\r", b"\r", b"\r"),
        (b"\r\n", b"\r", b"\n"),
    ],
    ids=["lf", "crlf", "cr", "mixed"],
)
@pytest.mark.parametrize("terminated", [True, False])
def test_profile_file_lines_match_python_newlines_and_keep_source_identity(
    tmp_path: Path, newlines: tuple[bytes, bytes, bytes], terminated: bool
) -> None:
    lines = (b"def sample():", b"    value = 1", b"    return value")
    raw = b"".join(line + ending for line, ending in zip(lines, newlines, strict=True))
    if not terminated:
        raw = raw[: -len(newlines[-1])]
    source = tmp_path / "sample.py"
    source.write_bytes(raw)
    with _codemap(tmp_path) as repository:
        packet = repository.structure.navigation_profile(["sample.py::sample"])
        row = assert_records(packet["targets"])[0]
        detail = repository.structure.locality("sample.py::sample", refresh=False)
        _, observed = repository.source.member("sample.py", include_bytes=True)
    assert row["lines"] == [1, 3]
    assert row["span_lines"] == 3
    assert assert_object(row["file"]) == {"lines": 3, "bytes": len(raw)}
    assert row["source_identity"] == detail["source_identity"]
    assert observed == raw == source.read_bytes()


@pytest.mark.parametrize(
    ("raw", "expected_lines"),
    [
        (b"", 0),
        (b"# final unterminated line", 1),
        (b"\n", 1),
        (b"\r\n", 1),
        (b"\r\n\r\n\r", 3),
        (b"# \x0b\x0c\x1c\xc2\x85\xe2\x80\xa8\xe2\x80\xa9", 1),
    ],
    ids=[
        "empty",
        "unterminated",
        "blank-lf",
        "blank-crlf",
        "blank-mixed",
        "non-newline-separators",
    ],
)
def test_file_metrics_preserve_member_bytes_and_revision(
    tmp_path: Path, raw: bytes, expected_lines: int
) -> None:
    source = tmp_path / "sample.py"
    source.write_bytes(raw)
    with _codemap(tmp_path) as repository:
        repository.index.sync()
        before = repository.source.member("sample.py", include_bytes=True)
        metrics = _file_metrics(repository.structure, "sample.py")
        after = repository.source.member("sample.py", include_bytes=True)
    assert metrics == {"lines": expected_lines, "bytes": len(raw)}
    assert before == after
    assert after[1] == raw == source.read_bytes()
