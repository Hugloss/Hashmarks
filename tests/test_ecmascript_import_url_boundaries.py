"""URL-bearing ESM literals remain authored facts without guessed file paths."""

from collections.abc import Iterator
from pathlib import Path

import pytest
from contract_assertions import assert_object, assert_records

from hashmarks.codemap import CodeMap
from hashmarks.codemap.providers import TreeSitterRangeProvider


@pytest.fixture
def repository(tmp_path: Path) -> Iterator[CodeMap]:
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


def _write(cm: CodeMap, path: str, source: str) -> None:
    member = cm.workspace / path
    member.parent.mkdir(parents=True, exist_ok=True)
    member.write_text(source, encoding="utf-8")


def _owner(cm: CodeMap, path: str) -> None:
    _write(cm, path, "export function owner() { return 1; }\n")


def _qualified_paths(packet: dict[str, object], expected: list[str]) -> None:
    for row in assert_records(packet["targets"]):
        assert row["verification_paths"] == expected
        assert row["verification_path_reasons"] == [["file-impact"] for _ in expected]
        assert row["exact_test_caller_files"] == 0
        assert assert_object(row["coverage"])["call_analysis"] == "unavailable"
    assert packet["negative_evidence_admissible"] is False


@pytest.mark.parametrize(
    ("specifier", "owner", "decoy", "importer"),
    [
        (
            "../src/owner.mjs?variant/../decoy.mjs",
            "src/owner.mjs",
            "src/decoy.mjs",
            "tests/owner.test.mjs",
        ),
        (
            "../src/owner.tsx#variant/../decoy.tsx",
            "src/owner.tsx",
            "src/decoy.tsx",
            "tests/owner.test.tsx",
        ),
        (
            "../src/%6fwner.ts",
            "src/owner.ts",
            "src/%6fwner.ts",
            "tests/owner.test.ts",
        ),
        (
            "./%2e%2e/src/owner.mjs",
            "src/owner.mjs",
            "tests/%2e%2e/src/owner.mjs",
            "tests/owner.test.mjs",
        ),
        (
            "../src/sub%2Fowner.mjs",
            "src/owner.mjs",
            "src/sub%2Fowner.mjs",
            "tests/owner.test.mjs",
        ),
    ],
    ids=["query", "fragment-tsx", "percent-name-ts", "encoded-parent", "separator"],
)
def test_url_components_do_not_become_filesystem_candidates(
    repository: CodeMap, specifier: str, owner: str, decoy: str, importer: str
) -> None:
    for path in (owner, decoy):
        _owner(repository, path)
    _write(repository, importer, f'import {{owner}} from "{specifier}";\nowner();\n')
    packet = repository.structure.navigation_profile(
        [f"{owner}::owner", f"{decoy}::owner"]
    )
    syntax = repository.source.ecmascript(importer)
    modules = [
        fact
        for fact in assert_records(syntax["facts"])
        if fact["kind"] == "module-declaration"
    ]
    assert len(modules) == 1
    assert modules[0]["module_specifier"] == specifier
    assert modules[0]["declaration_kind"] == "import"
    assert modules[0]["type_only"] is False
    (edge,) = assert_records(repository.relationships.deps(importer)["edges"])
    assert edge["kind"] == "import"
    assert edge["target"] == specifier
    assert edge["confidence"] == "native"
    assert edge["resolved_paths"] == []
    assert edge["resolved_symbols"] == []
    _qualified_paths(packet, [])
    for path in (owner, decoy):
        assert repository.relationships.tests(path)["tests"] == []


@pytest.mark.parametrize(
    ("owner", "importer", "specifier"),
    [
        ("src/owner.mjs", "tests/owner.test.mjs", "../src/owner.mjs"),
        ("src/owner.ts", "tests/owner.test.ts", "../src/owner.js"),
        ("src/owner/index.tsx", "tests/owner.test.tsx", "../src/owner"),
    ],
    ids=["ordinary-file", "runtime-source-suffix", "advisory-directory"],
)
def test_plain_relative_candidates_keep_advisory_navigation(
    repository: CodeMap, owner: str, importer: str, specifier: str
) -> None:
    _owner(repository, owner)
    _write(repository, importer, f'import {{owner}} from "{specifier}";\nowner();\n')
    packet = repository.structure.navigation_profile([f"{owner}::owner"])
    (edge,) = assert_records(repository.relationships.deps(importer)["edges"])
    assert edge["resolved_paths"] == [owner]
    _qualified_paths(packet, [importer])


@pytest.mark.parametrize(
    ("specifier", "has_import_edge"),
    [(r"../src/own\u0065r.mjs", False), ("../src/owner.mjs?raw", True)],
    ids=["javascript-string-escape", "query-without-decoy"],
)
def test_unsupported_spellings_preserve_unknown_without_new_resolution(
    repository: CodeMap, specifier: str, has_import_edge: bool
) -> None:
    _owner(repository, "src/owner.mjs")
    importer = "tests/owner.test.mjs"
    _write(repository, importer, f'import {{owner}} from "{specifier}";\nowner();\n')
    packet = repository.structure.navigation_profile(["src/owner.mjs::owner"])
    edges = assert_records(repository.relationships.deps(importer)["edges"])
    assert len(edges) == int(has_import_edge)
    if edges:
        assert edges[0]["target"] == specifier
        assert edges[0]["resolved_paths"] == []
    _qualified_paths(packet, [])
