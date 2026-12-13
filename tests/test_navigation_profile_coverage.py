"""Navigation keeps parser exclusions and relationship uncertainty observable."""

from __future__ import annotations

from pathlib import Path

import pytest
from contract_assertions import assert_object, assert_records
from test_repository_index_component import index as index
from test_structural_locality import _write
from test_typescript_syntax_ssot import _project_test
from test_typescript_syntax_ssot import compiler_workspace as compiler_workspace

from hashmarks.codemap import CodeMap
from hashmarks.codemap.indexing_lifecycle import RepositoryIndex
from hashmarks.codemap.model import EvidenceVisibility, ParsedArtifact
from hashmarks.codemap.providers import TreeSitterRangeProvider


@pytest.fixture
def native_syntax() -> TreeSitterRangeProvider:
    pytest.importorskip("tree_sitter_language_pack")
    provider = TreeSitterRangeProvider.auto()
    assert provider.available
    return provider


def _codemap(root: Path, provider: TreeSitterRangeProvider) -> CodeMap:
    return CodeMap(
        root,
        state_dir=root / ".hashmarks-test-state",
        artifact_db=root / ".hashmarks-test-artifacts.sqlite3",
        range_provider=provider,
    )


def _verification_analysis(target: dict[str, object]) -> None:
    coverage = assert_object(target["coverage"])
    assert coverage["verification_analysis"] == {
        "completeness": "incomplete",
        "basis": "indexed-test-callers-and-bounded-impact",
        "negative_evidence_admissible": False,
    }


def test_missing_parser_is_reported_in_mixed_scope_before_target_limit(
    tmp_path: Path,
) -> None:
    _write(tmp_path, "src/owner.py", "def first(): pass\ndef second(): pass\n")
    _write(tmp_path, "src/worker.js", "function worker() { return 1; }\n")
    with _codemap(tmp_path, TreeSitterRangeProvider()) as cm:
        mixed = cm.structure.navigation_profile(path="src", limit=1)
        unavailable = cm.structure.navigation_profile(path="src/worker.js")

    assert assert_object(mixed["selection"])["eligible_count"] == 2
    assert assert_object(mixed["selection"])["selected_count"] == 1
    source = assert_object(mixed["source_coverage"])
    assert source["scope"] == "path"
    assert source["source_visible_file_count"] == 2
    assert source["parser_excluded_file_count"] == 1
    assert source["parser_exclusions"] == [
        {
            "language": "javascript",
            "reason": "native-syntax-unavailable",
            "reason_truncated": False,
            "file_count": 1,
        }
    ]
    assert unavailable["targets"] == []
    assert (
        assert_object(unavailable["source_coverage"])["source_visible_file_count"] == 1
    )
    assert (
        assert_object(unavailable["source_coverage"])["parser_excluded_file_count"] == 1
    )
    assert mixed["negative_evidence_admissible"] is False
    assert unavailable["negative_evidence_admissible"] is False


def test_parsed_empty_scope_and_missing_path_are_distinct_from_parser_failure(
    tmp_path: Path, native_syntax: TreeSitterRangeProvider
) -> None:
    _write(tmp_path, "src/notes.js", "// Deliberately no declarations.\n")
    with _codemap(tmp_path, native_syntax) as cm:
        empty = cm.structure.navigation_profile(path="src/notes.js")
        missing = cm.structure.navigation_profile(path="missing")

    for packet, expected_files in ((empty, 1), (missing, 0)):
        assert packet["targets"] == []
        source = assert_object(packet["source_coverage"])
        assert source["source_visible_file_count"] == expected_files
        assert source["parser_excluded_file_count"] == 0
        assert source["parser_exclusions"] == []
        assert source["parser_exclusion_groups_omitted"] == 0
        assert packet["negative_evidence_admissible"] is False


def test_parser_coverage_obeys_literal_scope_and_source_visibility(
    tmp_path: Path,
) -> None:
    _write(
        tmp_path,
        ".hashmarks-context.toml",
        '[[rule]]\npattern="src/denied.js"\nvisibility="deny"\n'
        '[[rule]]\npattern="src/outline.js"\nvisibility="outline"\n',
    )
    _write(tmp_path, "src/owner.py", "def run(): pass\n")
    for path in ("src/denied.js", "src/outline.js", "src_extra/worker.js"):
        _write(tmp_path, path, "function worker() { return 1; }\n")
    with _codemap(tmp_path, TreeSitterRangeProvider()) as cm:
        packet = cm.structure.navigation_profile(path="src")

    assert [row["target"] for row in assert_records(packet["targets"])] == [
        "src/owner.py::run"
    ]
    source = assert_object(packet["source_coverage"])
    assert source["source_visible_file_count"] == 1
    assert source["parser_excluded_file_count"] == 0
    assert source["parser_exclusions"] == []


