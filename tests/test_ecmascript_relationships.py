"""Forward and reverse script imports share indexed relative-path authority."""

from collections.abc import Iterator
from pathlib import Path

import pytest
from contract_assertions import assert_object, assert_records
from test_structural_locality import _write

from hashmarks.codemap import CodeMap
from hashmarks.codemap.providers import TreeSitterRangeProvider


@pytest.fixture
def codemap(tmp_path: Path) -> Iterator[CodeMap]:
    pytest.importorskip("tree_sitter_language_pack")
    provider = TreeSitterRangeProvider.auto()
    assert provider.available
    workspace = tmp_path / "repository"
    workspace.mkdir()
    with CodeMap(
        workspace,
        state_dir=tmp_path / "state",
        artifact_db=tmp_path / "artifacts.sqlite3",
        range_provider=provider,
    ) as cm:
        yield cm


def _import_paths(cm: CodeMap, path: str) -> list[object]:
    return [
        edge["resolved_paths"]
        for edge in assert_records(cm.relationships.deps(path)["edges"])
        if edge["kind"] == "import"
    ]


def _assert_navigation_tests(cm: CodeMap, owner: str, expected: list[str]) -> None:
    packet = cm.structure.navigation_profile([f"{owner}::owner"])
    target = assert_records(packet["targets"])[0]
    assert target["verification_paths"] == expected
    assert assert_object(target["dimensions"])["verifier_file_count"] == len(expected)
    coverage = assert_object(target["coverage"])
    assert coverage["call_analysis"] == "unavailable"
    assert target["verification_path_reasons"] == [["file-impact"] for _ in expected]
    language = assert_records(assert_object(packet["coverage"])["languages"])[0]
    assert language["relationship_completeness"] == "not-established"
    assert (
        language["verification_basis"]
        == "bounded-reverse-file-relationships-and-indexed-callers"
    )
    assert packet["negative_evidence_admissible"] is False


@pytest.mark.parametrize(
    ("owner", "test_path", "specifier"),
    [
        ("src/owner.js", "src/owner.test.js", "./owner.js"),
        ("src/owner.js", "tests/owner.test.js", "../src/owner.js"),
        ("src/owner.ts", "tests/unit/owner.test.ts", "../../src/owner.ts"),
        ("src/owner.ts", "tests/owner.test.ts", "../src/owner.js"),
        ("src/owner.mts", "tests/owner.test.mts", "../src/owner.mjs"),
        ("src/owner.cts", "tests/owner.test.cts", "../src/owner.cjs"),
        ("src/owner/index.ts", "tests/owner.test.ts", "../src/owner"),
    ],
    ids=[
        "colocated",
        "parent",
        "multiple-parents",
        "runtime-js-source-ts",
        "runtime-mjs-source-mts",
        "runtime-cjs-source-cts",
        "directory-index",
    ],
)
def test_relative_imports_agree_with_reverse_relationships_and_navigation(
    codemap: CodeMap, owner: str, test_path: str, specifier: str
) -> None:
    _write(codemap.workspace, owner, "export function owner(){ return 1; }\n")
    _write(
        codemap.workspace,
        test_path,
        f"import {{owner}} from '{specifier}';\n",
    )
    codemap.index.sync()

    assert _import_paths(codemap, test_path) == [[owner]]
    assert codemap.relationships.affected(owner)["affected_files"] == [test_path]
    assert codemap.relationships.tests(owner)["tests"] == [test_path]
    _assert_navigation_tests(codemap, owner, [test_path])


@pytest.mark.parametrize("export_clause", ["{owner}", "*"])
def test_parent_reexports_preserve_bounded_verification_paths(
    codemap: CodeMap, export_clause: str
) -> None:
    owner = "src/owner.js"
    barrel = "src/api/barrel.js"
    test_path = "tests/owner.test.js"
    _write(codemap.workspace, owner, "export function owner(){ return 1; }\n")
    _write(
        codemap.workspace,
        barrel,
        f"export {export_clause} from '../owner.js';\n",
    )
    _write(
        codemap.workspace,
        test_path,
        "import {owner} from '../src/api/barrel.js';\n",
    )
    codemap.index.sync()

    assert _import_paths(codemap, barrel) == [[owner]]
    assert _import_paths(codemap, test_path) == [[barrel]]
    assert codemap.relationships.affected(owner, max_depth=1)["affected_files"] == [
        barrel
    ]
    assert codemap.relationships.tests(owner, max_depth=1)["tests"] == []
    assert codemap.relationships.affected(owner, max_depth=2)["affected_files"] == [
        barrel,
        test_path,
    ]
    assert codemap.relationships.tests(owner, max_depth=2)["tests"] == [test_path]
    _assert_navigation_tests(codemap, owner, [test_path])


