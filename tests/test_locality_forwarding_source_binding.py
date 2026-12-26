"""Forwarding observations must describe the same admitted bytes as their span."""

from __future__ import annotations

import ast
import gc
import weakref
from pathlib import Path
from typing import Literal
from unittest.mock import patch

import pytest
from contract_assertions import assert_object, assert_records

from hashmarks import python_ast_cache
from hashmarks.codemap import CodeMap, structural_locality_measurement

Operation = Literal["locality", "profile"]


def _codemap(root: Path) -> CodeMap:
    return CodeMap(
        root,
        state_dir=root / ".hashmarks-test-state",
        artifact_db=root / ".hashmarks-test-artifacts.sqlite3",
    )


def _observe(cm: CodeMap, operation: Operation) -> dict[str, object]:
    if operation == "profile":
        return cm.structure.navigation_profile(["owner.py::owner"])
    return cm.structure.locality("owner.py::owner")


def _dimensions(packet: dict[str, object], operation: Operation) -> dict[str, object]:
    if operation == "profile":
        (target,) = assert_records(packet["targets"])
        return assert_object(target["dimensions"])
    return assert_object(packet["dimensions"])


def _source_identity(packet: dict[str, object], operation: Operation) -> object:
    if operation == "profile":
        (target,) = assert_records(packet["targets"])
        return target["source_identity"]
    return packet["source_identity"]


@pytest.mark.parametrize("operation", ["locality", "profile"])
def test_forwarding_cannot_mix_live_source_with_an_admitted_older_revision(
    tmp_path: Path, operation: Operation
) -> None:
    path = tmp_path / "owner.py"
    path.write_bytes(b"def owner(): return 1\n")
    with _codemap(tmp_path) as cm:
        before = _observe(cm, operation)
        original = cm.source.member
        changed = False

        def member(
            relpath: str,
            *,
            include_bytes: bool = False,
            max_bytes: int | None = None,
            verify_indexed_revision: bool = False,
        ) -> tuple[dict[str, object], bytes | None]:
            nonlocal changed
            result = original(
                relpath,
                include_bytes=include_bytes,
                max_bytes=max_bytes,
                verify_indexed_revision=verify_indexed_revision,
            )
            if relpath == "owner.py" and result[1] is not None and not changed:
                path.write_bytes(b"def owner(): return helper()\n")
                changed = True
            return result

        with patch.object(cm.source, "member", side_effect=member):
            raced = _observe(cm, operation)
        after = _observe(cm, operation)

    assert changed
    assert _source_identity(before, operation) == _source_identity(raced, operation)
    assert _dimensions(before, operation) == _dimensions(raced, operation)
    assert _source_identity(after, operation) != _source_identity(raced, operation)
    assert _dimensions(after, operation)["forwarding_only_symbol_count"] == 1
    assert _dimensions(after, operation)["external_or_unindexed_call_count"] == 1


@pytest.mark.parametrize("operation", ["locality", "profile"])
def test_unavailable_admitted_source_cannot_establish_forwarding(
    tmp_path: Path, operation: Operation
) -> None:
    (tmp_path / "owner.py").write_bytes(b"def owner(): return helper()\n")
    with _codemap(tmp_path) as cm:
        cm.index.sync()
        with patch.object(
            cm.source,
            "member",
            return_value=(
                {
                    "path": "owner.py",
                    "state": "unknown",
                    "index_state": "indexed",
                    "reason": "member-revision-mismatch",
                },
                None,
            ),
        ):
            observed = _observe(cm, operation)
    dimensions = _dimensions(observed, operation)
    assert dimensions["forwarding_only_symbol_count"] == 0
    assert dimensions["forwarding_unknown_symbol_count"] == 1
    if operation == "locality":
        (node,) = assert_records(observed["nodes"])
        assert node["forwarding_only"] is None
        assert node["forwarding_provider"] == "python-ast-unavailable"


