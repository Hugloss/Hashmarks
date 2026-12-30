"""Ordered test-path facts retain the exact existing bounded graph coverage."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import pytest

from hashmarks.cli import main
from hashmarks.codemap import CodeMap
from hashmarks.operation_contract import TEST_NAVIGATION_DEFAULT_LIMIT


def _write(root: Path, files: dict[str, str]) -> None:
    for name, source in files.items():
        member = root / name
        member.parent.mkdir(parents=True, exist_ok=True)
        member.write_text(source, encoding="utf-8")


def _direct_fixture(root: Path) -> None:
    _write(
        root,
        {
            "owner.py": "def owner():\n    return 1\n",
            "bridge.py": "from owner import owner\n",
            "tests/test_z_direct.py": "from owner import owner\n",
            "tests/test_y_direct.py": "from owner import owner\n",
            "tests/test_a_indirect.py": "from bridge import owner\n",
            "tests/test_dynamic.py": (
                "from importlib import import_module\n"
                "def test_dynamic(): return import_module('owner')\n"
            ),
            "tests/test_unrelated.py": "def test_unrelated(): pass\n",
        },
    )


def test_ordered_navigation_reuses_legacy_graph_and_qualifies_omissions(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "repo"
    _direct_fixture(root)
    with CodeMap(root, state_dir=tmp_path / "state") as cm:
        cm.index.sync()

        def no_full_graph(**_kwargs: object) -> dict[str, set[str]]:
            raise AssertionError("Python navigation must retain the indexed frontier")

        monkeypatch.setattr(cm.relationships, "_file_graph", no_full_graph)
        legacy = cm.relationships.tests("owner.py")
        full = cm.relationships.test_navigation("owner.py", limit=20)
        short = cm.relationships.test_navigation("owner.py", limit=1)
        shallow = cm.relationships.test_navigation("owner.py", max_depth=1, limit=1)
        test_root = cm.relationships.test_navigation("tests/test_z_direct.py")
    assert test_root["roots"] == ["tests/test_z_direct.py"]
    assert test_root["root_test_paths"] == ["tests/test_z_direct.py"]
    assert test_root["observed_test_count"] == 0
    assert test_root["negative_evidence_admissible"] is False
    assert legacy["schema"] == "hashmarks.codemap-tests.v1"
    assert full["schema"] == "hashmarks.codemap-test-navigation.v1"
    rows = full["tests"]
    assert isinstance(rows, list)
    expected_order = [
        "tests/test_y_direct.py",
        "tests/test_z_direct.py",
        "tests/test_a_indirect.py",
    ]
    assert [row["path"] for row in rows] == expected_order
    assert sorted(expected_order) == legacy["tests"]
    assert [row["import_distance"] for row in rows] == [1, 1, 2]
    assert [row["relationship_distance"] for row in rows] == [1, 1, 2]
    assert rows[-1]["witness"] == [
        {
            "from": "tests/test_a_indirect.py",
            "to": "bridge.py",
            "basis": "indexed-unique-static-import",
        },
        {
            "from": "bridge.py",
            "to": "owner.py",
            "basis": "indexed-unique-static-import",
        },
    ]
    assert all(row["root"] == "owner.py" for row in rows)
    assert full["observed_test_count"] == 3
    assert full["omitted_test_count"] == 0
    assert short["tests"] == rows[:1]
    assert short["omitted_test_count"] == 2
    affected_files = legacy["affected_files"]
    assert isinstance(affected_files, list)
    assert short["observed_affected_file_count"] == len(affected_files)
    assert shallow["observed_test_count"] == 2
    assert shallow["omitted_test_count"] == 1
    for result in (full, short, shallow):
        assert result["negative_evidence_admissible"] is False
        assert result["completeness"] == "not-claimed"
        assert result["full_result_mode"] == "default"
        assert result["stale"] == legacy["stale"]


def test_ambiguous_symbol_query_preserves_candidate_roots(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    _write(
        root,
        {
            "left.py": "def target(): return 1\n",
            "right.py": "def target(): return 2\n",
            "tests/test_left.py": "from left import target\n",
            "tests/test_right.py": "from right import target\n",
        },
    )
    with CodeMap(root, state_dir=tmp_path / "state") as cm:
        cm.index.sync()
        packet = cm.relationships.test_navigation("target")
        assert packet["roots"] == ["left.py", "right.py"]
        rows = packet["tests"]
        assert isinstance(rows, list)
        assert [(row["path"], row["root"]) for row in rows] == [
            ("tests/test_left.py", "left.py"),
            ("tests/test_right.py", "right.py"),
        ]
        assert packet["root_scope"] == "exact-path-or-bounded-symbol-candidate-paths"
        assert packet["negative_evidence_admissible"] is False
        with pytest.raises(KeyError):
            cm.relationships.test_navigation("not_a_member_or_symbol")
        with pytest.raises(ValueError, match="limit"):
            cm.relationships.test_navigation("target", limit=0)
        with pytest.raises(ValueError, match="max_depth"):
            cm.relationships.test_navigation("target", max_depth=0)
        with pytest.raises(ValueError, match="limit"):
            cm.relationships.test_navigation("target", limit=True)


def test_relative_candidates_qualify_ambiguous_witnesses(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    _write(
        root,
        {
            "owner.ts": "export function owner() {}\n",
            "owner.js": "export function owner() {}\n",
            "tests/a.test.ts": "import { owner } from '../owner';\n",
            "tests/z.test.ts": "import { owner } from '../owner.ts';\n",
        },
    )
    with CodeMap(root, state_dir=tmp_path / "state") as cm:
        cm.index.sync()
        legacy = cm.relationships.tests("owner.ts")
        first = cm.relationships.test_navigation("owner.ts")
        second = cm.relationships.test_navigation("owner.ts")
    rows = first["tests"]
    assert isinstance(rows, list)
    assert second == first
    assert sorted(row["path"] for row in rows) == legacy["tests"]
    assert [row["path"] for row in rows] == ["tests/z.test.ts", "tests/a.test.ts"]
    assert [row["relationship_distance"] for row in rows] == [1, 1]
    assert [row["import_distance"] for row in rows] == [1, None]
    assert rows[0]["witness"][0]["basis"] == "indexed-unique-relative-import-candidate"
    assert (
        rows[1]["witness"][0]["basis"] == "indexed-ambiguous-relative-import-candidate"
    )


def test_retained_native_association_is_not_import_distance(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "repo"
    _write(
        root,
        {
            "owner.ts": "export function owner() {}\n",
            "bridge.ts": "import { owner } from './owner.ts';\n",
            "tests/link.test.ts": "import { owner } from '../bridge.ts';\n",
            "tests/indirect.test.ts": "import { owner } from '../bridge.ts';\n",
        },
    )
    with CodeMap(root, state_dir=tmp_path / "state") as cm:
        cm.index.sync()
        edges = [{"source": "tests/link.test.ts", "target": "owner.ts"}]
        monkeypatch.setattr(cm.native, "_fresh_native_file_edges", lambda: edges)
        packet = cm.relationships.test_navigation("owner.ts")
        rows = packet["tests"]
        assert isinstance(rows, list)
        assert rows == [
            {
                "path": "tests/link.test.ts",
                "relationship_distance": 1,
                "import_distance": None,
                "root": "owner.ts",
                "witness": [
                    {
                        "from": "tests/link.test.ts",
                        "to": "owner.ts",
                        "basis": "retained-native-file-association",
                    }
                ],
            },
            {
                "path": "tests/indirect.test.ts",
                "relationship_distance": 2,
                "import_distance": 2,
                "root": "owner.ts",
                "witness": [
                    {
                        "from": "tests/indirect.test.ts",
                        "to": "bridge.ts",
                        "basis": "indexed-unique-relative-import-candidate",
                    },
                    {
                        "from": "bridge.ts",
                        "to": "owner.ts",
                        "basis": "indexed-unique-relative-import-candidate",
                    },
                ],
            },
        ]
        edges.clear()
        removed = cm.relationships.test_navigation("owner.ts")
        restored = removed["tests"]
        assert isinstance(restored, list)
        assert [row["path"] for row in restored] == [
            "tests/indirect.test.ts",
            "tests/link.test.ts",
        ]
        assert [row["import_distance"] for row in restored] == [2, 2]
        assert removed["negative_evidence_admissible"] is False


def test_cli_default_bound_and_explicit_full_mode(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = tmp_path / "repo"
    _write(
        root,
        {
            "owner.py": "def owner(): return 1\n",
            **{
                f"tests/test_{index:02}.py": "from owner import owner\n"
                for index in range(TEST_NAVIGATION_DEFAULT_LIMIT + 3)
            },
        },
    )
    args = [
        "--workspace",
        str(root),
        "--state-dir",
        str(tmp_path / "state"),
        "tests",
        "owner.py",
    ]
    assert main(args) == 0
    navigation = json.loads(capsys.readouterr().out)
    assert navigation["schema"] == "hashmarks.codemap-test-navigation.v1"
    assert len(navigation["tests"]) == TEST_NAVIGATION_DEFAULT_LIMIT
    assert navigation["omitted_test_count"] == 3
    assert main([*args, "--result-mode", "default"]) == 0
    full = json.loads(capsys.readouterr().out)
    assert full["schema"] == "hashmarks.codemap-tests.v1"
    assert len(full["tests"]) == TEST_NAVIGATION_DEFAULT_LIMIT + 3
    assert main([*args, "--limit", str(len(full["tests"]))]) == 0
    all_ordered = json.loads(capsys.readouterr().out)
    assert sorted(row["path"] for row in all_ordered["tests"]) == full["tests"]
    assert all_ordered["omitted_test_count"] == 0
    for invalid in (
        ["--limit", "0"],
        ["--max-depth", "0"],
        ["--result-mode", "default", "--limit", "1"],
    ):
        with pytest.raises(SystemExit):
            main([*args, *invalid])
        assert not capsys.readouterr().out


def _assert_readable_verification(packet: dict[str, Any]) -> None:
    native = packet["result"]
    observed = native["surfaces"]["verification"]
    assert observed
    text = packet["presentation"]["text"]
    assert observed[0]["path"] in text
    assert packet["presentation"]["coverage"] == "projection-only"
    assert native["completeness"] == "not-claimed"


def test_change_impact_names_native_verification_paths_in_cli_text(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = tmp_path / "repo"
    _direct_fixture(root)
    args = [
        "--workspace",
        str(root),
        "--state-dir",
        str(tmp_path / "state"),
        "change-impact",
        "change owner in owner.py",
        "--changed",
        "owner.py",
        "--presentation",
        "text",
    ]
    assert main(args) == 0
    _assert_readable_verification(json.loads(capsys.readouterr().out))


@pytest.mark.host_mcp_sdk
def test_change_impact_names_native_verification_paths_in_sdk_text(
    tmp_path: Path,
) -> None:
    pytest.importorskip("mcp")
    from mcp.types import CallToolResult

    from hashmarks.mcp_sdk_server import close_sdk_server
    from hashmarks.mcp_server import build_server

    root = tmp_path / "repo"
    _direct_fixture(root)

    async def observe() -> None:
        server = build_server(root, state_dir=tmp_path / "state")
        try:
            result = await server.call_tool(
                "change_impact",
                {
                    "task": "change owner in owner.py",
                    "changed_paths": ["owner.py"],
                    "presentation": "text",
                },
            )
            assert isinstance(result, CallToolResult) and not result.is_error
            assert result.structured_content is not None
            _assert_readable_verification(result.structured_content)
        finally:
            close_sdk_server(server)

    asyncio.run(observe())
