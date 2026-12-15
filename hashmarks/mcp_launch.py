"""Canonical Hashmarks stdio MCP launch semantics."""

from __future__ import annotations

from pathlib import Path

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
