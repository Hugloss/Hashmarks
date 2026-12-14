"""Preview wider overlap pages without changing their source authority."""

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


def _settings(root: Path, *, files: int = 2, groups: int = 54) -> None:
    source = "".join(f"OPTION_{n:02d} = {n}\n" for n in range(groups))
    for n in range(files):
        _write(root, f"src/settings_{n}.py", source)


def _family(packet: dict[str, object]) -> dict[str, object]:
    return assert_object(assert_object(packet["overlap"])["python_defaults"])


def _cursor(packet: dict[str, object]) -> str:
    overlap = assert_object(packet["overlap"])
    return assert_text(overlap["cursor_prefix"]) + assert_text(
        _family(packet)["next_cursor"]
    )


def _group_pages(cm: object, preview: str | None) -> list[dict[str, object]]:
    # CodeMap's supported public observer is exercised through its composition root.
    from hashmarks.codemap import CodeMap

    assert isinstance(cm, CodeMap)
    packets = []
    cursor = None
    while True:
        packet = cm.structure.navigation_profile(
            path="src", overlap=True, overlap_preview=preview, overlap_cursor=cursor
        )
        packets.append(packet)
        family = _family(packet)
        if "next_cursor" not in family:
            break
        cursor = _cursor(packet)
    return packets


def _keys(pages: list[dict[str, object]]) -> list[str]:
    return [
        assert_text(group["key"])
        for page in pages
        for group in assert_records(_family(page)["groups"])
    ]


def test_wide_preview_retains_all_groups_with_revision_validated_reuse(
    tmp_path: Path,
) -> None:
    _settings(tmp_path)
    with _codemap(tmp_path) as cm:
        with patch.object(
            navigation_overlap, "_observe_file", wraps=navigation_overlap._observe_file
        ) as observe_file:
            compact_pages = _group_pages(cm, None)
            compact_reads = observe_file.call_count
        with patch.object(
            navigation_overlap, "_observe_file", wraps=navigation_overlap._observe_file
        ) as observe_file:
            wide_pages = _group_pages(cm, "wide")
            wide_reads = observe_file.call_count

    assert len(compact_pages) == 7
    assert len(wide_pages) == 2
    assert compact_reads == 2  # One full group computation; six validated replays
    assert wide_reads == 2  # One computation followed by one validated replay
    expected = [f"option_{n:02d}" for n in range(54)]
    assert _keys(compact_pages) == _keys(wide_pages) == expected
    assert len(assert_records(_family(wide_pages[0])["groups"])) == 32
    assert len(assert_records(_family(wide_pages[1])["groups"])) == 22
    first = compact_pages[0]
    widened = wide_pages[0]
    assert assert_object(first["overlap"])["bounds"] == {
        "files": 256,
        "bytes": 8 * 1024 * 1024,
        "groups_per_family": 8,
        "sites_per_group": 4,
        "python_body_nodes": 512,
    }
    wide_bounds = assert_object(assert_object(widened["overlap"])["bounds"])
    assert wide_bounds["groups_per_family"] == 32
    assert wide_bounds["sites_per_group"] == 8
    assert wide_bounds["preview"] == "wide"
    assert assert_object(widened["bounds"])["overlap_preview"] == "wide"
    assert "overlap_preview" not in assert_object(first["bounds"])
    assert widened["repository_identity"] == first["repository_identity"]
    assert (
        widened["measurement_configuration_identity"]
        != first["measurement_configuration_identity"]
    )
    assert all(
        assert_object(page["overlap"])["negative_evidence_admissible"] is False
        for page in compact_pages + wide_pages
    )


def test_wide_site_preview_and_cursors_preserve_source_and_page_mode(
    tmp_path: Path,
) -> None:
    for n in range(10):
        _write(tmp_path, f"src/settings_{n}.py", "TIMEOUT = 2\n")

    with _codemap(tmp_path) as cm:
        compact = cm.structure.navigation_profile(path="src", overlap=True)
        wide = cm.structure.navigation_profile(
            path="src", overlap=True, overlap_preview="wide"
        )
        compact_group = assert_records(_family(compact)["groups"])[0]
        wide_group = assert_records(_family(wide)["groups"])[0]
        assert len(assert_records(compact_group["sites"])) == 4
        assert len(assert_records(wide_group["sites"])) == 8
        assert wide_group["site_count"] == 10
        assert "next_sites_cursor" in wide_group
        cursor = assert_text(
            assert_object(wide["overlap"])["cursor_prefix"]
        ) + assert_text(wide_group["next_sites_cursor"])
        trailing = cm.structure.navigation_profile(
            path="src", overlap=True, overlap_preview="wide", overlap_cursor=cursor
        )
        final_group = assert_records(_family(trailing)["groups"])[0]
        assert len(assert_records(final_group["sites"])) == 2
        assert "next_sites_cursor" not in final_group
        all_sites = assert_records(wide_group["sites"]) + assert_records(
            final_group["sites"]
        )
        assert len({site["path"] for site in all_sites}) == 10
        assert assert_object(trailing["bounds"])["overlap_continuation"] == {
            "family": "python_defaults",
            "group_offset": 0,
            "site_offset": 8,
        }

        # Even if the source sample remains unchanged, the continuation budget
        # is part of the cursor's evidence identity.
        with pytest.raises(ValueError, match="no longer matches"):
            cm.structure.navigation_profile(
                path="src", overlap=True, overlap_cursor=cursor
            )
        compact_cursor = assert_text(
            assert_object(compact["overlap"])["cursor_prefix"]
        ) + assert_text(compact_group["next_sites_cursor"])
        with pytest.raises(ValueError, match="no longer matches"):
            cm.structure.navigation_profile(
                path="src",
                overlap=True,
                overlap_preview="wide",
                overlap_cursor=compact_cursor,
            )
        # Source drift must still invalidate the cursor with the same preview.
        _write(tmp_path, "src/settings_9.py", "TIMEOUT = 3\n")
        with pytest.raises(ValueError, match="no longer matches"):
            cm.structure.navigation_profile(
                path="src", overlap=True, overlap_preview="wide", overlap_cursor=cursor
            )


