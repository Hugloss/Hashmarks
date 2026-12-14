"""Explicit file bounds widen one observation, never a continuation's authority."""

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
from hashmarks.codemap import navigation_overlap
from hashmarks.mcp_surface import HashmarksMcpSurface, McpSurfaceError


def _late_pair(root: Path) -> None:
    body = "    total = sum(values)\n    return total\n"
    _write(root, "src/first.py", "def first(values):\n" + body)
    _write(root, "src/middle.py", "MIDDLE = 1\n")
    _write(root, "src/last/last.py", "def last(values):\n" + body)


def _settings(root: Path) -> None:
    source = "".join(f"OPTION_{number} = {number}\n" for number in range(10))
    for path in ("src/first.py", "src/middle.py", "src/last.py"):
        _write(root, path, source)


def _detail(packet: dict[str, object]) -> dict[str, object]:
    return assert_object(packet["overlap"])


def test_explicit_file_bound_compares_early_and_late_files_in_one_observation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _late_pair(tmp_path)
    monkeypatch.setattr(navigation_overlap, "_MAX_FILES", 1)
    with _codemap(tmp_path) as cm:
        default = cm.structure.navigation_profile(path="src", overlap=True)
        larger = cm.structure.navigation_profile(
            path="src", overlap=True, overlap_file_limit=3
        )
    assert _detail(default)["files_observed"] == 1
    assert _detail(default)["more_files"] is True
    assert assert_object(_detail(default)["python_bodies"])["observed_groups"] == 0
    overlap = _detail(larger)
    assert overlap["files_observed"] == 3 and overlap["more_files"] is False
    assert assert_object(overlap["bounds"])["files"] == 3
    assert assert_object(larger["bounds"])["overlap_file_limit"] == 3
    assert larger["targets"] == default["targets"]
    assert larger["repository_identity"] == default["repository_identity"]
    assert (
        larger["measurement_configuration_identity"]
        != default["measurement_configuration_identity"]
    )
    group = assert_records(assert_object(overlap["python_bodies"])["groups"])[0]
    assert {site["path"] for site in assert_records(group["sites"])} == {
        "src/first.py",
        "src/last/last.py",
    }
    assert overlap["negative_evidence_admissible"] is False


@pytest.mark.parametrize("value", [True, False, 0, -1, 4097, 1.5, "3", {}])
def test_invalid_file_bound_never_synchronizes_python_or_mcp(
    tmp_path: Path, value: object
) -> None:
    with _codemap(tmp_path) as cm:
        with patch.object(cm.index, "sync", wraps=cm.index.sync) as sync:
            with pytest.raises(ValueError, match="overlap_file_limit"):
                cm.structure.navigation_profile(
                    overlap=True, overlap_file_limit=cast("int", value)
                )
            sync.assert_not_called()
    surface = HashmarksMcpSurface(str(tmp_path), state_dir=str(tmp_path / "state"))
    try:
        with patch.object(
            surface._map.index, "sync", wraps=surface._map.index.sync
        ) as sync:
            with pytest.raises(McpSurfaceError) as error:
                surface.navigation_profile(
                    overlap=True, overlap_file_limit=cast("int", value)
                )
            assert error.value.reason == "invalid-request"
            sync.assert_not_called()
    finally:
        surface.close()


def test_file_bound_requires_overlap_before_sync(tmp_path: Path) -> None:
    with _codemap(tmp_path) as cm:
        with patch.object(cm.index, "sync", wraps=cm.index.sync) as sync:
            with pytest.raises(ValueError, match="requires overlap"):
                cm.structure.navigation_profile(overlap_file_limit=256)
            sync.assert_not_called()


