"""Coverage and overlap continuation retain CLI, Python and MCP boundaries."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import cast
from unittest.mock import patch

import pytest
from contract_assertions import assert_object, assert_records
from test_structural_locality import _codemap, _write

from hashmarks.cli import main
from hashmarks.codemap import CodeMap
from hashmarks.codemap.providers import TreeSitterRangeProvider
from hashmarks.mcp_surface import HashmarksMcpSurface, McpSurfaceError
from hashmarks.navigation_table import navigation_table


def _settings(root: Path) -> None:
    for number in range(6):
        _write(
            root,
            f"config/settings_{number}.py",
            "".join(f"OPTION_{key} = {key}\n" for key in range(10)),
        )


def _family(packet: dict[str, object]) -> dict[str, object]:
    return assert_object(assert_object(packet["overlap"])["python_defaults"])


def test_cli_continues_native_groups_and_sites(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _settings(tmp_path)
    with _codemap(tmp_path) as cm:
        initial = cm.structure.navigation_profile(path="config", overlap=True)
    family = _family(initial)
    groups = assert_records(family["groups"])
    args = [
        "--workspace",
        str(tmp_path),
        "navigation-profile",
        "--path",
        "config",
        "--overlap",
    ]
    assert main([*args, "--overlap-cursor", str(family["next_cursor"])]) == 0
    following = json.loads(capsys.readouterr().out)
    assert following["coverage"] == initial["coverage"]
    assert [group["key"] for group in assert_records(_family(following)["groups"])] == [
        "option_8",
        "option_9",
    ]
    assert main([*args, "--overlap-cursor", str(groups[0]["next_sites_cursor"])]) == 0
    sites = assert_records(_family(json.loads(capsys.readouterr().out))["groups"])[0]
    assert len(assert_records(sites["sites"])) == 2
    assert sites["site_count"] == 6
    assert sites["next_sites_cursor"] is None
    assert main([*args, "--table"]) == 0
    table = capsys.readouterr().out
    assert "Coverage: 6 source-visible indexed files" in table
    assert "More overlap groups or sites are available" in table
    assert "--overlap-cursor" in table


def test_empty_table_explains_unavailable_and_failed_syntax(tmp_path: Path) -> None:
    _write(tmp_path, "client/main.ts", "export function render() {}\n")
    _write(tmp_path, "server/broken.py", "def broken(\n")
    with CodeMap(tmp_path, range_provider=TreeSitterRangeProvider()) as cm:
        client = navigation_table(cm.structure.navigation_profile(path="client"))
        broken = navigation_table(cm.structure.navigation_profile(path="server"))
        missing = navigation_table(cm.structure.navigation_profile(path="absent"))
    assert "1 syntax unavailable" in client
    assert "built-in calls: not-emitted" in client
    assert "1 parse errors" in broken
    assert "Coverage: 0 source-visible indexed files" in missing
    for table in (client, broken, missing):
        assert "does not establish complete call or test relationships" in table


@pytest.mark.parametrize("cursor", ["", "broken", "x" * 4097, 42, False, {}])
def test_invalid_cursor_never_synchronizes_python_or_mcp(
    tmp_path: Path, cursor: object
) -> None:
    _settings(tmp_path)
    with _codemap(tmp_path) as cm:
        with patch.object(cm.index, "sync", wraps=cm.index.sync) as sync:
            with pytest.raises(ValueError, match="cursor"):
                cm.structure.navigation_profile(
                    overlap=True, overlap_cursor=cast("str", cursor)
                )
            sync.assert_not_called()
    surface = HashmarksMcpSurface(str(tmp_path), state_dir=str(tmp_path / "state"))
    try:
        with pytest.raises(McpSurfaceError) as error:
            surface.navigation_profile(overlap=True, overlap_cursor=cast("str", cursor))
        assert error.value.reason == "invalid-request"
        assert surface._map.views.status()["generation"] == 0
    finally:
        surface.close()


@pytest.mark.host_mcp_sdk
def test_native_mcp_continues_groups_and_sites_and_keeps_json_mirror(
    tmp_path: Path,
) -> None:
    from mcp.server.mcpserver.exceptions import ToolError
    from mcp.types import CallToolResult, TextContent

    from hashmarks.mcp_sdk_server import close_sdk_server
    from hashmarks.mcp_server import build_server

    _settings(tmp_path)
    tool = "navigation_profile"
    server = build_server(tmp_path, state_dir=tmp_path / "state", tool_names=(tool,))

    async def request(cursor: object = None) -> dict[str, object]:
        result = await server.call_tool(
            tool, {"path": "config", "overlap": True, "overlap_cursor": cursor}
        )
        assert isinstance(result, CallToolResult) and not result.is_error
        packet = assert_object(result.structured_content)
        content = result.content[0]
        assert isinstance(content, TextContent)
        assert json.loads(content.text) == packet
        return packet

    async def exercise() -> None:
        first = await request()
        family = _family(first)
        next_group = await request(family["next_cursor"])
        assert len(assert_records(_family(next_group)["groups"])) == 2
        assert next_group["coverage"] == first["coverage"]
        group = assert_records(family["groups"])[0]
        next_sites = await request(group["next_sites_cursor"])
        remaining = assert_records(_family(next_sites)["groups"])[0]
        assert len(assert_records(remaining["sites"])) == 2
        with pytest.raises(ToolError, match="invalid-request"):
            await server.call_tool(tool, {"overlap_cursor": family["next_cursor"]})
        with pytest.raises(ToolError, match="valid string"):
            await request(42)

    try:
        asyncio.run(exercise())
    finally:
        close_sdk_server(server)
