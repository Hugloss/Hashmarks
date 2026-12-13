"""Explicit navigation measurements require admitted source and valid spans."""

from __future__ import annotations

from dataclasses import dataclass, replace
from pathlib import Path
from unittest.mock import patch

import pytest
from contract_assertions import assert_object, assert_records

from hashmarks.codemap import CodeMap
from hashmarks.codemap.model import ParsedArtifact
from hashmarks.codemap.providers import ProviderStatus


@dataclass(frozen=True)
class QualificationProvider:
    span: tuple[int | float, int | float] | None = None
    error: str | None = None
    name: str = "run"

    def signature(self, language: str) -> str:
        return f"qualification-fixture:{self.span}:{self.error is not None}:{self.name}"

    def status(self) -> ProviderStatus:
        return ProviderStatus("qualification-fixture", True)

    def enrich(
        self, artifact: ParsedArtifact, source: str | bytes, language: str
    ) -> ParsedArtifact:
        if not any(row.name == self.name for row in artifact.symbols):
            return artifact
        return replace(
            artifact,
            parse_error=self.error,
            symbols=tuple(
                replace(row, start_line=self.span[0], end_line=self.span[1])
                if self.span is not None and row.name == self.name
                else row
                for row in artifact.symbols
            ),
        )


def _codemap(root: Path, provider: QualificationProvider) -> CodeMap:
    return CodeMap(
        root,
        state_dir=root / ".hashmarks-test-state",
        artifact_db=root / ".hashmarks-test-artifacts.sqlite3",
        range_provider=provider,
    )


@pytest.mark.parametrize("span", [(0, 3), (-1, 3), (3, 1)])
def test_invalid_explicit_span_fails_before_graph_observation(
    tmp_path: Path, span: tuple[int, int]
) -> None:
    (tmp_path / "sample.py").write_text("def run():\n    value = 1\n    return value\n")
    with _codemap(tmp_path, QualificationProvider(span=span)) as cm:
        automatic = cm.structure.navigation_profile(limit=1)
        assert automatic["targets"] == []
        assert assert_object(automatic["selection"])["eligible_count"] == 0
        with patch.object(
            cm.structure, "_locality_graph", wraps=cm.structure._locality_graph
        ) as graph:
            with pytest.raises(ValueError, match="valid declaration span"):
                cm.structure.navigation_profile(["sample.py::run"])
            graph.assert_not_called()


def test_partial_explicit_declaration_fails_without_exposing_parser_message(
    tmp_path: Path,
) -> None:
    (tmp_path / "sample.py").write_text("def run(): return 1\n")
    provider = QualificationProvider(error="incomplete parser: PRIVATE_SOURCE_MARKER")
    with _codemap(tmp_path, provider) as cm:
        automatic = cm.structure.navigation_profile(limit=1)
        assert automatic["targets"] == []
        assert assert_object(automatic["coverage"])["excluded_files"] == {
            "parse-failed": 1
        }
        with patch.object(
            cm.structure, "_locality_graph", wraps=cm.structure._locality_graph
        ) as graph:
            with pytest.raises(ValueError, match="parsed source") as error:
                cm.structure.navigation_profile(["sample.py::run"])
            graph.assert_not_called()
        assert "PRIVATE_SOURCE_MARKER" not in str(error.value)


def test_valid_custom_provider_keeps_unknown_capabilities_and_explicit_symbol_kinds(
    tmp_path: Path,
) -> None:
    (tmp_path / "sample.py").write_text(
        "class Example:\n    def method(self): return 1\n\ndef run(): return 2\n"
    )
    targets = ["sample.py::Example", "sample.py::Example.method", "sample.py::run"]
    with _codemap(tmp_path, QualificationProvider()) as cm:
        packet = cm.structure.navigation_profile(targets)
    rows = assert_records(packet["targets"])
    assert [row["target"] for row in rows] == targets
    assert all(
        assert_object(row["coverage"])["call_analysis"] == "unknown" for row in rows
    )
    coverage = assert_object(packet["coverage"])
    (language,) = assert_records(coverage["languages"])
    assert language["declaration_basis"] == "configured-provider-index"
    assert language["syntax_qualified_files"] is None
    assert packet["negative_evidence_admissible"] is False