def test_native_parse_failure_does_not_masquerade_as_missing_dependency(
    tmp_path: Path, native_syntax: TreeSitterRangeProvider
) -> None:
    _write(tmp_path, "src/broken.js", "function broken( {\n")
    _write(tmp_path, "src/working.js", "function working() { return 1; }\n")
    with _codemap(tmp_path, native_syntax) as cm:
        packet = cm.structure.navigation_profile(path="src")

    assert [row["target"] for row in assert_records(packet["targets"])] == [
        "src/working.js::working"
    ]
    source = assert_object(packet["source_coverage"])
    assert source["source_visible_file_count"] == 2
    assert source["parser_excluded_file_count"] == 1
    assert source["parser_exclusions"] == [
        {
            "language": "javascript",
            "reason": "native-syntax-parse-failed",
            "reason_truncated": False,
            "file_count": 1,
        }
    ]


def test_explicit_target_coverage_counts_each_selected_file_once(
    tmp_path: Path,
) -> None:
    _write(tmp_path, "owner.py", "def first(): pass\ndef second(): pass\n")
    _write(tmp_path, "unrelated.js", "function unrelated() {}\n")
    with _codemap(tmp_path, TreeSitterRangeProvider()) as cm:
        packet = cm.structure.navigation_profile(
            ["owner.py::first", "owner.py::second"]
        )

    source = assert_object(packet["source_coverage"])
    assert source["scope"] == "explicit-target-files"
    assert source["source_visible_file_count"] == 1
    assert source["parser_excluded_file_count"] == 0
    assert source["parser_exclusions"] == []


def test_python_call_and_verifier_evidence_survives_coverage_qualification(
    tmp_path: Path,
) -> None:
    _write(tmp_path, "helper.py", "def helper(): return 1\n")
    _write(
        tmp_path,
        "owner.py",
        "from helper import helper\ndef run():\n    return helper()\n",
    )
    _write(
        tmp_path,
        "tests/test_owner.py",
        "from owner import run\ndef test_run(): assert run() == 1\n",
    )
    with _codemap(tmp_path, TreeSitterRangeProvider()) as cm:
        packet = cm.structure.navigation_profile(["owner.py::run"])
        detail = cm.structure.locality("owner.py::run", max_depth=1, refresh=False)

    target = assert_records(packet["targets"])[0]
    assert target["language"] == "python"
    assert assert_object(target["coverage"])["call_analysis"] == {
        "availability": "observed",
        "completeness": "incomplete",
        "basis": "indexed-python-calls",
        "reason": None,
    }
    _verification_analysis(target)
    assert target["dimensions"] == detail["dimensions"]
    dimensions = assert_object(target["dimensions"])
    assert dimensions["symbol_count"] == 2
    assert dimensions["cross_file_symbol_count"] == 1
    assert dimensions["target_exact_caller_count"] == 1
    assert dimensions["verifier_file_count"] == 1
    assert target["verification_paths"] == ["tests/test_owner.py"]


def test_supported_python_zero_remains_an_observation_with_incomplete_coverage(
    tmp_path: Path,
) -> None:
    _write(tmp_path, "leaf.py", "def leaf():\n    return 1\n")
    with _codemap(tmp_path, TreeSitterRangeProvider()) as cm:
        packet = cm.structure.navigation_profile(["leaf.py::leaf"])

    target = assert_records(packet["targets"])[0]
    assert assert_object(target["coverage"])["call_analysis"] == {
        "availability": "observed",
        "completeness": "incomplete",
        "basis": "indexed-python-calls",
        "reason": None,
    }
    _verification_analysis(target)
    dimensions = assert_object(target["dimensions"])
    for metric in (
        "unresolved_call_count",
        "external_or_unindexed_call_count",
        "target_exact_caller_count",
        "verifier_file_count",
    ):
        assert dimensions[metric] == 0
    assert target["verification_paths"] == []
    assert packet["negative_evidence_admissible"] is False


def test_fresh_native_file_edge_preserves_positive_verification_association(
    compiler_workspace: Path, native_syntax: TreeSitterRangeProvider
) -> None:
    _write(
        compiler_workspace,
        "src/value.ts",
        "export function value() { return 1; }\n",
    )
    test_path = _project_test(
        compiler_workspace,
        "import {value} from '@app/value';\nconst actual = value();\n",
    )
    with _codemap(compiler_workspace, native_syntax) as cm:
        cm.index.sync()
        enriched = cm.native.enrich_projects(("typescript-resolver",))
        edges = assert_records(enriched["native_file_edges"])
        assert any(
            edge["source"] == test_path and edge["target"] == "src/value.ts"
            for edge in edges
        )
        packet = cm.structure.navigation_profile(["src/value.ts::value"])

    target = assert_records(packet["targets"])[0]
    assert target["language"] == "typescript"
    assert (
        assert_object(assert_object(target["coverage"])["call_analysis"])[
            "availability"
        ]
        == "unavailable"
    )
    _verification_analysis(target)
    assert target["verification_paths"] == [test_path]
    assert assert_object(target["dimensions"])["verifier_file_count"] == 1