@pytest.mark.parametrize("specifier", ["../src/owner", "../src/owner.js"])
def test_ambiguous_source_candidates_remain_conservative_associations(
    codemap: CodeMap, specifier: str
) -> None:
    owners = {"src/owner.js", "src/owner.ts"}
    test_path = "tests/owner.test.js"
    for owner in sorted(owners):
        _write(codemap.workspace, owner, "export function owner(){ return 1; }\n")
    _write(
        codemap.workspace,
        test_path,
        f"import {{owner}} from '{specifier}';\n",
    )
    codemap.index.sync()

    dependencies = _import_paths(codemap, test_path)
    assert len(dependencies) == 1
    assert isinstance(dependencies[0], list)
    assert set(dependencies[0]) == owners
    for owner in sorted(owners):
        impact = codemap.relationships.affected(owner)
        assert impact["affected_files"] == [test_path]
        assert "advisory and conservative" in str(impact["evidence"])
        assert codemap.relationships.tests(owner)["tests"] == [test_path]
        _assert_navigation_tests(codemap, owner, [test_path])


@pytest.mark.parametrize(
    "specifier",
    ["../../src/owner.js", "../../../src/owner.js", "src/owner.js", "/src/owner.js"],
    ids=["parent-escape", "multiple-parent-escape", "bare-module", "absolute-path"],
)
def test_nonlocal_specifiers_do_not_guess_repository_targets(
    codemap: CodeMap, specifier: str
) -> None:
    owner = "src/owner.js"
    test_path = "tests/owner.test.js"
    _write(codemap.workspace, owner, "export function owner(){ return 1; }\n")
    _write(
        codemap.workspace,
        test_path,
        f"import {{owner}} from '{specifier}';\n",
    )
    codemap.index.sync()

    assert _import_paths(codemap, test_path) == [[]]
    assert codemap.relationships.affected(owner)["affected_files"] == []
    assert codemap.relationships.tests(owner)["tests"] == []
    _assert_navigation_tests(codemap, owner, [])


def test_relative_candidates_use_index_admission_not_filesystem_presence(
    codemap: CodeMap,
) -> None:
    owner = "src/owner.js"
    test_path = "tests/owner.test.js"
    _write(
        codemap.workspace,
        ".hashmarks-context.toml",
        "[[rule]]\npattern='src/owner.ts'\nindex=false\n"
        "[[rule]]\npattern='tests/excluded.test.js'\nindex=false\n",
    )
    for path in (owner, "src/owner.ts"):
        _write(codemap.workspace, path, "export function owner(){ return 1; }\n")
    for path in (test_path, "tests/excluded.test.js"):
        _write(
            codemap.workspace,
            path,
            "import {owner} from '../src/owner.js';\n",
        )
    codemap.index.sync()
    # A file appearing after admission must not become graph authority either.
    _write(
        codemap.workspace,
        "src/owner.tsx",
        "export function owner(){ return 1; }\n",
    )

    assert _import_paths(codemap, test_path) == [[owner]]
    assert codemap.relationships.affected(owner)["affected_files"] == [test_path]
    assert codemap.relationships.tests(owner)["tests"] == [test_path]
    graph = codemap.relationships._file_graph(native_edges=[])
    assert graph[test_path] == {owner}
    assert "src/owner.ts" not in graph
    assert "src/owner.tsx" not in graph
    assert "tests/excluded.test.js" not in graph
    _assert_navigation_tests(codemap, owner, [test_path])


def test_script_graph_uses_bulk_membership_without_per_import_reads(
    codemap: CodeMap,
) -> None:
    expected: dict[str, set[str]] = {}
    for index in range(12):
        owner = f"src/owner_{index}.ts"
        test_path = f"tests/owner_{index}.test.ts"
        _write(codemap.workspace, owner, "export function owner(){ return 1; }\n")
        _write(
            codemap.workspace,
            test_path,
            f"import {{owner}} from '../src/owner_{index}.js';\n",
        )
        expected[owner] = set()
        expected[test_path] = {owner}
    codemap.index.sync()
    codemap.store.reset_read_counters()

    graph = codemap.relationships._file_graph(native_edges=[])

    counters = codemap.store.read_counters()
    assert counters.get("file_row", 0) == 0
    assert counters.get("file_rows", 0) == 0
    assert graph == expected


def test_graph_reuse_does_not_expand_other_import_languages(codemap: CodeMap) -> None:
    _write(codemap.workspace, "go.mod", "module example.local/demo\n\ngo 1.23\n")
    _write(
        codemap.workspace,
        "owner/owner.go",
        "package owner\nfunc Value() int { return 1 }\n",
    )
    _write(
        codemap.workspace,
        "tests/owner_test.go",
        'package tests\nimport "example.local/demo/owner"\n',
    )
    codemap.index.sync()

    assert _import_paths(codemap, "tests/owner_test.go") == [["owner/owner.go"]]
    assert codemap.relationships.affected("owner/owner.go")["affected_files"] == []
