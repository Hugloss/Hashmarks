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
    assert assert_object(target["coverage"])["call_analysis"] == "bounded-static"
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
    assert assert_object(target["coverage"])["call_analysis"] == "bounded-static"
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
    assert assert_object(target["coverage"])["call_analysis"] == "unavailable"
    assert target["verification_paths"] == [test_path]
    assert assert_object(target["dimensions"])["verifier_file_count"] == 1


@pytest.mark.parametrize("esm", [False, True])
def test_javascript_qualification_preserves_spans_and_import_test_associations(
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
    assert assert_object(target["coverage"])["call_analysis"] == "unavailable"
    assert target["dimensions"] == detail["dimensions"]
    dimensions = assert_object(target["dimensions"])
    assert dimensions["target_exact_caller_count"] == 0
    assert dimensions["cross_file_symbol_count"] == 0
    assert dimensions["verifier_file_count"] == 1
    assert target["verification_paths"] == ["src/service.test.js"]
    assert target["verification_path_reasons"] == [["file-impact"]]
    if esm:
        assert nomination["available"] is True
        assert nomination["runner_evidence"] == "node-test"
    else:
        assert nomination["available"] is False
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
    assert assert_object(before["coverage"])["excluded_files"] == {
        "native-syntax-unavailable": 1
    }
    assert assert_object(after["coverage"])["excluded_files"] == {}
    target = assert_records(after["targets"])[0]
    assert target["target"] == "worker.js::work"
    assert target["span_lines"] == 3
    assert before["evidence_identity"] != after["evidence_identity"]
