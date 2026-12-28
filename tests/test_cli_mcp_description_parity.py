"""Follow the advertised modes on the CLI and the native MCP channels."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest

from hashmarks.cli import main
from hashmarks.codemap.task_evidence_initial import decode_initial_packet
from hashmarks.mcp_sdk_server import close_sdk_server
from hashmarks.mcp_server import build_server


@pytest.mark.host_mcp_sdk
def test_shorter_requests_keep_the_original_ambiguity(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    pytest.importorskip("mcp")
    from mcp.types import CallToolResult, TextContent

    for name in ("left", "right"):
        (tmp_path / f"{name}.py").write_text("def calculate(): return 42\n")
    task = "fix calculate"
    args = ["--workspace", str(tmp_path), "task-evidence", task]
    assert main([*args, "--presentation", "text"]) == 0
    full = json.loads(capsys.readouterr().out)
    hint = full["presentation"]["text"]
    assert hint.count("--result-mode initial") == 1
    assert "shorter_request" not in full
    assert main([*args, "--result-mode", "initial"]) == 0
    short = decode_initial_packet(json.loads(capsys.readouterr().out))
    assert (
        short["source_evidence_identity"] == full["result"]["evidence_packet_identity"]
    )
    assert (
        full["result"]["ownership"]["status"]
        == short["ownership"]["status"]
        == "ambiguous"
    )

    async def compare() -> None:
        server = build_server(tmp_path)
        try:
            long = await server.call_tool(
                "task_evidence",
                {"task": task, "result_mode": "default", "presentation": "text"},
            )
            normal = await server.call_tool("task_evidence", {"task": task})
            brief = await server.call_tool(
                "task_evidence", {"task": task, "view": "first_look"}
            )
            assert isinstance(long, CallToolResult)
            assert isinstance(brief, CallToolResult)
            assert isinstance(normal, CallToolResult)
            assert long.structured_content is not None
            assert long.structured_content["result"] == full["result"]
            assert long.structured_content["presentation"]["text"] == hint
            assert len(long.content) == 1
            assert isinstance(long.content[0], TextContent)
            assert isinstance(brief.content[0], TextContent)
            assert isinstance(normal.content[0], TextContent)
            assert long.content[0].text.count("view=first_look") == 1
            assert brief.structured_content == normal.structured_content
            assert brief.structured_content is not None
            assert decode_initial_packet(brief.structured_content) == short
            assert "view=first_look" not in brief.content[0].text
            assert len(brief.content[0].text) < len(normal.content[0].text)
        finally:
            close_sdk_server(server)

    asyncio.run(compare())