def test_supported_file_bound_endpoints_preserve_byte_limit(tmp_path: Path) -> None:
    _write(tmp_path, "settings.py", "VALUE = 1\n")
    with _codemap(tmp_path) as cm:
        for value in (1, 4096):
            packet = cm.structure.navigation_profile(
                overlap=True, overlap_file_limit=value
            )
            overlap = _detail(packet)
            assert assert_object(overlap["bounds"])["files"] == value
            assert assert_object(overlap["bounds"])["bytes"] == 8 * 1024 * 1024
            assert overlap["files_observed"] == 1


def test_explicit_targets_keep_detail_when_overlap_file_bound_is_smaller(
    tmp_path: Path,
) -> None:
    _late_pair(tmp_path)
    targets = ["src/first.py::first", "src/last/last.py::last"]
    with _codemap(tmp_path) as cm:
        packet = cm.structure.navigation_profile(
            targets, overlap=True, overlap_file_limit=1
        )
    assert [row["target"] for row in assert_records(packet["targets"])] == targets
    overlap = _detail(packet)
    assert overlap["scope"] == "target-files"
    assert overlap["files_observed"] == 1 and overlap["more_files"] is True
    assert assert_object(overlap["python_bodies"])["observed_groups"] == 0


def test_cursor_keeps_explicit_file_bound_even_when_sample_would_not_change(
    tmp_path: Path,
) -> None:
    _settings(tmp_path)
    with _codemap(tmp_path) as cm:
        first = cm.structure.navigation_profile(
            path="src", overlap=True, overlap_file_limit=3
        )
        overlap = _detail(first)
        family = assert_object(overlap["python_defaults"])
        cursor = assert_text(overlap["cursor_prefix"]) + assert_text(
            family["next_cursor"]
        )
        second = cm.structure.navigation_profile(
            path="src", overlap=True, overlap_file_limit=3, overlap_cursor=cursor
        )
        assert _detail(second)["files_observed"] == 3
        with pytest.raises(ValueError, match="no longer matches"):
            cm.structure.navigation_profile(
                path="src", overlap=True, overlap_file_limit=4, overlap_cursor=cursor
            )
    assert (
        len(assert_records(assert_object(_detail(second)["python_defaults"])["groups"]))
        == 2
    )


def test_cli_transports_file_bound_and_keeps_scope_rejection(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _late_pair(tmp_path)
    args = ["--workspace", str(tmp_path), "navigation-profile", "--path", "src"]
    assert main([*args, "--overlap", "--overlap-file-limit", "3"]) == 0
    packet = json.loads(capsys.readouterr().out)
    assert packet["bounds"]["overlap_file_limit"] == 3
    assert packet["overlap"]["files_observed"] == 3
    with pytest.raises(SystemExit, match="requires overlap"):
        main([*args, "--overlap-file-limit", "3"])


@pytest.mark.host_mcp_sdk
def test_native_mcp_transports_strict_file_bound_and_json_mirror(
    tmp_path: Path,
) -> None:
    from mcp.server.mcpserver.exceptions import ToolError
    from mcp.types import CallToolResult, TextContent

    from hashmarks.mcp_sdk_server import close_sdk_server
    from hashmarks.mcp_server import build_server

    _late_pair(tmp_path)
    server = build_server(
        tmp_path, state_dir=tmp_path / "state", tool_names=("navigation_profile",)
    )

    async def exercise() -> None:
        result = await server.call_tool(
            "navigation_profile",
            {"path": "src", "overlap": True, "overlap_file_limit": 3},
        )
        assert isinstance(result, CallToolResult) and not result.is_error
        packet = assert_object(result.structured_content)
        assert assert_object(packet["bounds"])["overlap_file_limit"] == 3
        assert _detail(packet)["files_observed"] == 3
        content = result.content[0]
        assert isinstance(content, TextContent) and json.loads(content.text) == packet
        for invalid in (True, "3", 1.5, 0, 4097):
            with pytest.raises(ToolError):
                await server.call_tool(
                    "navigation_profile",
                    {"overlap": True, "overlap_file_limit": invalid},
                )

    try:
        asyncio.run(exercise())
    finally:
        close_sdk_server(server)
