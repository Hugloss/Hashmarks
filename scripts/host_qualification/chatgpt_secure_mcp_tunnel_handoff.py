from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
import shlex
import subprocess
import sys
from copy import deepcopy
from pathlib import Path
from typing import Any

from hashmarks._command_output import log_command_output
from hashmarks.mcp_contract import (
    MCP_OPTIONAL_TOOL_NAMES,
    MCP_TOOL_NAMES,
    _projection_selection,
    contract_summary,
    mcp_projection_summary,
    mcp_query_surface_description,
    qualify_mcp_observation,
    qualify_optional_mcp_tool,
)
from hashmarks.mcp_launch import installed_mcp_command

SCRIPTS_DIR = Path(__file__).resolve().parent.parent
REPOSITORY_ROOT = SCRIPTS_DIR.parent
if str(REPOSITORY_ROOT) not in sys.path:
    sys.path.insert(0, str(REPOSITORY_ROOT))
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from scripts.mcp_host_gate_common import (  # noqa: E402 - standalone script path setup
    HostGateError,
    completed_at,
    run,
    sha256,
    venv_executable,
)

logger = logging.getLogger(__name__)

EXPECTED_TOOLS = MCP_TOOL_NAMES


def _command_text(argv: list[str]) -> str:
    if os.name == "nt":
        return subprocess.list2cmdline(argv)
    return shlex.join(argv)


def _source_binding(
    executable: Path,
    source_root: Path | None,
    *,
    workspace: Path,
) -> dict[str, str] | None:
    if source_root is None:
        return None
    python = venv_executable(executable.parent.parent, "python")
    if not python.is_file():
        raise HostGateError(
            "source-root binding requires a Hashmarks virtual-environment executable "
            "with an adjacent Python interpreter"
        )
    code = (
        "from pathlib import Path; import hashmarks; "
        "print(Path(hashmarks.__file__).resolve().parents[1])"
    )
    imported_root = Path(
        run([str(python), "-I", "-c", code], cwd=workspace).stdout.strip()
    ).resolve()
    source_root = source_root.resolve()
    if imported_root != source_root:
        raise HostGateError(
            "Hashmarks executable imports a different source root: "
            f"expected {source_root}, got {imported_root}"
        )
    from hashmarks.test_shards import repository_content_identity

    excluded = (source_root / "dist",)
    before = repository_content_identity(
        source_root,
        excluded_paths=excluded,
    )
    after = repository_content_identity(
        source_root,
        excluded_paths=excluded,
    )
    if before != after:
        raise HostGateError(
            "Hashmarks source changed during handoff identity observation"
        )
    return {
        "root": str(source_root),
        "repository_content_identity": before,
    }


def _implementation_identity(
    executable: Path,
    source_root: Path | None,
    *,
    workspace: Path,
) -> dict[str, object]:
    try:
        before_sha256 = sha256(executable)
        version = run([str(executable), "--version"], cwd=workspace).stdout.strip()
        source = _source_binding(
            executable,
            source_root,
            workspace=workspace,
        )
        after_sha256 = sha256(executable)
    except OSError as exc:
        raise HostGateError(
            f"Hashmarks implementation identity became unreadable: {exc}"
        ) from exc
    if before_sha256 != after_sha256:
        raise HostGateError(
            "Hashmarks executable changed during handoff identity observation"
        )
    if not version.startswith("hashmarks version "):
        raise HostGateError(f"unexpected Hashmarks version output: {version!r}")
    return {
        "executable": str(executable),
        "executable_sha256": before_sha256,
        "version": version,
        "source": source,
    }


def _json_model(value: object | None) -> object | None:
    if value is None:
        return None
    model_dump = getattr(value, "model_dump", None)
    if callable(model_dump):
        return model_dump(mode="json", by_alias=True)
    return value


