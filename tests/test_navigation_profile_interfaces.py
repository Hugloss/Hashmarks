"""Coverage and overlap continuation retain CLI, Python and MCP boundaries."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import cast
from unittest.mock import patch

import pytest
from contract_assertions import assert_object, assert_records, assert_text
from test_structural_locality import _codemap, _write

from hashmarks.cli import main
from hashmarks.mcp_surface import HashmarksMcpSurface, McpSurfaceError


def _settings(root: Path) -> None:
    for number in range(6):
        _write(
            root,
            f"config/settings_{number}.py",
            "".join(f"OPTION_{key} = {key}\n" for key in range(10)),
        )


def _family(packet: dict[str, object]) -> dict[str, object]:
    return assert_object(assert_object(packet["overlap"])["python_defaults"])


def _prefix(packet: dict[str, object]) -> str:
    return assert_text(assert_object(packet["overlap"])["cursor_prefix"])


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
    assert (
        main(
            [
                *args,
                "--overlap-cursor",
                _prefix(initial) + assert_text(family["next_cursor"]),
            ]
        )
        == 0
    )
    following = json.loads(capsys.readouterr().out)
    assert following["coverage"] == initial["coverage"]
    assert [group["key"] for group in assert_records(_family(following)["groups"])] == [
        "option_8",
        "option_9",
    ]
    assert (
        main(
            [
                *args,
                "--overlap-cursor",
                _prefix(initial) + assert_text(groups[0]["next_sites_cursor"]),
            ]
        )
        == 0
    )
    sites = assert_records(_family(json.loads(capsys.readouterr().out))["groups"])[0]
    assert len(assert_records(sites["sites"])) == 2
    assert sites["site_count"] == 6
    assert "next_sites_cursor" not in sites
    assert main([*args, "--table"]) == 0
    table = capsys.readouterr().out
    assert "--overlap-cursor" in table
    assert _prefix(initial) in table
    assert assert_text(family["next_cursor"]) in table
    assert assert_text(groups[0]["next_sites_cursor"]) in table
    cursor = _prefix(initial) + assert_text(groups[0]["next_sites_cursor"])
    assert main([*args, "--table", "--overlap-cursor", cursor]) == 0
    continuation = capsys.readouterr().out
    assert "python_defaults" in continuation and "site offset 4" in continuation
    assert "settings_5.py" in continuation and "settings_0.py:" not in continuation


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
        next_group = await request(_prefix(first) + assert_text(family["next_cursor"]))
        assert len(assert_records(_family(next_group)["groups"])) == 2
        assert next_group["coverage"] == first["coverage"]
        group = assert_records(family["groups"])[0]
        next_sites = await request(
            _prefix(first) + assert_text(group["next_sites_cursor"])
        )
        remaining = assert_records(_family(next_sites)["groups"])[0]
        assert len(assert_records(remaining["sites"])) == 2
        with pytest.raises(ToolError, match="invalid-request"):
            await server.call_tool(
                tool,
                {"overlap_cursor": _prefix(first) + assert_text(family["next_cursor"])},
            )
        with pytest.raises(ToolError, match="valid string"):
            await request(42)

    try:
        asyncio.run(exercise())
    finally:
        close_sdk_server(server)


def test_caller_limit_reasons_survive_cli_and_mcp_without_disclosing_paths(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    from hashmarks.evidence_inspection import call_view
    from hashmarks.navigation_table import navigation_table

    _write(tmp_path, "owner.py", "def publish(): pass\n")
    _write(tmp_path, "private.py", "def secret(): publish()\n")
    _write(
        tmp_path,
        ".hashmarks-context.toml",
        '[[rule]]\npattern="private.py"\nvisibility="deny"\n',
    )
    target = "owner.py::publish"
    args = ["--workspace", str(tmp_path), "navigation-profile", target]
    assert main(args) == 0
    packet = json.loads(capsys.readouterr().out)
    assert main([*args, "--table"]) == 0
    text = capsys.readouterr().out
    assert "limited: refs (source-unavailable)" in text
    assert text.strip() == navigation_table(packet)
    surface = HashmarksMcpSurface(str(tmp_path), state_dir=str(tmp_path / "mcp-state"))
    try:
        mirrored = surface.navigation_profile(targets=[target])
    finally:
        surface.close()
    with _codemap(tmp_path) as cm:
        view = call_view(cm.structure.locality(target, max_depth=1))
    key = "caller_reference_incomplete_reasons"
    for item in (packet, mirrored):
        (row,) = assert_records(item["targets"])
        coverage = assert_object(row["coverage"])
        assert coverage[key] == view[key] == ["source-unavailable"]
        assert coverage["caller_reference_bound_complete"] is False
        assert item["negative_evidence_admissible"] is False
    assert "private.py" not in json.dumps([packet, mirrored, view])
    # Old packets keep a generic marker without inventing a cause.
    del packet["targets"][0]["coverage"][key]
    assert "[limited: refs]" in navigation_table(packet)
    packet["targets"][0]["coverage"][key] = ["untrusted\n\x1b"]
    assert "untrusted\\n\\u001b" in navigation_table(packet)


def test_table_rejects_caller_locations_before_indexing(tmp_path: Path) -> None:
    with (
        patch("hashmarks.repository_cli._call_codemap") as read,
        pytest.raises(SystemExit, match="--callers cannot be combined with --table"),
    ):
        main(
            ["--workspace", str(tmp_path), "navigation-profile", "--callers", "--table"]
        )
    read.assert_not_called()
    with (
        patch("hashmarks.repository_cli._call_codemap") as read,
        pytest.raises(SystemExit, match="caller-brief cannot be combined with --table"),
    ):
        main(
            [
                "--workspace",
                str(tmp_path),
                "navigation-profile",
                "--result-mode",
                "caller-brief",
                "--table",
            ]
        )
    read.assert_not_called()


@pytest.mark.host_mcp_sdk
def test_caller_locations_keep_order_and_cli_sdk_json_mirrors(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    from mcp.server.mcpserver.exceptions import ToolError
    from mcp.types import CallToolResult, TextContent

    from hashmarks.mcp_sdk_server import close_sdk_server
    from hashmarks.mcp_server import build_server
    from hashmarks.navigation_target_projection import navigation_target_evidence

    workspace = tmp_path / "repo"
    state = tmp_path / "state"
    _write(workspace, "lib.py", "def price(): pass\ndef tax(): pass\n")
    _write(workspace, "a.py", "from lib import price\nprice()\nprice()\n")
    targets = ["lib.py::tax", "lib.py::price"]
    args = ["--workspace", str(workspace), "--state-dir", str(state)]
    assert main([*args, "navigation-profile", *targets, "--callers"]) == 0
    packet = json.loads(capsys.readouterr().out)
    assert (
        main([*args, "navigation-profile", *targets, "--result-mode", "caller-brief"])
        == 0
    )
    brief = json.loads(capsys.readouterr().out)
    assert brief["profile_evidence_identity"] == packet["evidence_identity"]
    first, second = navigation_target_evidence(packet, targets=targets).targets
    assert assert_object(first["exact_callers"])["shown"] == []
    (row,) = assert_records(assert_object(second["exact_callers"])["shown"])
    assert row["path"] == "a.py" and row["observed_call_lines"] == [2, 3]
    tool = "navigation_profile"
    server = build_server(workspace, state_dir=state, tool_names=(tool,))

    async def exercise() -> None:
        result = await server.call_tool(tool, {"targets": targets, "callers": True})
        assert isinstance(result, CallToolResult) and not result.is_error
        assert result.structured_content == packet
        content = result.content[0]
        assert isinstance(content, TextContent) and json.loads(content.text) == packet
        compact = await server.call_tool(
            tool, {"targets": targets, "result_mode": "caller-brief"}
        )
        assert isinstance(compact, CallToolResult) and not compact.is_error
        assert compact.structured_content == brief
        text = compact.content[0]
        assert isinstance(text, TextContent) and json.loads(text.text) == brief
        for invalid in (1, "true", None):
            with pytest.raises(ToolError):
                await server.call_tool(tool, {"targets": targets, "callers": invalid})

    try:
        asyncio.run(exercise())
    finally:
        close_sdk_server(server)


@pytest.mark.host_mcp_sdk
def test_unavailable_caller_target_gives_a_safe_actionable_error(
    tmp_path: Path,
) -> None:
    from mcp.server.mcpserver.exceptions import ToolError

    from hashmarks.mcp_sdk_server import close_sdk_server
    from hashmarks.mcp_server import build_server

    root = tmp_path / "repo"
    _write(root, "lib.py", "def price(): pass\n")
    _write(root, "private.py", "def secret(): pass\n")
    _write(
        root,
        ".hashmarks-context.toml",
        '[[rule]]\npattern="private.py"\nvisibility="deny"\n',
    )
    tools = ("navigation_profile", "structural_locality")
    server = build_server(root, state_dir=tmp_path / "state", tool_names=tools)

    async def exercise() -> None:
        for target in ("lib.py::missing", "private.py::secret"):
            for mode in (
                "dependents",
                "dependents-context",
                "member",
                "member-brief",
                "default",
            ):
                with pytest.raises(ToolError, match="invalid-request") as exc:
                    await server.call_tool(
                        tools[1], {"target": target, "result_mode": mode}
                    )
                assert "path::qualname" in str(exc.value)
                assert target.split("::")[0] not in str(exc.value)
            with pytest.raises(ToolError, match="invalid-request") as exc:
                await server.call_tool(tools[0], {"targets": [target], "callers": True})
            assert "path::qualname" in str(exc.value)
            assert target.split("::")[0] not in str(exc.value)

    try:
        asyncio.run(exercise())
    finally:
        close_sdk_server(server)