@pytest.mark.parametrize("visibility", ["outline", "deny"])
@pytest.mark.parametrize("partial", [False, True])
def test_source_permission_precedes_explicit_evidence_qualification(
    tmp_path: Path, visibility: str, partial: bool
) -> None:
    (tmp_path / ".hashmarks-context.toml").write_text(
        f"[[rule]]\npattern='sample.py'\nvisibility='{visibility}'\n"
    )
    (tmp_path / "sample.py").write_text("def run(): return 1\n")
    provider = QualificationProvider(
        span=(3, 1), error="PRIVATE_SOURCE_MARKER" if partial else None
    )
    with _codemap(tmp_path, provider) as cm:
        with patch.object(
            cm.structure, "_locality_graph", wraps=cm.structure._locality_graph
        ) as graph:
            with pytest.raises(PermissionError) as error:
                cm.structure.navigation_profile(["sample.py::run"])
            graph.assert_not_called()
        assert "PRIVATE_SOURCE_MARKER" not in str(error.value)


@pytest.mark.parametrize("automatic", [False, True])
@pytest.mark.parametrize("partial", [False, True])
def test_invalid_callee_fails_the_profile_without_dropping_or_clamping_evidence(
    tmp_path: Path, automatic: bool, partial: bool
) -> None:
    (tmp_path / "callee.py").write_text("def helper(): return 1\n")
    (tmp_path / "owner.py").write_text(
        "from callee import helper\ndef run(): return helper()\n"
    )
    provider = QualificationProvider(
        name="helper",
        span=None if partial else (5, 1),
        error="PRIVATE_SOURCE_MARKER" if partial else None,
    )
    message = "parsed source" if partial else "valid declaration span"
    with _codemap(tmp_path, provider) as cm:
        with patch.object(
            cm.structure,
            "_locality_verification",
            wraps=cm.structure._locality_verification,
        ) as verification:
            with pytest.raises(ValueError, match=message) as error:
                if automatic:
                    cm.structure.navigation_profile(path="owner.py", limit=1)
                else:
                    cm.structure.navigation_profile(["owner.py::run"])
            verification.assert_not_called()
        assert "PRIVATE_SOURCE_MARKER" not in str(error.value)


def test_valid_custom_root_and_callee_keep_their_complete_measured_context(
    tmp_path: Path,
) -> None:
    (tmp_path / "callee.py").write_text("def helper(): return 1\n")
    (tmp_path / "owner.py").write_text(
        "from callee import helper\ndef run(): return helper()\n"
    )
    with _codemap(tmp_path, QualificationProvider(name="helper")) as cm:
        packet = cm.structure.navigation_profile(["owner.py::run"])
    (row,) = assert_records(packet["targets"])
    dimensions = assert_object(row["dimensions"])
    assert dimensions["context_lines"] == 2
    assert dimensions["file_count"] == dimensions["symbol_count"] == 2
    assert dimensions["unresolved_call_count"] == 0
    assert dimensions["external_or_unindexed_call_count"] == 0
    assert assert_object(row["coverage"])["call_analysis"] == "unknown"


@pytest.mark.parametrize("automatic", [False, True])
@pytest.mark.parametrize("callee", [False, True])
def test_fractional_spans_cannot_be_measured_as_integral_lines(
    tmp_path: Path, automatic: bool, callee: bool
) -> None:
    (tmp_path / "callee.py").write_text("def helper(): return 1\n")
    (tmp_path / "owner.py").write_text(
        "from callee import helper\ndef run(): return helper()\n"
    )
    provider = QualificationProvider(name="helper", span=(1.5, 2.5))
    target = "owner.py::run" if callee else "callee.py::helper"
    with _codemap(tmp_path, provider) as cm:
        if automatic and not callee:
            packet = cm.structure.navigation_profile(path="callee.py", limit=1)
            assert packet["targets"] == []
            assert assert_object(packet["selection"])["eligible_count"] == 0
            assert packet["negative_evidence_admissible"] is False
            return
        with pytest.raises(ValueError, match="valid declaration span"):
            if automatic:
                cm.structure.navigation_profile(path=target.split("::")[0], limit=1)
            else:
                cm.structure.navigation_profile([target])
