"""Canonical Hashmarks stdio MCP launch semantics."""

from __future__ import annotations

import asyncio
from pathlib import Path

from ._version import __version__
from .mcp_contract import contract_from_tool_models, contract_summary

SOURCE_MCP_PREFIX = ("uv", "run", "--frozen", "--no-sync", "hashmarks")


def mcp_server_args(
    workspace: str | Path,
    *,
    state_dir: str | Path | None = None,
    tool_names: tuple[str, ...] | list[str] | None = None,
    query_surfaces: tuple[str, ...] | list[str] | None = None,
) -> tuple[str, ...]:
    args = ["--workspace", str(workspace)]
    if state_dir is not None:
        args.extend(("--state-dir", str(state_dir)))
    args.append("mcp")
    if tool_names is not None or query_surfaces is not None:
        # Empty selectors would omit every flag and expose the full catalog.
        from .mcp_contract import _projection_selection

        selected, surfaces = _projection_selection(tool_names, query_surfaces)
        if tool_names is not None:
            for name in selected:
                args.extend(("--tool", name))
        if query_surfaces is not None:
            for surface in surfaces:
                args.extend(("--query-surface", surface))
    return tuple(args)


def installed_mcp_command(
    executable: str | Path,
    workspace: str | Path,
    *,
    state_dir: str | Path | None = None,
    tool_names: tuple[str, ...] | list[str] | None = None,
    query_surfaces: tuple[str, ...] | list[str] | None = None,
) -> tuple[str, ...]:
    return (
        str(executable),
        *mcp_server_args(
            workspace,
            state_dir=state_dir,
            tool_names=tool_names,
            query_surfaces=query_surfaces,
        ),
    )


def source_mcp_command(
    workspace: str | Path = ".",
    *,
    tool_names: tuple[str, ...] | list[str] | None = None,
    query_surfaces: tuple[str, ...] | list[str] | None = None,
) -> tuple[str, ...]:
    return (
        *SOURCE_MCP_PREFIX,
        *mcp_server_args(
            workspace,
            tool_names=tool_names,
            query_surfaces=query_surfaces,
        ),
    )


async def _current_contract_summary(
    workspace: str,
    *,
    state_dir: str | None = None,
) -> dict[str, object]:
    from .mcp_sdk_server import close_sdk_server
    from .mcp_server import build_server

    server = build_server(workspace, state_dir=state_dir)
    try:
        tools = await server.list_tools()
        return contract_summary(contract_from_tool_models(__version__, tools))
    finally:
        close_sdk_server(server)


def current_contract_summary(
    workspace: str = ".",
    *,
    state_dir: str | None = None,
) -> dict[str, object]:
    """Return the current local MCP contract summary for diagnostics."""

    return asyncio.run(
        _current_contract_summary(
            workspace,
            state_dir=state_dir,
        )
    )
