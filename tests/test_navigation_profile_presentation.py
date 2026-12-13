"""Every navigation consumer retains parser and relationship qualifications."""

from __future__ import annotations

import copy
import json
from pathlib import Path
from unittest.mock import patch

import pytest
from contract_assertions import assert_array, assert_object, assert_records, assert_text
from test_structural_locality import _write

from hashmarks.cli import main
from hashmarks.codemap import CodeMap
from hashmarks.codemap.providers import TreeSitterRangeProvider
from hashmarks.evidence_presentation import presentation_response
from hashmarks.navigation_table import navigation_table


@pytest.fixture(scope="module")
def qualified_profile(tmp_path_factory: pytest.TempPathFactory) -> dict[str, object]:
    pytest.importorskip("tree_sitter_language_pack")
    root = tmp_path_factory.mktemp("navigation-qualifications")
    _write(
        root,
        "src/service.js",
        "export function run() {\n  return 1;\n}\n",
    )
    _write(root, "src/broken.js", "function broken( {\n")
    _write(
        root,
        "src/service.test.js",
        "import test from 'node:test';\nimport {run} from './service.js';\n"
        "test('run', () => run());\n",
    )
    with CodeMap(root, state_dir=root / ".hashmarks-test-state") as cm:
        return cm.structure.navigation_profile(path="src", limit=1)


@pytest.mark.parametrize("format", ["structured", "compact", "text"])
def test_presentation_keeps_native_coverage_and_source_references(
    qualified_profile: dict[str, object], format: str
) -> None:
    envelope = presentation_response(
        "navigation_profile", qualified_profile, format=format
    )
    assert envelope["result"] == qualified_profile
    projection = assert_object(envelope["presentation"])
    findings = {
        assert_text(assert_array(row["source_refs"])[0]): row
        for group in assert_records(projection["groups"])
        for row in assert_records(group["findings"])
    }
    assert (
        findings["/source_coverage"]["details"] == qualified_profile["source_coverage"]
    )
    target = assert_records(qualified_profile["targets"])[0]
    assert findings["/targets/0"]["details"] == target
    assert assert_object(target["coverage"])["call_analysis"] == {
        "availability": "unavailable",
        "completeness": "unknown",
        "basis": None,
        "reason": "unsupported-language",
    }
    if format == "text":
        assert "native-syntax-parse-failed" in str(projection["text"])
        assert "unsupported-language" in str(projection["text"])


def test_table_distinguishes_unsupported_calls_and_preserves_positive_tests(
    qualified_profile: dict[str, object],
) -> None:
    text = navigation_table(qualified_profile)
    row = next(line for line in text.splitlines() if "src/service.js::run" in line)
    assert row.split()[5:8] == ["?", "?", "1"]
    assert "call analysis: unavailable (unsupported-language)" in row
    assert "1 excluded by parser diagnostics" in text
    assert "native-syntax-parse-failed" in text
    assert "hashmarks[syntax]" not in text
    assert "test association is incomplete" in text


def test_legacy_profile_does_not_invent_supported_analysis(
    qualified_profile: dict[str, object],
) -> None:
    legacy = copy.deepcopy(qualified_profile)
    del legacy["source_coverage"]
    target = assert_records(legacy["targets"])[0]
    del assert_object(target["coverage"])["call_analysis"]
    text = navigation_table(legacy)
    assert "call analysis: unknown" in text
    assert "Source/parser coverage was not reported" in text


def test_cli_explains_empty_missing_parser_and_empty_scope(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _write(tmp_path, "src/worker.js", "function worker() {}\n")
    args = ["--workspace", str(tmp_path), "navigation-profile"]
    with patch.object(
        TreeSitterRangeProvider, "auto", return_value=TreeSitterRangeProvider()
    ):
        assert main([*args, "--path", "src"]) == 0
        native = json.loads(capsys.readouterr().out)
        assert native["source_coverage"]["parser_excluded_file_count"] == 1
        assert main([*args, "--path", "src", "--table"]) == 0
        text = capsys.readouterr().out
        assert "No eligible indexed" in text
        assert "native-syntax-unavailable" in text
        assert "hashmarks[syntax]" in text
        assert "standalone executables need a build with syntax support" in text
        assert main([*args, "--path", "missing", "--table"]) == 0
        empty = capsys.readouterr().out
        assert "0 source-visible indexed files" in empty
        assert "native-syntax-unavailable" not in empty


def test_parser_reason_preview_cannot_inject_terminal_lines(
    qualified_profile: dict[str, object],
) -> None:
    packet = copy.deepcopy(qualified_profile)
    coverage = assert_object(packet["source_coverage"])
    group = assert_records(coverage["parser_exclusions"])[0]
    group["reason"] = "bad\nreason\x1b[31m"
    group["reason_truncated"] = True
    coverage["parser_exclusion_groups_omitted"] = 2
    text = navigation_table(packet)
    assert "bad\\nreason\\u001b[31m [reason truncated]" in text
    assert "2 additional parser diagnostic groups omitted" in text
    assert "\x1b" not in text