async def _observe_mcp(
    executable: Path,
    workspace: Path,
    state_dir: Path | None,
    *,
    tool_names: tuple[str, ...] | list[str] | None = None,
    query_surfaces: tuple[str, ...] | list[str] | None = None,
) -> dict[str, Any]:
    try:
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client
    except ImportError as exc:
        raise HostGateError(
            "ChatGPT tunnel handoff requires the MCP extra: uv sync --frozen --extra mcp"
        ) from exc

    command = list(
        installed_mcp_command(
            executable,
            workspace,
            state_dir=state_dir,
            tool_names=tool_names,
            query_surfaces=query_surfaces,
        )
    )
    # Preserve the selected cache boundary even when the SDK filters the
    # parent environment. Do not copy credentials or unrelated variables.
    cache_environment = {
        key: os.environ[key]
        for key in ("XDG_CACHE_HOME", "LOCALAPPDATA", "HASHMARKS_DISABLE_AUTO_PRUNE")
        if key in os.environ
    }
    params = StdioServerParameters(
        command=command[0], args=command[1:], env=cache_environment
    )
    try:
        # The SDK default binds stderr when imported, which can retain an
        # earlier capture stream without a live subprocess file descriptor.
        async with stdio_client(params, errlog=sys.stderr) as (read, write):
            async with ClientSession(read, write) as session:
                initialized = await session.initialize()
                tools = await session.list_tools()
    except Exception as exc:
        raise HostGateError(
            f"Hashmarks stdio MCP command could not initialize: {exc}"
        ) from exc

    catalog = []
    for tool in tools.tools:
        catalog.append(
            {
                "name": tool.name,
                "description": tool.description,
                "input_schema": tool.input_schema,
                "output_schema": tool.output_schema,
                "annotations": _json_model(tool.annotations),
            }
        )
    return {
        "protocol_version": str(initialized.protocol_version),
        "server": {
            "name": initialized.server_info.name,
            "version": initialized.server_info.version,
            "instructions": initialized.instructions,
        },
        "tools": catalog,
    }


def _validate_observation(observation: dict[str, Any]) -> dict[str, object]:
    try:
        return qualify_mcp_observation(observation)
    except ValueError as exc:
        raise HostGateError(str(exc)) from exc


def _validate_query_projection(
    canonical: dict[str, Any], projected: dict[str, Any], surfaces: tuple[str, ...]
) -> None:
    """Compare all native fields except the explicitly admitted query selector."""
    expected = deepcopy(canonical)
    observed = deepcopy(projected)
    if observed.get("description") != mcp_query_surface_description(surfaces):
        raise HostGateError(
            "Hashmarks MCP projected query description differs from selection"
        )
    observed["description"] = expected["description"]
    try:
        full_selector = expected["input_schema"]["properties"]["surface_name"]
        selected_selector = observed["input_schema"]["properties"]["surface_name"]
    except (KeyError, TypeError) as exc:
        raise HostGateError(
            "Hashmarks MCP projected query selector is unavailable"
        ) from exc
    if not isinstance(selected_selector, dict):
        raise HostGateError("Hashmarks MCP projected query selector is unavailable")
    if len(surfaces) == 1:
        valid = (
            selected_selector.pop("const", None) == surfaces[0]
            and "enum" not in selected_selector
        )
    else:
        valid = (
            selected_selector.pop("enum", None) == list(surfaces)
            and "const" not in selected_selector
        )
    if not valid:
        raise HostGateError(
            "Hashmarks MCP projected query selector differs from selection"
        )
    full_selector.pop("enum")
    if observed != expected:
        raise HostGateError(
            "Hashmarks MCP projected query catalog differs from canonical observation"
        )


def _projected_rows(
    canonical: dict[str, Any],
    projected: dict[str, Any],
    projection: dict[str, object],
    selected: tuple[str, ...],
) -> list[dict[str, Any]]:
    """Qualify identity and exact inventory before comparing any tool rows."""
    expected_server = {
        **canonical["server"],
        "instructions": projection["instructions"],
    }
    if (
        projected.get("server") != expected_server
        or projected.get("protocol_version") != canonical["protocol_version"]
    ):
        raise HostGateError(
            "Hashmarks MCP projected server identity or instructions differ from selection"
        )
    tools = projected.get("tools")
    if not isinstance(tools, list) or not all(isinstance(row, dict) for row in tools):
        raise HostGateError("Hashmarks MCP projected tool catalog is unavailable")
    if tuple(row.get("name") for row in tools) != selected:
        raise HostGateError(
            "Hashmarks MCP projected tool catalog differs from selection"
        )
    return tools


def _optional_reference_rows(
    canonical: dict[str, Any],
    summary: dict[str, object],
    selected: tuple[str, ...],
    observation: dict[str, Any] | None,
) -> dict[str, dict[str, Any]]:
    optional = tuple(name for name in selected if name in MCP_OPTIONAL_TOOL_NAMES)
    if not optional and observation is None:
        return {}
    if not optional or not isinstance(observation, dict):
        raise HostGateError(
            "Hashmarks MCP optional tool projection requires an independent optional-only observation"
        )
    projection = mcp_projection_summary(summary, optional)
    rows = _projected_rows(canonical, observation, projection, optional)
    for row in rows:
        try:
            qualify_optional_mcp_tool(row)
        except ValueError as exc:
            raise HostGateError(
                f"Hashmarks MCP projected optional catalog: {exc}"
            ) from exc
    return {row["name"]: row for row in rows}


