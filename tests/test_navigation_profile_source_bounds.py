"""Known revision-qualified source bounds constrain navigation measurements."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, replace
from pathlib import Path
from unittest.mock import patch

import pytest
from contract_assertions import assert_object, assert_records

from hashmarks.codemap import CodeMap
from hashmarks.codemap.model import ParsedArtifact
from hashmarks.codemap.providers import (
    ProviderStatus,
    SourceRangeProvider,
    TreeSitterRangeProvider,
)


@dataclass(frozen=True)
class SpanProvider:
    span: tuple[int, int] | None = None
    native: TreeSitterRangeProvider | None = None

    def signature(self, language: str) -> str:
        native = self.native.signature(language) if self.native else None
        return f"source-bounds-fixture:{self.span}:{native}"

    def status(self) -> ProviderStatus:
        return ProviderStatus("source-bounds-fixture", True)

    def enrich(
        self, artifact: ParsedArtifact, source: str | bytes, language: str
    ) -> ParsedArtifact:
        if self.native is not None:
            artifact = self.native.enrich(artifact, source, language)
        return replace(
            artifact,
            symbols=tuple(
                replace(row, start_line=self.span[0], end_line=self.span[1])
                if self.span is not None and row.name == "helper"
                else row
                for row in artifact.symbols
            ),
        )


def _codemap(root: Path, provider: SourceRangeProvider) -> CodeMap:
    return CodeMap(
        root,
        state_dir=root / ".hashmarks-test-state",
        artifact_db=root / ".hashmarks-test-artifacts.sqlite3",
        range_provider=provider,
    )


def _shared_callee(root: Path) -> None:
    (root / "callee.py").write_bytes(b"def helper(): return 1\n")
    for path in ("left.py", "right.py"):
        (root / path).write_bytes(
            b"from callee import helper\ndef run(): return helper()\n"
        )


@pytest.mark.parametrize("span", [(1, 100), (5, 8)])
@pytest.mark.parametrize("automatic", [False, True])
@pytest.mark.parametrize("callee", [False, True])
def test_known_source_rejects_spans_beyond_eof_before_measurement(
    tmp_path: Path, span: tuple[int, int], automatic: bool, callee: bool
) -> None:
    _shared_callee(tmp_path)
    target = "left.py::run" if callee else "callee.py::helper"
    with _codemap(tmp_path, SpanProvider(span)) as cm:
        with patch.object(
            cm.structure,
            "_locality_verification",
            wraps=cm.structure._locality_verification,
        ) as verification:
            with pytest.raises(ValueError, match="declaration span exceeds source"):
                if automatic:
                    cm.structure.navigation_profile(path=target.split("::")[0], limit=1)
                else:
                    cm.structure.navigation_profile([target])
            verification.assert_not_called()


@pytest.mark.parametrize("newline", [b"\n", b"\r\n", b"\r"])
@pytest.mark.parametrize("terminated", [False, True])
def test_python_exact_eof_uses_universal_newlines(
    tmp_path: Path, newline: bytes, terminated: bool
) -> None:
    raw = newline.join([b"def helper():", b"    value = 1", b"    return value"])
    if terminated:
        raw += newline
    (tmp_path / "sample.py").write_bytes(raw)
    with _codemap(tmp_path, SpanProvider()) as cm:
        packet = cm.structure.navigation_profile(["sample.py::helper"])
    (row,) = assert_records(packet["targets"])
    assert row["file"] == {"lines": 3, "bytes": len(raw)}
    assert row["lines"] == [1, 3]
    assert assert_object(row["dimensions"])["context_lines"] == 3


@pytest.fixture
def native_syntax() -> TreeSitterRangeProvider:
    pytest.importorskip("tree_sitter_language_pack")
    provider = TreeSitterRangeProvider.auto()
    assert provider.available
    return provider


@pytest.mark.parametrize("suffix", ["js", "ts"])
@pytest.mark.parametrize("newline", [b"\n", b"\r\n", b"\r"])
def test_native_exact_eof_retains_physical_lf_coordinates(
    tmp_path: Path, native_syntax: TreeSitterRangeProvider, suffix: str, newline: bytes
) -> None:
    raw = newline.join([b"export function helper() {", b"  return 1;", b"}", b""])
    path = f"sample.{suffix}"
    (tmp_path / path).write_bytes(raw)
    with _codemap(tmp_path, native_syntax) as cm:
        packet = cm.structure.navigation_profile([f"{path}::helper"])
    (row,) = assert_records(packet["targets"])
    end = 1 if newline == b"\r" else 3
    assert row["file"] == {"lines": 3, "bytes": len(raw)}
    assert row["lines"] == [1, end]
    assert assert_object(row["dimensions"])["context_lines"] == end


@pytest.mark.parametrize("suffix", ["js", "ts"])
def test_native_cr_only_span_cannot_use_universal_file_length_as_its_bound(
    tmp_path: Path, native_syntax: TreeSitterRangeProvider, suffix: str
) -> None:
    path = f"sample.{suffix}"
    (tmp_path / path).write_bytes(b"export function helper() {\r  return 1;\r}\r")
    with _codemap(tmp_path, SpanProvider((2, 2), native_syntax)) as cm:
        with pytest.raises(ValueError, match="declaration span exceeds source"):
            cm.structure.navigation_profile([f"{path}::helper"])


@pytest.mark.parametrize("unavailable", [False, True])
@pytest.mark.parametrize("select_callee", [False, True])
def test_shared_callee_reuses_known_or_unknown_revision_qualified_source(
    tmp_path: Path, unavailable: bool, select_callee: bool
) -> None:
    _shared_callee(tmp_path)
    targets = ["left.py::run", "right.py::run"]
    if select_callee:
        targets.append("callee.py::helper")
    with _codemap(tmp_path, SpanProvider((5, 8) if unavailable else None)) as cm:
        original = cm.source.member

        def member(
            relpath: str,
            *,
            include_bytes: bool = False,
            max_bytes: int | None = None,
            verify_indexed_revision: bool = False,
        ) -> tuple[dict[str, object], bytes | None]:
            if unavailable and relpath == "callee.py":
                return {
                    "path": relpath,
                    "state": "unknown",
                    "index_state": "indexed",
                    "reason": "member-revision-mismatch",
                }, None
            return original(
                relpath,
                include_bytes=include_bytes,
                max_bytes=max_bytes,
                verify_indexed_revision=verify_indexed_revision,
            )

        with patch.object(cm.source, "member", side_effect=member) as observed:
            packet = cm.structure.navigation_profile(targets)
        assert Counter(call.args[0] for call in observed.call_args_list) == {
            "left.py": 1,
            "right.py": 1,
            "callee.py": 1,
        }
    summary = assert_object(packet["summary"])
    assert summary["context_lines"] == (6 if unavailable else 3)
    assert summary["symbol_count"] == summary["file_count"] == 3
    rows = assert_records(packet["targets"])
    assert (
        rows[0]["file"]
        == rows[1]["file"]
        == {
            "lines": 2,
            "bytes": len((tmp_path / "left.py").read_bytes()),
        }
    )
    if select_callee:
        assert rows[2]["file"] == (
            {"lines": None, "bytes": None, "reason": "member-revision-mismatch"}
            if unavailable
            else {"lines": 1, "bytes": 23}
        )
    assert packet["negative_evidence_admissible"] is False
