"""Small source/test focus preserves positive evidence and explicit omissions."""

from __future__ import annotations

import asyncio
import json
from typing import TYPE_CHECKING

from contract_assertions import assert_array, assert_object, assert_records
from mcp.types import CallToolResult, TextContent

from hashmarks.cli import main
from hashmarks.codemap import CodeMap
from hashmarks.mcp_sdk_server import close_sdk_server
from hashmarks.mcp_server import build_server

if TYPE_CHECKING:
    from pathlib import Path

    import pytest


def _fixture(root: Path, *, oversized_test: bool = False) -> None:
    (root / "tests").mkdir(parents=True)
    (root / "core.py").write_text("def calculate_total(value):\n    return value + 1\n")
    filler = "".join(f"    v{i} = {i}\n" for i in range(500)) if oversized_test else ""
    (root / "tests/test_core.py").write_text(
        "import pytest\nfrom core import calculate_total as total\n\n"
        "@pytest.mark.parametrize('value', [2, 4])\n"
        "def test_total(value):\n" + filler + "    assert total(value) == value + 1\n"
    )
    (root / "tests/test_import.py").write_text(
        "import core\n\ndef test_unrelated():\n    assert True\n"
    )


def test_source_tests_retains_exact_body_test_decorator_and_qualification(
    tmp_path: Path,
) -> None:
    _fixture(tmp_path)
    with CodeMap(tmp_path) as cm:
        native = cm.structure.locality(
            "core.py::calculate_total", result_mode="member-brief"
        )
        focused = cm.structure.locality(
            "core.py::calculate_total", result_mode="source-tests"
        )
        by_name = cm.context.find_member_brief(
            "calculate_total", limit=20, result_mode="source-tests"
        )
    assert by_name["source_tests"] == focused
    for key in (
        "target_source_identity",
        "source_evidence_identity",
        "freshness",
        "negative_evidence_admissible",
        "ownership_authority",
        "execution_authority",
    ):
        assert focused[key] == native[key]
    assert "direct_calls" not in focused
    assert "direct calls" in assert_array(focused["details_omitted"])
    source, native_source = (
        assert_object(focused["definition"]),
        assert_object(native["definition"]),
    )
    for key in ("lines", "member_revision", "content", "content_complete"):
        assert source[key] == native_source[key]
    tests, native_tests = (
        assert_object(focused["related_tests"]),
        assert_object(native["related_tests"]),
    )
    assert tests["exact_test_callers"] == native_tests["exact_test_callers"]
    witness, original = (
        assert_object(tests["test_definition"]),
        assert_object(native_tests["test_definition"]),
    )
    for key in (
        "path",
        "qualname",
        "lines",
        "content",
        "member_revision",
        "decorator_context",
        "execution_authority",
    ):
        assert witness[key] == original[key]
    assert "test_import.py" not in str(tests)
    imports = assert_object(tests["file_import_witnesses"])
    assert imports["observed_test_count"] == imports["omitted_test_count"]
    assert imports["displayed_import_paths_omitted"] is True


def test_source_tests_keeps_import_candidates_if_witness_body_omitted(
    tmp_path: Path,
) -> None:
    _fixture(tmp_path, oversized_test=True)
    with CodeMap(tmp_path) as cm:
        native = cm.structure.locality(
            "core.py::calculate_total", result_mode="member-brief"
        )
        focused = cm.structure.locality(
            "core.py::calculate_total", result_mode="source-tests"
        )
    tests, original = (
        assert_object(focused["related_tests"]),
        assert_object(native["related_tests"]),
    )
    assert (
        assert_object(tests["file_import_witnesses"])["tests"]
        == assert_object(original["file_import_witnesses"])["tests"]
    )
    witness = assert_object(tests["test_definition"])
    assert witness["content_complete"] is False
    assert witness["content_omitted"] == "source-token-bound"
    assert "content" not in witness
    excerpt = assert_object(witness["witness_excerpt"])
    assert excerpt["state"] == "observed"
    full = assert_object(assert_object(original["test_definition"])["witness_excerpt"])
    assert excerpt["exact_line_receipt_omitted"] is True
    assert (
        excerpt["matching_physical_lines"]
        == assert_object(full["line_anchor"])["matching_physical_lines"]
    )
    assert excerpt["line_bytes"] == assert_object(full["line_anchor"])["line_bytes"]
    assert [
        (row["line"], row["text"]) for row in assert_records(excerpt["context_excerpt"])
    ] == [(row["line"], row["text"]) for row in assert_records(full["context_excerpt"])]
    anchor = assert_records(excerpt["context_excerpt"])[-1]
    assert anchor["text"] == "    assert total(value) == value + 1"
    assert anchor["line"] == witness["witness_line"]
    assert excerpt["execution_authority"] is False


def test_source_tests_does_not_elevate_option_spelling_witness(tmp_path: Path) -> None:
    from hashmarks.codemap.structural_source_tests import structural_source_tests

    _fixture(tmp_path)
    with CodeMap(tmp_path) as cm:
        brief = cm.structure.locality(
            "core.py::calculate_total", result_mode="member-brief"
        )
    tests = assert_object(brief["related_tests"])
    assert_object(tests["test_definition"])["basis"] = "bounded-option-spelling"
    focused = assert_object(structural_source_tests(brief)["related_tests"])
    assert focused["file_import_witnesses"] == tests["file_import_witnesses"]


def test_source_tests_cli_and_sdk_exact_parity(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = tmp_path / "repo"
    _fixture(root)
    state = tmp_path / "state"
    args = ["--workspace", str(root), "--state-dir", str(state)]
    assert (
        main([*args, "find", "calculate_total", "--result-mode", "source-tests"]) == 0
    )
    cli = json.loads(capsys.readouterr().out)
    assert (
        main(
            [
                *args,
                "structural-locality",
                "core.py::calculate_total",
                "--result-mode",
                "source-tests",
            ]
        )
        == 0
    )
    assert cli["source_tests"] == json.loads(capsys.readouterr().out)
    server = build_server(root, state_dir=state)

    async def run() -> None:
        reply = await server.call_tool(
            "find", {"query": "calculate_total", "result_mode": "source-tests"}
        )
        assert isinstance(reply, CallToolResult) and not reply.is_error
        assert isinstance(reply.content[0], TextContent)
        assert cli == json.loads(reply.content[0].text) == reply.structured_content
        direct = await server.call_tool(
            "structural_locality",
            {"target": "core.py::calculate_total", "result_mode": "source-tests"},
        )
        assert isinstance(direct, CallToolResult) and not direct.is_error
        assert direct.structured_content == cli["source_tests"]

    try:
        asyncio.run(run())
    finally:
        close_sdk_server(server)