def _validate_projected_observation(  # noqa: PLR0913 - explicit independent catalog references
    canonical: dict[str, Any],
    projected: dict[str, Any],
    summary: dict[str, object],
    *,
    tool_names: tuple[str, ...] | list[str] | None,
    query_surfaces: tuple[str, ...] | list[str] | None,
    optional_observation: dict[str, Any] | None = None,
) -> dict[str, object]:
    selected, surfaces = _projection_selection(tool_names, query_surfaces)
    projection = mcp_projection_summary(
        summary, selected, query_surfaces=query_surfaces
    )
    tools = _projected_rows(canonical, projected, projection, selected)
    optional_tools = _optional_reference_rows(
        canonical, summary, selected, optional_observation
    )
    canonical_tools = {row["name"]: row for row in canonical["tools"]}
    canonical_tools.update(optional_tools)
    for row in tools:
        expected = canonical_tools[row["name"]]
        if (
            row["name"] == "repository_intelligence_query"
            and query_surfaces is not None
        ):
            _validate_query_projection(expected, row, surfaces)
        elif row != expected:
            raise HostGateError(
                f"Hashmarks MCP projected catalog differs from canonical observation: {row['name']}"
            )
    return projection


def build_handoff(  # noqa: PLR0913 - explicit handoff and projection authority
    *,
    executable: Path,
    workspace: Path,
    state_dir: Path | None,
    implementation: dict[str, object],
    observation: dict[str, Any],
    projected_observation: dict[str, Any] | None = None,
    optional_observation: dict[str, Any] | None = None,
    tool_names: tuple[str, ...] | list[str] | None = None,
    query_surfaces: tuple[str, ...] | list[str] | None = None,
) -> dict[str, Any]:
    contract = _validate_observation(observation)
    summary = contract_summary(contract)
    selection_requested = tool_names is not None or query_surfaces is not None
    if selection_requested != (projected_observation is not None):
        raise HostGateError(
            "Hashmarks MCP projection requires an independent projected observation"
        )
    if optional_observation is not None and projected_observation is None:
        raise HostGateError(
            "Hashmarks MCP optional observation requires an explicit projection"
        )
    projection = None
    if projected_observation is not None:
        projection = _validate_projected_observation(
            observation,
            projected_observation,
            summary,
            tool_names=tool_names,
            query_surfaces=query_surfaces,
            optional_observation=optional_observation,
        )
    command = list(
        installed_mcp_command(
            executable,
            workspace,
            state_dir=state_dir,
            tool_names=tool_names,
            query_surfaces=query_surfaces,
        )
    )
    version = implementation.get("version")
    if not isinstance(version, str) or not version.startswith("hashmarks version "):
        raise HostGateError("qualified Hashmarks implementation version is unavailable")
    expected_server_version = version.removeprefix("hashmarks version ")
    server = observation.get("server")
    server_version = server.get("version") if isinstance(server, dict) else None
    if server_version != expected_server_version:
        raise HostGateError(
            "Hashmarks CLI/MCP version authority differs: "
            f"cli={expected_server_version!r} mcp={server_version!r}"
        )
    return {
        "schema": (
            "hashmarks.chatgpt-secure-mcp-tunnel-handoff.v2"
            if optional_observation is not None
            else "hashmarks.chatgpt-secure-mcp-tunnel-handoff.v1"
        ),
        "status": "READY",
        "completed_at": completed_at(),
        "authority": {
            "hashmarks_transport": "stdio",
            "remote_transport_owner": "openai-secure-mcp-tunnel",
            "chatgpt_configuration_owner": "external",
            "credentials_owner": "external",
        },
        "workspace": str(workspace),
        "state_dir": None if state_dir is None else str(state_dir),
        "source": implementation.get("source"),
        "hashmarks": {
            "executable": implementation.get("executable"),
            "executable_sha256": implementation.get("executable_sha256"),
            "version": version,
        },
        "mcp_command_argv": command,
        "mcp_command": _command_text(command),
        "mcp_contract": summary,
        "mcp": observation if projected_observation is None else projected_observation,
        **(
            {"mcp_projection": projection, "canonical_mcp": observation}
            if projection is not None
            else {}
        ),
        **(
            {"optional_mcp": optional_observation}
            if optional_observation is not None
            else {}
        ),
    }


