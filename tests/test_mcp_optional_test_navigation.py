"""An explicit projected tool mirrors the existing navigation owner, not a new graph."""

from __future__ import annotations

import asyncio
import copy
import json
import sys
from pathlib import Path
from typing import Any, TextIO

import pytest
from contract_assertions import assert_object

from hashmarks.cli import main
from hashmarks.mcp_contract import (
    MCP_OPTIONAL_PROJECTION_SCHEMA,
    MCP_PROJECTION_SCHEMA,
    MCP_READ_ONLY_ANNOTATIONS,
    MCP_TOOL_NAMES,
    mcp_projection_summary,
    normalize_mcp_tool_names,
    qualify_optional_mcp_tool,
    tool_model_observation,
)
from hashmarks.mcp_launch import current_contract_summary, mcp_server_args
from hashmarks.mcp_readiness import mcp_readiness
from hashmarks.mcp_sdk_server import close_sdk_server
from hashmarks.mcp_surface import HashmarksMcpSurface, McpSurfaceError
from hashmarks.operation_contract import operation_schema


def _repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    files = {
        "owner.py": "def owner(): return 1\n",
        " owner.py": "def space_owner(): return 3\n",
        "bridge.py": "from owner import owner\n",
        "tests/test_direct.py": "from owner import owner\n",
        "tests/test_indirect.py": "from bridge import owner\n",
        "tests/test_dynamic.py": "from importlib import import_module\nimport_module('owner')\n",
        "other/owner.py": "def owner(): return 2\n",
        "owner.ts": "export function owner_ts() {}\n",
        "owner.js": "export function owner_ts() {}\n",
        "tests/a.test.ts": "import { owner_ts } from '../owner';\n",
        "tests/z.test.ts": "import { owner_ts } from '../owner.ts';\n",
        "private/hidden.py": "def hidden(): return 9\n",
        "tests/private/test_hidden.py": "from owner import owner\n",
        ".hashmarks-context.toml": (
            '[[rule]]\npattern="private/**"\nvisibility="deny"\n'
            '[[rule]]\npattern="tests/private/**"\nvisibility="deny"\n'
        ),
    }
    for name, body in files.items():
        path = repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body, encoding="utf-8")
    return repo


def test_optional_selection_keeps_default_and_legacy_projection_identity() -> None:
    source: dict[str, object] = {"contract_identity": "sha256:" + "a" * 64}
    assert len(MCP_TOOL_NAMES) == 15 and "tests" not in MCP_TOOL_NAMES
    assert normalize_mcp_tool_names(None) == MCP_TOOL_NAMES
    legacy = mcp_projection_summary(source, ["find"])
    selected = mcp_projection_summary(source, ["tests", "find"])
    assert legacy["schema"] == MCP_PROJECTION_SCHEMA
    assert "optional_tool_contracts" not in legacy
    assert selected["schema"] == MCP_OPTIONAL_PROJECTION_SCHEMA
    assert selected == mcp_projection_summary(source, ["find", "tests"])
    assert selected["tools"] == ["find", "tests"]
    assert selected["projection_identity"] != legacy["projection_identity"]
    assert "before editing" in str(selected["instructions"])
    assert "by the explicit selection" in str(selected["instructions"])
    assert mcp_server_args(".", tool_names=["tests", "find"]) == (
        "--workspace",
        ".",
        "mcp",
        "--tool",
        "find",
        "--tool",
        "tests",
    )
    with pytest.raises(ValueError, match="duplicate"):
        normalize_mcp_tool_names(["tests", "tests"])
    with pytest.raises(ValueError, match="unknown"):
        normalize_mcp_tool_names(["tests", "other-tool"])


