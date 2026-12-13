"""Python reverse shortcuts must preserve admitted script file associations."""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path

import pytest
from contract_assertions import assert_object, assert_records

from hashmarks.codemap import CodeMap
from hashmarks.codemap.providers import TreeSitterRangeProvider


@pytest.fixture
def native_syntax() -> TreeSitterRangeProvider:
    pytest.importorskip("tree_sitter_language_pack")
    provider = TreeSitterRangeProvider.auto()
    assert provider.available
    return provider


def _codemap(
    root: Path, files: Mapping[str, str], provider: TreeSitterRangeProvider
) -> CodeMap:
    workspace = root / "repository"
    for path, text in files.items():
        member = workspace / path
        member.parent.mkdir(parents=True, exist_ok=True)
        member.write_text(text)
    return CodeMap(
        workspace,
        state_dir=root / "state",
        artifact_db=root / "artifacts.sqlite3",
        range_provider=provider,
    )


def _script_import(kind: str, target: str) -> str:
    if kind == "commonjs":
        return f"require('{target}');\n"
    return f"import '{target}';\n"


def _assert_navigation(cm: CodeMap, expected: list[str]) -> None:
    packet = cm.structure.navigation_profile(["src/owner.py::owner"])
    target = assert_records(packet["targets"])[0]
    assert target["verification_paths"] == expected
    assert target["verification_path_reasons"] == [["file-impact"] for _ in expected]
    assert target["exact_test_caller_files"] == 0
    assert assert_object(target["dimensions"])["verifier_file_count"] == len(expected)
    assert assert_object(packet["summary"])["verifier_file_count"] == len(expected)
    assert packet["negative_evidence_admissible"] is False


@pytest.mark.parametrize("kind", ["commonjs", "esm"])
@pytest.mark.parametrize("visibility", ["source", "outline"])
def test_script_references_to_python_members_survive_reverse_queries(
    tmp_path: Path,
    native_syntax: TreeSitterRangeProvider,
    kind: str,
    visibility: str,
) -> None:
    test_path = "tests/owner.test.cjs" if kind == "commonjs" else "src/owner.test.ts"
    files = {
        "src/owner.py": "def owner():\n    return 1\n",
        test_path: _script_import(kind, "../src/owner.py"),
        ".hashmarks-context.toml": (
            f"[[rule]]\npattern='{test_path}'\nvisibility='{visibility}'\n"
        ),
    }
    with _codemap(tmp_path, files, native_syntax) as cm:
        cm.index.sync()
        edges = assert_records(cm.relationships.deps(test_path)["edges"])
        assert [edge["resolved_paths"] for edge in edges] == [["src/owner.py"]]
        assert [edge["confidence"] for edge in edges] == [
            "source-binding" if kind == "commonjs" else "native"
        ]
        impact = cm.relationships.affected("src/owner.py")
        assert impact["affected_files"] == [test_path]
        assert impact["levels"] == [[test_path]]
        assert "advisory and conservative" in str(impact["evidence"])
        assert cm.relationships.tests("src/owner.py")["tests"] == [test_path]
        _assert_navigation(cm, [test_path])


@pytest.mark.parametrize("kind", ["commonjs", "esm"])
def test_script_reference_reaches_python_owner_through_python_consumer(
    tmp_path: Path, native_syntax: TreeSitterRangeProvider, kind: str
) -> None:
    test_path = "tests/owner.test.cjs" if kind == "commonjs" else "tests/owner.test.ts"
    files = {
        "src/owner.py": "def owner():\n    return 1\n",
        "src/consumer.py": "from src.owner import owner\n",
        test_path: _script_import(kind, "../src/consumer.py"),
    }
    with _codemap(tmp_path, files, native_syntax) as cm:
        cm.index.sync()
        assert cm.relationships.affected("src/owner.py", max_depth=1)[
            "affected_files"
        ] == ["src/consumer.py"]
        assert cm.relationships.tests("src/owner.py", max_depth=1)["tests"] == []
        impact = cm.relationships.affected("src/owner.py", max_depth=2)
        assert impact["levels"] == [["src/consumer.py"], [test_path]]
        assert impact["affected_files"] == ["src/consumer.py", test_path]
        assert cm.relationships.tests("src/owner.py", max_depth=2)["tests"] == [
            test_path
        ]
        _assert_navigation(cm, [test_path])


@pytest.mark.parametrize("script", ["none", "external", "denied"])
def test_python_only_impact_keeps_the_indexed_frontier(
    tmp_path: Path,
    native_syntax: TreeSitterRangeProvider,
    monkeypatch: pytest.MonkeyPatch,
    script: str,
) -> None:
    files = {
        "src/owner.py": "def owner():\n    return 1\n",
        "tests/test_owner.py": "from src.owner import owner\n",
    }
    if script == "external":
        files["tests/other.test.cjs"] = "require('external-package');\n"
    elif script == "denied":
        files["tests/other.test.cjs"] = "require('../src/owner.py');\n"
        files[".hashmarks-context.toml"] = (
            "[[rule]]\npattern='tests/other.test.cjs'\nvisibility='deny'\n"
        )
    with _codemap(tmp_path, files, native_syntax) as cm:
        cm.index.sync()

        def unexpected_full_graph(**_kwargs: object) -> dict[str, set[str]]:
            raise AssertionError("Python-only impact materialized the full graph")

        monkeypatch.setattr(cm.relationships, "_file_graph", unexpected_full_graph)
        assert cm.relationships.affected("src/owner.py")["affected_files"] == [
            "tests/test_owner.py"
        ]
        _assert_navigation(cm, ["tests/test_owner.py"])


@pytest.mark.parametrize("kind", ["commonjs", "esm"])
def test_warm_script_import_changes_requalify_the_python_shortcut(
    tmp_path: Path,
    native_syntax: TreeSitterRangeProvider,
    monkeypatch: pytest.MonkeyPatch,
    kind: str,
) -> None:
    test_path = "tests/owner.test.cjs" if kind == "commonjs" else "tests/owner.test.ts"
    files = {
        "src/owner.py": "def owner():\n    return 1\n",
        "tests/test_owner.py": "from src.owner import owner\n",
        test_path: "// No dependency.\n",
    }
    with _codemap(tmp_path, files, native_syntax) as cm:
        cm.index.sync()

        def unexpected_full_graph(**_kwargs: object) -> dict[str, set[str]]:
            raise AssertionError("Python-only impact materialized the full graph")

        with monkeypatch.context() as patch:
            patch.setattr(cm.relationships, "_file_graph", unexpected_full_graph)
            assert cm.relationships.tests("src/owner.py")["tests"] == [
                "tests/test_owner.py"
            ]

        member = cm.workspace / test_path
        member.write_text(_script_import(kind, "../src/owner.py"))
        cm.index.sync([test_path])
        expected = sorted([test_path, "tests/test_owner.py"])
        assert cm.relationships.tests("src/owner.py")["tests"] == expected
        _assert_navigation(cm, expected)

        member.write_text("// No dependency.\n")
        cm.index.sync([test_path])
        with monkeypatch.context() as patch:
            patch.setattr(cm.relationships, "_file_graph", unexpected_full_graph)
            assert cm.relationships.tests("src/owner.py")["tests"] == [
                "tests/test_owner.py"
            ]
            _assert_navigation(cm, ["tests/test_owner.py"])