async def qualify_handoff(  # noqa: PLR0913 - explicit launch and selection authority
    *,
    executable: Path,
    workspace: Path,
    state_dir: Path | None,
    source_root: Path | None,
    tool_names: tuple[str, ...] | list[str] | None = None,
    query_surfaces: tuple[str, ...] | list[str] | None = None,
) -> dict[str, Any]:
    # Fail before launching anything for invalid or empty explicit selections.
    try:
        selected, surfaces = _projection_selection(tool_names, query_surfaces)
    except ValueError as exc:
        raise HostGateError(str(exc)) from exc
    tool_names = None if tool_names is None else selected
    query_surfaces = None if query_surfaces is None else surfaces
    before = _implementation_identity(
        executable,
        source_root,
        workspace=workspace,
    )
    observation = await _observe_mcp(executable, workspace, state_dir)
    optional = tuple(name for name in selected if name in MCP_OPTIONAL_TOOL_NAMES)
    # The default catalog intentionally has no optional tool rows. Observe an
    # independent optional-only installed catalog under the same implementation
    # identity so mixed-projection validation can still compare exact rows.
    optional_observation = (
        await _observe_mcp(executable, workspace, state_dir, tool_names=optional)
        if optional
        else None
    )
    projected_observation = (
        await _observe_mcp(
            executable,
            workspace,
            state_dir,
            tool_names=tool_names,
            query_surfaces=query_surfaces,
        )
        if tool_names is not None or query_surfaces is not None
        else None
    )
    after = _implementation_identity(
        executable,
        source_root,
        workspace=workspace,
    )
    if before != after:
        raise HostGateError(
            "Hashmarks implementation changed while MCP handoff was being qualified"
        )
    return build_handoff(
        executable=executable,
        workspace=workspace,
        state_dir=state_dir,
        implementation=before,
        observation=observation,
        projected_observation=projected_observation,
        optional_observation=optional_observation,
        tool_names=tool_names,
        query_surfaces=query_surfaces,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Qualify one exact local Hashmarks stdio MCP command for handoff to "
            "OpenAI Secure MCP Tunnel without creating or mutating the tunnel."
        )
    )
    parser.add_argument("--hashmarks", required=True)
    parser.add_argument("--workspace", required=True)
    parser.add_argument("--state-dir")
    parser.add_argument(
        "--tool",
        action="append",
        help="repeat to expose only caller-selected MCP tools; omitted keeps the default catalog, tests is explicit opt-in",
    )
    parser.add_argument(
        "--query-surface",
        action="append",
        help="repeat to restrict repository_intelligence_query to selected canonical surfaces",
    )
    parser.add_argument(
        "--source-root",
        help=(
            "optional clean/source-managed Hashmarks root to bind when the executable "
            "is a virtual-environment console script"
        ),
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("dist/chatgpt-secure-mcp-tunnel-handoff.json"),
    )
    args = parser.parse_args(argv)

    executable = Path(args.hashmarks).expanduser().resolve()
    workspace = Path(args.workspace).expanduser().resolve()
    if not executable.is_file():
        raise SystemExit(f"Hashmarks executable does not exist: {executable}")
    if not workspace.is_dir():
        raise SystemExit(f"Hashmarks workspace does not exist: {workspace}")
    state_dir = None
    if args.state_dir is not None:
        state_dir = Path(args.state_dir).expanduser()
        if not state_dir.is_absolute():
            state_dir = workspace / state_dir
        state_dir = state_dir.resolve()
    source_root = (
        None
        if args.source_root is None
        else Path(args.source_root).expanduser().resolve()
    )
    if source_root is not None and not source_root.is_dir():
        raise SystemExit(f"Hashmarks source root does not exist: {source_root}")

    try:
        receipt = asyncio.run(
            qualify_handoff(
                executable=executable,
                workspace=workspace,
                state_dir=state_dir,
                source_root=source_root,
                tool_names=args.tool,
                query_surfaces=args.query_surface,
            )
        )
    except HostGateError as exc:
        raise SystemExit(f"ChatGPT MCP tunnel handoff unavailable: {exc}") from exc

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(receipt, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    log_command_output(logger, str(args.output))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