@pytest.mark.parametrize("value", ["", "default", "WIDE", 1, True, 2.5, [], {}])
def test_bad_preview_rejected_before_sync_on_python_and_surface(
    tmp_path: Path, value: object
) -> None:
    with _codemap(tmp_path) as cm:
        with patch.object(cm.index, "sync", wraps=cm.index.sync) as sync:
            with pytest.raises(ValueError, match="overlap_preview"):
                cm.structure.navigation_profile(
                    overlap=True, overlap_preview=cast("str", value)
                )
            sync.assert_not_called()

    surface = HashmarksMcpSurface(str(tmp_path), state_dir=str(tmp_path / "state"))
    try:
        with patch.object(
            surface._map.index, "sync", wraps=surface._map.index.sync
        ) as sync:
            with pytest.raises(McpSurfaceError) as error:
                surface.navigation_profile(
                    overlap=True, overlap_preview=cast("str", value)
                )
            assert error.value.reason == "invalid-request"
            sync.assert_not_called()
    finally:
        surface.close()


def test_preview_requires_overlap_before_sync(tmp_path: Path) -> None:
    with _codemap(tmp_path) as cm:
        with patch.object(cm.index, "sync", wraps=cm.index.sync) as sync:
            with pytest.raises(ValueError, match="requires overlap"):
                cm.structure.navigation_profile(overlap_preview="wide")
            sync.assert_not_called()


def test_cli_accepts_wide_preview_and_shows_budgets(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _settings(tmp_path)
    args = ["--workspace", str(tmp_path), "navigation-profile", "--path", "src"]
    assert main([*args, "--overlap", "--overlap-preview", "wide"]) == 0
    packet = json.loads(capsys.readouterr().out)
    assert len(assert_records(_family(packet)["groups"])) == 32
    assert assert_object(packet["bounds"])["overlap_preview"] == "wide"
    assert main([*args, "--overlap", "--overlap-preview", "wide", "--table"]) == 0
    table = capsys.readouterr().out
    assert "Wide preview: 32 groups per family, 8 sites per group" in table
    with pytest.raises(SystemExit, match="requires overlap"):
        main([*args, "--overlap-preview", "wide"])


def test_legacy_table_packet_without_nested_bounds_remains_renderable(
    tmp_path: Path,
) -> None:
    from hashmarks.navigation_table import navigation_table

    _settings(tmp_path, groups=2)
    with _codemap(tmp_path) as cm:
        packet = cm.structure.navigation_profile(path="src", overlap=True)
    overlap = assert_object(packet["overlap"])
    overlap.pop("bounds")
    rendered = navigation_table(packet)
    assert "Overlap in 2 files" in rendered
    assert "Wide preview:" not in rendered


@pytest.mark.host_mcp_sdk
def test_native_mcp_wide_preview_keeps_json_mirror(tmp_path: Path) -> None:
    from mcp.types import CallToolResult, TextContent

    from hashmarks.mcp_sdk_server import close_sdk_server
    from hashmarks.mcp_server import build_server

    _settings(tmp_path, groups=10)
    server = build_server(
        tmp_path, state_dir=tmp_path / "state", tool_names=("navigation_profile",)
    )

    async def exercise() -> None:
        result = await server.call_tool(
            "navigation_profile",
            {"path": "src", "overlap": True, "overlap_preview": "wide"},
        )
        assert isinstance(result, CallToolResult) and not result.is_error
        packet = assert_object(result.structured_content)
        assert assert_object(packet["bounds"])["overlap_preview"] == "wide"
        assert len(assert_records(_family(packet)["groups"])) == 10
        content = result.content[0]
        assert isinstance(content, TextContent)
        assert json.loads(content.text) == packet

    try:
        asyncio.run(exercise())
    finally:
        close_sdk_server(server)