@pytest.mark.parametrize(
    "kwargs",
    [
        {"limit": 0},
        {"limit": 51},
        {"limit": True},
        {"limit": 1.1},
        {"max_depth": 0},
        {"max_depth": 13},
        {"max_depth": True},
        {"result_mode": "unknown"},
        {"result_mode": "default", "limit": 1},
    ],
)
def test_surface_rejects_invalid_bounds_before_repository_read(
    tmp_path: Path, kwargs: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    surface = HashmarksMcpSurface(
        str(_repo(tmp_path)), state_dir=str(tmp_path / "state")
    )
    try:

        def no_read(_operation: object) -> object:
            raise AssertionError("invalid request must not observe repository")

        monkeypatch.setattr(surface, "_read", no_read)
        with pytest.raises(McpSurfaceError):
            surface.tests("owner", **kwargs)
    finally:
        surface.close()


def _assert_optional_tool_model(tool: object) -> None:
    raw = tool_model_observation(tool)
    qualified = qualify_optional_mcp_tool(raw)
    assert qualified["response_modes"] == {
        mode: operation_schema("tests", mode) for mode in ("default", "navigation")
    }
    # Reject a changed schema/default even if the name and annotation remain valid.
    for field, drift in (
        ("max_depth", {"default": 11}),
        ("limit", {"default": 12}),
        ("result_mode", {"default": "default"}),
        ("query", {"enum": ["only-this-member"]}),
        ("query", {"maxLength": 1}),
        ("limit", {"maximum": 1}),
        ("presentation", {"type": "boolean"}),
        ("max_depth", {"minimum": True}),
        ("query", {"description": "foreign"}),
    ):
        invalid = copy.deepcopy(raw)
        props = assert_object(assert_object(invalid["input_schema"])["properties"])
        assert_object(props[field]).update(drift)
        with pytest.raises(ValueError):
            qualify_optional_mcp_tool(invalid)
    invalid = copy.deepcopy(raw)
    properties = assert_object(assert_object(invalid["input_schema"])["properties"])
    properties["title"] = {
        "type": "string"
    }  # a real extra property, not a schema title
    with pytest.raises(ValueError):
        qualify_optional_mcp_tool(invalid)
    invalid = copy.deepcopy(raw)
    assert_object(invalid["output_schema"])["additionalProperties"] = False
    with pytest.raises(ValueError):
        qualify_optional_mcp_tool(invalid)
    for drift in ({"readOnlyHint": 1}, {"foreignHint": True}):
        invalid = copy.deepcopy(raw)
        invalid["annotations"] = {**MCP_READ_ONLY_ANNOTATIONS, **drift}
        with pytest.raises(ValueError):
            qualify_optional_mcp_tool(invalid)


def _assert_default_catalog_unchanged(repo: Path, state: Path) -> None:
    from hashmarks.mcp_server import build_server

    default_server = build_server(repo, state_dir=state)
    try:
        assert [tool.name for tool in asyncio.run(default_server.list_tools())] == list(
            MCP_TOOL_NAMES
        )
    finally:
        close_sdk_server(default_server)


def _assert_qualified_native_controls(controls: dict) -> None:
    assert controls[(" owner.py", ())]["roots"] == [" owner.py"]
    owner_controls = controls[("owner.py", ())]
    assert "tests/private/test_hidden.py" not in json.dumps(owner_controls)
    assert owner_controls["negative_evidence_admissible"] is False
    rows = controls[("owner.ts", ())]["tests"]
    assert [(row["path"], row["import_distance"]) for row in rows] == [
        ("tests/z.test.ts", 1),
        ("tests/a.test.ts", None),
    ]


@pytest.mark.host_mcp_sdk
def test_optional_native_sdk_parity_and_bounds(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    pytest.importorskip("mcp")
    from mcp.server.mcpserver.exceptions import ToolError
    from mcp.types import CallToolResult, TextContent

    from hashmarks.mcp_server import build_server

    repo, state = _repo(tmp_path), tmp_path / "state"
    args = ["--workspace", str(repo), "--state-dir", str(state), "tests"]
    controls = {}
    for query, options in (
        ("owner.py", {"max_depth": 2, "limit": 1}),
        ("owner.py", {"max_depth": 2, "result_mode": "default"}),
        ("owner.py", {}),
        (" owner.py", {}),
        ("owner", {"max_depth": 2, "limit": 12}),
        ("owner.ts", {}),
        ("tests/test_direct.py", {}),
    ):
        flags = [
            part
            for key, value in options.items()
            for part in ("--" + key.replace("_", "-"), str(value))
        ]
        assert main([*args, query, *flags]) == 0
        controls[(query, tuple(options.items()))] = json.loads(capsys.readouterr().out)
    _assert_qualified_native_controls(controls)

    server = build_server(repo, state_dir=state, tool_names=("tests",))

    async def exercise() -> None:
        (tool,) = await server.list_tools()
        assert tool.name == "tests"
        _assert_optional_tool_model(tool)
        for (query, items), expected in controls.items():
            result = await server.call_tool("tests", {"query": query, **dict(items)})
            assert isinstance(result, CallToolResult) and not result.is_error
            assert result.structured_content == expected
            text = result.content[0]
            assert isinstance(text, TextContent)
            assert json.loads(text.text) == expected
        for invalid_args in (
            {"limit": 0},
            {"limit": 51},
            {"limit": True},
            {"max_depth": True},
            {"max_depth": 13},
            {"result_mode": "default", "limit": 1},
        ):
            # Direct SDK dispatch raises ToolError; stdio converts this into isError.
            with pytest.raises(ToolError):
                await server.call_tool("tests", {"query": "owner.py", **invalid_args})
        with pytest.raises(ToolError, match="query must not be blank"):
            await server.call_tool("tests", {"query": "  "})
        with pytest.raises(ToolError, match="path or symbol not found"):
            await server.call_tool("tests", {"query": "missing_symbol"})
        with pytest.raises(ToolError, match="repository evidence denied"):
            await server.call_tool("tests", {"query": "private/hidden.py"})

    try:
        asyncio.run(exercise())
    finally:
        close_sdk_server(server)

    _assert_default_catalog_unchanged(repo, state)


@pytest.mark.host_mcp_sdk
def test_optional_readiness_qualifies_actual_projected_catalog(tmp_path: Path) -> None:
    pytest.importorskip("mcp")
    repo, state = _repo(tmp_path), tmp_path / "state"
    canonical = current_contract_summary(str(repo), state_dir=str(state))
    result = mcp_readiness(repo, state_dir=state, tool_names=["tests", "find"])
    assert result["ready"] is True
    assert result["authority"] == "diagnostic-only"
    assert result["contract_identity"] == canonical["contract_identity"]
    assert result["tools"] == list(MCP_TOOL_NAMES)
    projection = assert_object(result["projection"])
    assert projection["schema"] == MCP_OPTIONAL_PROJECTION_SCHEMA
    assert projection["observed_tools"] == ["find", "tests"]
    assert (
        projection["projection_identity"]
        == mcp_projection_summary(canonical, ["find", "tests"])["projection_identity"]
    )


@pytest.mark.host_mcp_sdk
def test_optional_native_stdio_projection_and_error(
    tmp_path: Path, mcp_errlog: TextIO, capsys: pytest.CaptureFixture[str]
) -> None:
    pytest.importorskip("mcp")
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    from hashmarks.mcp_contract import mcp_projection_instructions

    repo, state = _repo(tmp_path), tmp_path / "state"
    args = ["--workspace", str(repo), "--state-dir", str(state), "tests"]
    assert main([*args, "owner.py", "--max-depth", "2", "--limit", "1"]) == 0
    expected = json.loads(capsys.readouterr().out)
    selected = ("tests", "find")

    async def exercise() -> None:
        params = StdioServerParameters(
            command=sys.executable,
            args=[
                "-m",
                "hashmarks.cli",
                *mcp_server_args(repo, state_dir=state, tool_names=selected),
            ],
        )
        async with stdio_client(params, errlog=mcp_errlog) as (read, write):
            async with ClientSession(read, write) as session:
                initialized = await session.initialize()
                assert initialized.instructions == mcp_projection_instructions(selected)
                tools = (await session.list_tools()).tools
                assert [tool.name for tool in tools] == ["find", "tests"]
                _assert_optional_tool_model(tools[1])
                packet = await session.call_tool(
                    "tests", {"query": "owner.py", "max_depth": 2, "limit": 1}
                )
                assert not packet.is_error and packet.structured_content == expected
                failure = await session.call_tool(
                    "tests", {"query": "owner.py", "result_mode": "default", "limit": 1}
                )
                assert failure.is_error and not failure.structured_content

    asyncio.run(exercise())