@pytest.mark.parametrize("newline", [b"\n", b"\r\n", b"\r"])
def test_shared_python_source_keeps_bom_unicode_and_one_member_read(
    tmp_path: Path, newline: bytes
) -> None:
    raw = b"\xef\xbb\xbf" + newline.join(
        [
            'def left(): return len("\u00e5")'.encode(),
            b"def right(): return 1",
            b"",
        ]
    )
    (tmp_path / "owner.py").write_bytes(raw)
    with _codemap(tmp_path) as cm:
        cm.index.sync()
        with patch.object(cm.source, "member", wraps=cm.source.member) as member:
            packet = cm.structure.navigation_profile(
                ["owner.py::left", "owner.py::right"]
            )
        assert [call.args[0] for call in member.call_args_list] == ["owner.py"]
    left, right = assert_records(packet["targets"])
    assert assert_object(left["dimensions"])["forwarding_only_symbol_count"] == 1
    assert assert_object(right["dimensions"])["forwarding_only_symbol_count"] == 0
    assert all(
        assert_object(row["dimensions"])["forwarding_unknown_symbol_count"] == 0
        for row in (left, right)
    )
    assert left["file"] == right["file"] == {"lines": 2, "bytes": len(raw)}


def test_forwarding_facts_survive_tree_eviction_without_pinning_the_tree(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "owner.py").write_text(
        "def constant() -> int: return 1\n"
        "async def adapter(value: str) -> str:\n"
        "    'A docstring is not a second action.'\n"
        "    return await send(value)\n"
        "def multi():\n    marker = 1\n    return send(marker)\n"
    )
    (tmp_path / "other.py").write_text("def other(): return 2\n")
    parsed: dict[str, tuple[weakref.ReferenceType[ast.AST], ...]] = {}

    def observe_parse(
        raw: bytes,
        *,
        filename: str,
        snapshot: python_ast_cache.PythonSourceSnapshot | None = None,
    ) -> ast.Module:
        if filename == "other.py":
            gc.collect()
            assert all(node() is None for node in parsed["owner.py"])
        assert filename not in parsed
        tree = python_ast_cache.parse_python_ast(
            raw, filename=filename, snapshot=snapshot
        )
        parsed[filename] = tuple(weakref.ref(node) for node in (tree, *tree.body))
        return tree

    with _codemap(tmp_path) as cm:
        cm.index.sync()
        # Simulate immediate eviction without coupling this proof to cache size.
        monkeypatch.setattr(python_ast_cache, "_MAX_SOURCE_TREES", 0)
        monkeypatch.setattr(
            structural_locality_measurement, "parse_python_ast", observe_parse
        )
        packet = cm.structure.navigation_profile(
            [
                "owner.py::constant",
                "other.py::other",
                "owner.py::adapter",
                "owner.py::multi",
            ]
        )
    assert set(parsed) == {"owner.py", "other.py"}
    dimensions = [
        assert_object(row["dimensions"]) for row in assert_records(packet["targets"])
    ]
    assert [row["forwarding_only_symbol_count"] for row in dimensions] == [0, 0, 1, 0]
    assert all(row["forwarding_unknown_symbol_count"] == 0 for row in dimensions)


def test_ambiguous_matching_definitions_withhold_forwarding(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "owner.py").write_text("def owner(): return helper()\n")

    def ambiguous(
        raw: bytes,
        *,
        filename: str,
        snapshot: python_ast_cache.PythonSourceSnapshot | None = None,
    ) -> ast.Module:
        tree = python_ast_cache.parse_python_ast(
            raw, filename=filename, snapshot=snapshot
        )
        return ast.Module(body=tree.body * 2, type_ignores=[])

    with _codemap(tmp_path) as cm:
        monkeypatch.setattr(
            structural_locality_measurement, "parse_python_ast", ambiguous
        )
        packet = cm.structure.locality("owner.py::owner")
    (node,) = assert_records(packet["nodes"])
    assert node["forwarding_only"] is None
    assert node["forwarding_provider"] == "python-symbol-node-ambiguous"


def test_unparseable_admitted_bytes_do_not_trigger_a_live_path_fallback(
    tmp_path: Path,
) -> None:
    (tmp_path / "owner.py").write_text("def owner(): return helper()\n")
    with _codemap(tmp_path) as cm:
        cm.index.sync()
        with patch.object(
            structural_locality_measurement, "parse_python_ast", side_effect=SyntaxError
        ):
            packet = cm.structure.locality("owner.py::owner")
    (node,) = assert_records(packet["nodes"])
    assert node["forwarding_only"] is None
    assert node["forwarding_provider"] == "python-ast-unavailable"
