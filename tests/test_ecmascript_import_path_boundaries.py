"""Relative script paths keep repository-root and bare-specifier boundaries."""

from collections.abc import Iterator
from pathlib import Path

import pytest
from contract_assertions import assert_object, assert_records
from test_structural_locality import _write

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


def _owner(cm: CodeMap, path: str) -> None:
    _write(cm.workspace, path, "export function owner() { return 1; }\n")


def _import(cm: CodeMap, path: str, specifier: str) -> None:
    _write(cm.workspace, path, f"import {{owner}} from '{specifier}';\nowner();\n")


def _navigation(cm: CodeMap, owner: str, expected: list[str]) -> None:
    packet = cm.structure.navigation_profile([f"{owner}::owner"])
    target = assert_records(packet["targets"])[0]
    assert target["verification_paths"] == expected
    assert target["verification_path_reasons"] == [["file-impact"] for _ in expected]
    assert target["exact_test_caller_files"] == 0
    assert assert_object(target["coverage"])["call_analysis"] == "unavailable"
    assert cm.relationships.tests(owner)["tests"] == expected
    assert packet["negative_evidence_admissible"] is False


def _dependencies(cm: CodeMap, path: str) -> list[object]:
    return [
        edge["resolved_paths"]
        for edge in assert_records(cm.relationships.deps(path)["edges"])
        if edge["kind"] == "import"
    ]


@pytest.mark.parametrize("specifier", [".owner", "./.owner.ts"])
def test_dot_prefixed_bare_name_does_not_guess_a_relative_file(
    repository: CodeMap, specifier: str
) -> None:
    owner = "tests/.owner.ts"
    importer = "tests/owner.test.ts"
    _owner(repository, owner)
    _import(repository, importer, specifier)
    relative = specifier.startswith("./")

    _navigation(repository, owner, [importer] if relative else [])
    assert _dependencies(repository, importer) == [[owner] if relative else []]


@pytest.mark.parametrize(
    ("importer", "specifier"),
    [
        ("owner.test.ts", "./"),
        ("owner.test.ts", "."),
        ("tests/owner.test.ts", "../"),
        ("tests/owner.test.ts", ".."),
    ],
)
def test_repository_root_directory_keeps_index_candidates(
    repository: CodeMap, importer: str, specifier: str
) -> None:
    _owner(repository, "index.ts")
    _import(repository, importer, specifier)

    _navigation(repository, "index.ts", [importer])
    assert _dependencies(repository, importer) == [["index.ts"]]


@pytest.mark.parametrize(
    ("owner", "specifier", "related"),
    [
        ("src/owner/index.ts", "../src/owner", True),
        ("index.ts", "../index.ts", True),
        ("tests/owner.ts", "owner", False),
        ("index.ts", "/index.ts", False),
        ("index.ts", "../../index.ts", False),
    ],
)
def test_root_boundary_fix_preserves_existing_relative_scope(
    repository: CodeMap, owner: str, specifier: str, related: bool
) -> None:
    importer = "tests/owner.test.ts"
    _owner(repository, owner)
    _import(repository, importer, specifier)

    _navigation(repository, owner, [importer] if related else [])
    assert _dependencies(repository, importer) == [[owner] if related else []]


def test_root_index_competitors_remain_advisory_associations(
    repository: CodeMap,
) -> None:
    owners = {"index.ts", "index.tsx"}
    importer = "tests/owner.test.ts"
    for owner in sorted(owners):
        _owner(repository, owner)
    _import(repository, importer, "../")

    for owner in sorted(owners):
        _navigation(repository, owner, [importer])
    dependencies = _dependencies(repository, importer)
    assert len(dependencies) == 1
    assert isinstance(dependencies[0], list)
    assert set(dependencies[0]) == owners


def test_denied_root_index_does_not_connect_a_visible_verifier(
    repository: CodeMap,
) -> None:
    _write(
        repository.workspace,
        ".hashmarks-context.toml",
        "[[rule]]\npattern='index.ts'\nvisibility='deny'\n",
    )
    _owner(repository, "src/owner.ts")
    _write(repository.workspace, "index.ts", "export {owner} from './src/owner';\n")
    _import(repository, "tests/owner.test.ts", "../")

    _navigation(repository, "src/owner.ts", [])
    impact = repository.relationships.affected("src/owner.ts")
    assert impact["affected_files"] == []
    with pytest.raises(PermissionError):
        repository.relationships.tests("index.ts")
