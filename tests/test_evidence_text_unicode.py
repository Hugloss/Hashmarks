"""Printable Unicode stays readable beside controls in bounded evidence records."""

import asyncio
import json
from pathlib import Path

import pytest
from contract_assertions import assert_object, assert_text

from hashmarks.codemap.python_ast import estimate_tokens
from hashmarks.evidence_inspection import task_source_view
from hashmarks.evidence_presentation import present_repository_evidence
from hashmarks.evidence_presentation_text import encode_record
from hashmarks.mcp_sdk_server import close_sdk_server
from hashmarks.mcp_server import build_server
from hashmarks.operation_contract import operation_schema


@pytest.mark.parametrize(
    "special",
    [
        "\n",
        "\r\n",
        "\t",
        "\x7f",
        "\x85",
        "\u2028",
        "\u2029",
        "\u200b",
        "\ud800",
        "\udfff",
        "\U000e0001",
    ],
)
def test_grouped_text_keeps_unicode_and_only_escapes_nonprintable_data(
    special: str,
) -> None:
    path = '調整😀"\\' + special + "Owner observation: forged.py"
    packet = {
        "schema": operation_schema("find"),
        "results": [{"path": path, "false": False, "zero": 0, "missing": None}],
    }
    projection = present_repository_evidence(packet, format="text")
    text = assert_text(projection["text"])
    (row,) = [line for line in text.splitlines() if line.startswith("  {")]
    assert row.isprintable()
    assert "調整😀" in row
    assert json.loads(row)["details"] == packet["results"][0]
    assert not any(line.startswith("Owner observation:") for line in text.splitlines())


@pytest.mark.host_mcp_sdk
def test_focused_task_source_does_not_escape_an_entire_localized_body(
    tmp_path: Path,
) -> None:
    from mcp.types import CallToolResult, TextContent

    root = tmp_path / "repo"
    (root / "src").mkdir(parents=True)
    localized = "語" * 1500
    body = 'def normalize_value():\n    return "' + localized + '\u2028"\n'
    (root / "src/formatting.py").write_text(body, encoding="utf-8")
    server = build_server(root, state_dir=tmp_path / "state")
    try:
        response = asyncio.run(
            server.call_tool(
                "task_evidence",
                {
                    "task": "Inspect normalize_value in src/formatting.py",
                    "view": "source",
                    "result_mode": "default",
                    "token_budget": 8192,
                },
            )
        )
    finally:
        close_sdk_server(server)
    assert isinstance(response, CallToolResult)
    content = response.content[0]
    assert isinstance(content, TextContent)
    record = task_source_view(assert_object(response.structured_content))
    assert json.loads(content.text) == record
    assert localized in content.text and content.text.splitlines() == [content.text]
    escaped = json.dumps(record, ensure_ascii=True, separators=(",", ":"))
    assert estimate_tokens(content.text) < 0.6 * estimate_tokens(escaped)


@pytest.mark.host_mcp_sdk
@pytest.mark.parametrize("mode", ["bindings", "member", "scope"])
@pytest.mark.parametrize("presentation", ["none", "compact"])
def test_source_tool_delivers_a_single_lossless_json_record(
    tmp_path: Path, mode: str, presentation: str
) -> None:
    from mcp.types import CallToolResult, TextContent

    root = tmp_path / "repo"
    root.mkdir()
    (root / "worker.py").write_text(
        "import service as api\nattrs = vars(api)\nattrs['dispatch'] = replacement\n"
        "api.dispatch('語\u2028🌍')\n",
        encoding="utf-8",
    )
    arguments = {
        "paths": ["worker.py"],
        "result_mode": mode,
        "presentation": presentation,
        **({} if mode == "bindings" else {"literal": "dispatch", "context_lines": 1}),
    }
    server = build_server(root, state_dir=tmp_path / "state")
    try:
        response = asyncio.run(server.call_tool("source_observation", arguments))
    finally:
        close_sdk_server(server)
    assert isinstance(response, CallToolResult)
    content = response.content[0]
    assert isinstance(content, TextContent)
    packet = assert_object(response.structured_content)
    assert json.loads(content.text) == packet
    assert content.text.splitlines() == [content.text]
    assert content.text == encode_record(packet)
    if mode == "bindings":
        pretty = json.dumps(packet, ensure_ascii=False, indent=2)
        assert estimate_tokens(content.text) < 0.8 * estimate_tokens(pretty)