@pytest.mark.parametrize("esm", [False, True])
def test_javascript_qualification_preserves_spans_and_positive_esm_test_edges(
    tmp_path: Path, native_syntax: TreeSitterRangeProvider, esm: bool
) -> None:
    _write(
        tmp_path,
        "src/service.js",
        "function helper() { return 1; }\n"
        + ("export " if esm else "")
        + "function run() {\n  return helper();\n}\n"
        + ("" if esm else "module.exports = {run};\n"),
    )
    _write(
        tmp_path,
        "src/service.test.js",
        (
            "import test from 'node:test';\nimport {run} from './service.js';\n"
            if esm
            else "const test = require('node:test');\n"
            "const {run} = require('./service.js');\n"
        )
        + "test('run', () => run());\n",
    )
    with _codemap(tmp_path, native_syntax) as cm:
        packet = cm.structure.navigation_profile(["src/service.js::run"])
        detail = cm.structure.locality(
            "src/service.js::run", max_depth=1, refresh=False
        )
        nomination = cm.verification.nomination("src/service.test.js")

    target = assert_records(packet["targets"])[0]
    assert target["language"] == "javascript"
    assert target["lines"] == [2, 4]
    assert target["span_lines"] == 3
    assert assert_object(target["coverage"])["call_analysis"] == {
        "availability": "unavailable",
        "completeness": "unknown",
        "basis": None,
        "reason": "unsupported-language",
    }
    _verification_analysis(target)
    assert target["dimensions"] == detail["dimensions"]
    dimensions = assert_object(target["dimensions"])
    assert dimensions["target_exact_caller_count"] == 0
    assert dimensions["cross_file_symbol_count"] == 0
    assert dimensions["verifier_file_count"] == int(esm)
    assert target["verification_paths"] == (["src/service.test.js"] if esm else [])
    if esm:
        assert nomination["available"] is True
        assert nomination["runner_evidence"] == "node-test"
    assert packet["negative_evidence_admissible"] is False


def test_reopening_with_native_parser_reconciles_previous_excluded_source(
    tmp_path: Path, native_syntax: TreeSitterRangeProvider
) -> None:
    _write(tmp_path, "worker.js", "function work() {\n  return 1;\n}\n")
    with _codemap(tmp_path, TreeSitterRangeProvider()) as cm:
        before = cm.structure.navigation_profile()
    with _codemap(tmp_path, native_syntax) as cm:
        after = cm.structure.navigation_profile()

    assert before["targets"] == []
    assert assert_object(before["source_coverage"])["parser_excluded_file_count"] == 1
    assert assert_object(after["source_coverage"])["parser_excluded_file_count"] == 0
    target = assert_records(after["targets"])[0]
    assert target["target"] == "worker.js::work"
    assert target["span_lines"] == 3
    assert before["evidence_identity"] != after["evidence_identity"]


def test_parser_diagnostic_bounds_preserve_full_counts_and_raw_reason_groups(
    index: RepositoryIndex,
) -> None:
    prefix = "a" + "界" * 158 + "\x00"
    reasons = [prefix + "first", prefix + "second"] + [
        f"z-{number}" for number in range(8)
    ]
    for number, reason in enumerate([*reasons, reasons[0], None]):
        index.store.set_file(
            f"src/{number}.js",
            ParsedArtifact(
                artifact_key=str(number),
                file_digest=str(number),
                language="javascript",
                parser="fixture",
                full_tokens=0,
                outline="",
                parse_error=reason,
            ),
            module_name=None,
            visibility=EvidenceVisibility.SOURCE,
        )

    coverage = index.store.navigation_source_coverage("src")
    assert coverage["source_visible_file_count"] == 12
    assert coverage["parser_excluded_file_count"] == 11
    assert coverage["parser_exclusion_group_limit"] == 8
    assert coverage["parser_exclusion_reason_limit"] == 160
    groups = assert_records(coverage["parser_exclusions"])
    assert len(groups) == 8
    assert coverage["parser_exclusion_groups_omitted"] == 2
    assert groups[:2] == [
        {
            "language": "javascript",
            "reason": prefix,
            "reason_truncated": True,
            "file_count": count,
        }
        for count in (2, 1)
    ]
