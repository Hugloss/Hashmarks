from __future__ import annotations

import asyncio
import importlib.util
import json
import sys
from typing import TYPE_CHECKING

import pytest
from contract_assertions import assert_array, assert_object, assert_records

from hashmarks._version import __version__
from hashmarks.codemap.evidence_packet import TASK_EVIDENCE_DEFAULT_OPTIONS
from hashmarks.codemap.find_engine import FIND_DEFAULT_OPTIONS
from hashmarks.mcp_contract import (
    MCP_SERVER_INSTRUCTIONS,
    MCP_SERVER_NAME,
    MCP_TOOL_NAMES,
    contract_from_tool_models,
    tool_description,
)
from hashmarks.mcp_launch import mcp_server_args
from hashmarks.mcp_sdk_server import close_sdk_server
from hashmarks.operation_contract import (
    operation_default_mode,
    operation_modes,
    operation_schema,
)

if TYPE_CHECKING:
    from pathlib import Path
    from typing import TextIO

    from mcp import ClientSession

pytestmark = pytest.mark.host_mcp_sdk

_MCP_AVAILABLE = importlib.util.find_spec("mcp") is not None
_NATIVE_REASON = "Hashmarks MCP interop requires the optional mcp extra"
_EXPECTED_TOOLS = list(MCP_TOOL_NAMES)


def _text_content(block: object) -> str:
    from mcp.types import TextContent

    assert isinstance(block, TextContent)
    return block.text


def _repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    (repo / "src").mkdir(parents=True)
    (repo / "tests").mkdir()
    (repo / "src" / "feature.py").write_text(
        "def flare041(value: int) -> int:\n    return value + 1\n", encoding="utf-8"
    )
    (repo / "tests" / "test_feature.py").write_text(
        "from src.feature import flare041\n\ndef test_flare041():\n    assert flare041(1) == 2\n",
        encoding="utf-8",
    )
    return repo


def _assert_canonical_result_mode_schemas(
    schemas: dict[str, dict[str, object]],
) -> dict[str, dict[str, object]]:
    dependency = assert_object(
        assert_object(schemas["dependency_codemap"]["properties"])["result_mode"]
    )
    declarations = assert_object(
        assert_object(schemas["repository_declarations"]["properties"])["result_mode"]
    )
    assert dependency["enum"] == list(operation_modes("dependency_codemap"))
    assert dependency["default"] == operation_default_mode("dependency_codemap")
    assert declarations["enum"] == list(operation_modes("repository_declarations"))
    assert declarations["default"] == operation_default_mode("repository_declarations")
    return schemas


def _assert_find_defaults(
    schemas: dict[str, dict[str, object]],
) -> None:
    assert (
        assert_object(assert_object(schemas["find"]["properties"])["limit"])["default"]
        == FIND_DEFAULT_OPTIONS.limit
    )


def _assert_task_evidence_defaults(
    schemas: dict[str, dict[str, object]],
) -> None:
    defaults = TASK_EVIDENCE_DEFAULT_OPTIONS
    task_properties = assert_object(schemas["task_evidence"]["properties"])
    assert assert_object(task_properties["limit"])["default"] == defaults.limit
    assert assert_object(task_properties["per_role"])["default"] == defaults.per_role
    assert (
        assert_object(task_properties["token_budget"])["default"]
        == defaults.token_budget
    )
    assert assert_object(task_properties["result_mode"])["default"] == "initial"
    assert (
        assert_object(
            assert_object(schemas["post_change"]["properties"])["token_budget"]
        )["default"]
        == defaults.token_budget
    )


@pytest.mark.skipif(not _MCP_AVAILABLE, reason=_NATIVE_REASON)
def test_mcp_native_server_catalog_and_structured_call(tmp_path: Path) -> None:
    from mcp.types import CallToolResult

    from hashmarks.mcp_server import build_server

    server = build_server(_repo(tmp_path), state_dir=tmp_path / "state")

    async def exercise() -> None:
        tools = await server.list_tools()
        assert [tool.name for tool in tools] == _EXPECTED_TOOLS
        descriptions = {tool.name: tool.description or "" for tool in tools}
        assert descriptions == {name: tool_description(name) for name in MCP_TOOL_NAMES}
        manifest = contract_from_tool_models(__version__, tools)
        identity = manifest["contract_identity"]
        contract_tools = manifest["tools"]
        assert isinstance(identity, str)
        assert isinstance(contract_tools, list)
        assert manifest["schema"] == "hashmarks.mcp-contract.v1"
        assert identity.startswith("sha256:")
        assert all(isinstance(row, dict) for row in contract_tools)
        assert [
            row["name"] for row in contract_tools if isinstance(row, dict)
        ] == _EXPECTED_TOOLS
        task_description = descriptions["task_evidence"]
        for phrase in (
            "Use first",
            "behavior",
            "implementation path is unknown",
            "owning file/function",
            "source/next-read",
            "relevant tests",
            "freshness",
            "Default initial",
            "result_mode=default",
            "full v5",
        ):
            assert phrase in task_description
        schemas = _assert_canonical_result_mode_schemas(
            {tool.name: tool.input_schema for tool in tools}
        )
        assert schemas["task_evidence"]["required"] == ["task"]
        assert schemas["find"]["required"] == ["query"]
        assert schemas["change_impact"]["required"] == ["task", "changed_paths"]
        _assert_find_defaults(schemas)
        _assert_task_evidence_defaults(schemas)
        for tool in tools:
            assert tool.annotations is not None
            assert tool.annotations.read_only_hint is True
            assert tool.annotations.destructive_hint is False
            assert tool.annotations.idempotent_hint is True
            assert tool.annotations.open_world_hint is False
            assert tool.output_schema is not None

        result = await server.call_tool("repository_context", {})
        assert isinstance(result, CallToolResult) and result.is_error is not True
        assert result.structured_content is not None
        assert result.structured_content["schema"] == "hashmarks.repository-capsule.v1"

    try:
        asyncio.run(exercise())
    finally:
        close_sdk_server(server)


@pytest.mark.skipif(not _MCP_AVAILABLE, reason=_NATIVE_REASON)
def test_mcp_native_server_can_expose_one_explicit_tool_projection(
    tmp_path: Path,
) -> None:
    from hashmarks.mcp_contract import mcp_projection_instructions
    from hashmarks.mcp_server import build_server

    server = build_server(
        _repo(tmp_path),
        state_dir=tmp_path / "state",
        tool_names=("task_evidence",),
    )

    async def exercise() -> None:
        tools = await server.list_tools()
        assert [tool.name for tool in tools] == ["task_evidence"]
        assert server.instructions == mcp_projection_instructions(("task_evidence",))

    try:
        asyncio.run(exercise())
    finally:
        close_sdk_server(server)


@pytest.mark.parametrize(
    "selected_tool",
    ("repository_declarations", "structural_locality", "navigation_profile"),
)
@pytest.mark.skipif(not _MCP_AVAILABLE, reason=_NATIVE_REASON)
def test_mcp_native_specialist_projection_preserves_advertised_intent(
    tmp_path: Path, selected_tool: str
) -> None:
    from hashmarks.mcp_contract import mcp_projection_instructions
    from hashmarks.mcp_server import build_server

    server = build_server(
        _repo(tmp_path),
        state_dir=tmp_path / "state",
        tool_names=(selected_tool,),
    )

    async def exercise() -> None:
        tools = await server.list_tools()
        assert [tool.name for tool in tools] == [selected_tool]
        assert tools[0].description == tool_description(selected_tool)
        assert server.instructions == mcp_projection_instructions((selected_tool,))
        assert server.instructions is not None
        first = tool_description(selected_tool).split(". ", 1)[0].rstrip(".")
        assert f"{selected_tool}: {first}." in server.instructions
        assert "task_evidence:" not in server.instructions
        assert "find:" not in server.instructions

    try:
        asyncio.run(exercise())
    finally:
        close_sdk_server(server)


def _assert_navigation_coverage(packet: dict[str, object]) -> None:
    scope = assert_object(packet["coverage"])
    assert scope["excluded_files"] == {}
    assert scope["negative_evidence_admissible"] is False
    for target in assert_records(packet["targets"]):
        assert assert_object(target["coverage"])["call_analysis"] == "bounded-static"
        assert len(assert_array(target["verification_paths"])) == len(
            assert_array(target["verification_path_reasons"])
        )


@pytest.mark.skipif(not _MCP_AVAILABLE, reason=_NATIVE_REASON)
def test_mcp_navigation_profile_preserves_selection_and_native_response(
    tmp_path: Path,
) -> None:
    from mcp.server.mcpserver.exceptions import ToolError
    from mcp.types import CallToolResult

    from hashmarks.mcp_server import build_server

    repo = _repo(tmp_path)
    (repo / "src/helpers.py").write_text(
        "".join(f"def helper{i}(): return {i}\n" for i in range(6)),
        encoding="utf-8",
    )
    tool = "navigation_profile"
    server = build_server(repo, state_dir=tmp_path / "state", tool_names=(tool,))

    async def request(arguments: dict[str, object]) -> list[dict[str, object]]:
        result = await server.call_tool(tool, arguments)
        assert isinstance(result, CallToolResult) and not result.is_error
        packet = assert_object(result.structured_content)
        assert json.loads(_text_content(result.content[0])) == packet
        assert packet["schema"] == operation_modes(tool)["default"]
        _assert_navigation_coverage(packet)
        if arguments.get("overlap"):
            assert assert_object(packet["overlap"])["files_observed"] == 2
        else:
            assert "overlap" not in packet
        return assert_records(packet["targets"])

    async def exercise() -> None:
        assert len(await request({})) == 5
        scoped = await request({"path": "src/helpers.py", "limit": 1})
        assert [row["target"] for row in scoped] == ["src/helpers.py::helper0"]
        # A distinct literal prefix must never select the adjacent directory.
        assert await request({"path": "src "}) == []
        targets = ["src/feature.py::flare041", "src/helpers.py::helper5"]
        explicit = await request({"targets": targets, "overlap": True})
        assert [row["target"] for row in explicit] == targets
        for overlap in (1, "yes"):
            with pytest.raises(ToolError, match="valid boolean"):
                await server.call_tool(tool, {"overlap": overlap})
        for limit in (True, 1.0, "1"):
            with pytest.raises(ToolError, match="valid integer"):
                await server.call_tool(tool, {"limit": limit})
        with pytest.raises(ToolError, match="invalid-request"):
            await server.call_tool(tool, {"targets": targets, "limit": 1})
        with pytest.raises(ToolError, match="invalid-request"):
            await server.call_tool(tool, {"targets": ["src/helpers.py::missing"]})

    try:
        asyncio.run(exercise())
    finally:
        close_sdk_server(server)


@pytest.mark.skipif(not _MCP_AVAILABLE, reason=_NATIVE_REASON)
def test_discovered_bounds_support_task_and_literal_reads(tmp_path: Path) -> None:
    from mcp.server.mcpserver.exceptions import ToolError
    from mcp.types import CallToolResult

    from hashmarks.codemap.task_evidence_initial import decode_initial_packet
    from hashmarks.mcp_server import build_server

    server = build_server(_repo(tmp_path), state_dir=tmp_path / "state")

    async def exercise() -> None:
        tools = {
            t.name: assert_object(t.input_schema["properties"])
            for t in await server.list_tools()
        }
        source = tools["source_observation"]
        (radius,) = [
            item
            for item in assert_records(assert_object(source["context_lines"])["anyOf"])
            if item.get("type") == "integer"
        ]
        request = {
            "paths": ["src/feature.py"],
            "result_mode": "literals",
            "literal": ["flare041", "return"],
            "limit": assert_object(source["limit"])["maximum"],
            "context_lines": radius["maximum"],
        }
        result = await server.call_tool("source_observation", request)
        assert isinstance(result, CallToolResult) and not result.is_error
        packet = assert_object(result.structured_content)
        assert packet["exact_match_count"] == 2
        assert assert_object(packet["limits"])["context_lines"] == 1
        task = tools["task_evidence"]
        options = {
            key: assert_object(task[key])["maximum"]
            for key in ("limit", "per_role", "token_budget")
        }
        evidence = await server.call_tool(
            "task_evidence", {"task": "Fix flare041", **options}
        )
        assert isinstance(evidence, CallToolResult) and not evidence.is_error
        logical = decode_initial_packet(assert_object(evidence.structured_content))
        assert logical["ownership"]["owner"]["path"] == "src/feature.py"
        with pytest.raises(ToolError, match="invalid-request"):
            await server.call_tool(
                "task_evidence", {"task": "Fix flare041", "per_role": 10}
            )
        with pytest.raises(ToolError, match="invalid-request"):
            await server.call_tool(
                "source_observation", {**request, "context_lines": 4}
            )

    try:
        asyncio.run(exercise())
    finally:
        close_sdk_server(server)


@pytest.mark.skipif(not _MCP_AVAILABLE, reason=_NATIVE_REASON)
def test_mcp_native_stdio_initialize_catalog_call_and_error(
    tmp_path: Path, mcp_errlog: TextIO
) -> None:
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    repo = _repo(tmp_path)
    state = tmp_path / "stdio-state"

    async def exercise() -> None:
        params = StdioServerParameters(
            command=sys.executable,
            args=[
                "-m",
                "hashmarks.cli",
                *mcp_server_args(repo, state_dir=state),
            ],
        )
        async with stdio_client(params, errlog=mcp_errlog) as (read, write):
            async with ClientSession(read, write) as session:
                initialized = await session.initialize()
                assert initialized.server_info.name == MCP_SERVER_NAME
                assert initialized.server_info.version == __version__
                assert initialized.instructions == MCP_SERVER_INSTRUCTIONS

                prompts = await session.list_prompts()
                resources = await session.list_resources()
                assert prompts.prompts == []
                assert resources.resources == []

                tools = await session.list_tools()
                assert [tool.name for tool in tools.tools] == _EXPECTED_TOOLS

                result = await session.call_tool(
                    "find", arguments={"query": "flare041", "limit": 5}
                )
                assert result.is_error is not True
                assert result.structured_content is not None
                assert result.structured_content["schema"] == "hashmarks.find.v2"
                assert any(
                    row["path"] == "src/feature.py"
                    for row in result.structured_content["results"]
                )
                await _assert_unicode_find_mirror(session)

                invalid = await session.call_tool(
                    "find", arguments={"query": "", "limit": 5}
                )
                assert invalid.is_error is True
                text = "\n".join(
                    getattr(block, "text", "") for block in invalid.content
                )
                assert "query must not be empty" in text
                assert "Traceback" not in text
                payload_start = text.index("{")
                payload, _ = json.JSONDecoder().raw_decode(text[payload_start:])
                assert payload == {
                    "schema": "hashmarks.mcp-error.v1",
                    "reason": "invalid-request",
                    "message": "query must not be empty",
                    "recovery_authority": "consumer-owned",
                }

                await _assert_initial_delivery(session)

    asyncio.run(exercise())


async def _assert_unicode_find_mirror(session: ClientSession) -> None:
    query = "語\u2028🌍"
    response = await session.call_tool("find", arguments={"query": query})
    assert not response.is_error
    packet = assert_object(response.structured_content)
    assert packet["query"] == query
    (block,) = response.content
    text = _text_content(block)
    assert json.loads(text) == packet
    assert "語\\u2028🌍" in text
    assert text.splitlines() == [text]


async def _assert_initial_delivery(session: ClientSession) -> None:
    from hashmarks.codemap.task_evidence_initial import (
        decode_initial_packet,
    )
    from hashmarks.evidence_presentation import (
        FORMATS,
        present_repository_evidence,
    )

    initial_identity = None
    for mode in FORMATS:
        initial = await session.call_tool(
            "task_evidence",
            arguments={
                "task": "Fix flare041",
                "result_mode": "initial",
                "presentation": mode,
            },
        )
        assert not initial.is_error
        native = initial.structured_content
        assert isinstance(native, dict)
        logical = decode_initial_packet(native)
        assert logical["ownership"]["owner"]["path"] == "src/feature.py"
        identity = logical["evidence_packet_identity"]
        if initial_identity is None:
            initial_identity = identity
        assert identity == initial_identity
        assert len(initial.content) == 1
        text = _text_content(initial.content[0])
        display = "text" if mode == "none" else mode
        projection = present_repository_evidence(native, format=display)
        assert (text if display == "text" else json.loads(text)) == (
            projection["text"] if display == "text" else projection
        )
        assert (
            "encoding" not in json.loads(text)
            if mode in {"structured", "compact"}
            else True
        )
    default_initial = await session.call_tool(
        "task_evidence", arguments={"task": "Fix flare041"}
    )
    assert (
        default_initial.structured_content["schema"]
        == "hashmarks.task-evidence-initial.v2"
    )
    assert (
        default_initial.structured_content["evidence_packet_identity"]
        == initial_identity
    )
    assert (
        decode_initial_packet(default_initial.structured_content)["ownership"]["owner"][
            "path"
        ]
        == "src/feature.py"
    )
    default_text = _text_content(default_initial.content[0])
    assert (
        default_text
        == present_repository_evidence(
            default_initial.structured_content, format="text"
        )["text"]
    )
    assert "src/feature.py" in default_text
    assert "tests/test_feature.py" in default_text
    assert "freshness:" in default_text
    assert "omissions do not establish absence" in default_text
    assert "tests were not executed" in default_text

    full = await session.call_tool(
        "task_evidence",
        arguments={"task": "Fix flare041", "result_mode": "default"},
    )
    assert full.structured_content["schema"] == "hashmarks.task-evidence.v5"
    assert json.loads(_text_content(full.content[0])) == full.structured_content


@pytest.mark.skipif(not _MCP_AVAILABLE, reason=_NATIVE_REASON)
def test_mcp_default_text_preserves_unresolved_ownership(tmp_path: Path) -> None:
    from mcp.types import CallToolResult

    from hashmarks.codemap.task_evidence_initial import decode_initial_packet
    from hashmarks.evidence_presentation import present_repository_evidence
    from hashmarks.mcp_server import build_server

    repo = tmp_path / "repo"
    (repo / "src").mkdir(parents=True)
    for name in ("feature", "other"):
        (repo / "src" / f"{name}.py").write_text(
            "def flare041(value: int) -> int:\n    return value - 1\n", encoding="utf-8"
        )
    server = build_server(repo, state_dir=tmp_path / "state")
    try:
        reply = asyncio.run(server.call_tool("task_evidence", {"task": "Fix flare041"}))
        assert isinstance(reply, CallToolResult) and reply.is_error is not True
        native = reply.structured_content
        assert isinstance(native, dict)
        logical = decode_initial_packet(native)
        assert logical["ownership"]["owner"] is None
        assert logical["ownership"]["ambiguity"]["ambiguous"] is True
        text = _text_content(reply.content[0])
        assert text == present_repository_evidence(native, format="text")["text"]
        assert "Owner unresolved" in text
        assert "Ambiguity: True" in text
        assert "src/feature.py" in text and "src/other.py" in text
        assert "omissions do not establish absence" in text
    finally:
        close_sdk_server(server)


def _mirror_requests() -> dict[str, dict[str, object]]:
    task = "Inspect flare041"
    path = "src/feature.py"
    endpoint = {
        "schema": operation_schema("structural_locality"),
        "target": "flare041",
        "nodes": [],
        "dimensions": {"symbol_count": 0},
    }
    return {
        "repository_context": {},
        "find": {"query": "flare041", "presentation": "text"},
        "change_impact": {"task": task, "changed_paths": [path]},
        "correlate_evidence": {"bundles": []},
        "dependency_codemap": {
            "snapshot": {
                "schema": "hashmarks.dependency-resolution.v3",
                "producer": {
                    "kind": "test",
                    "schema_version": "1",
                    "adapter_semantics": "test.v1",
                },
                "scope": {"environment": "test"},
                "contexts": ["runtime"],
                "roots": [],
                "evidence_sources": [],
                "components": [],
                "selections": [],
                "inventory": [],
                "relationships": [],
                "coverage": [],
                "repository_inputs": [],
                "module_ownership": [],
            }
        },
        "repository_declarations": {"groups": []},
        "repository_intelligence_query": {
            "surface_name": "snapshot",
            "task": task,
            "changed_paths": [path],
        },
        "repository_evidence": {
            "request": {
                "bindings": [
                    {
                        "binding_id": "sdk:scope",
                        "evidence": [{"scope": "member", "path": path}],
                    }
                ]
            }
        },
        "repository_findings": {},
        "evidence_comparison": {"before": endpoint, "after": endpoint},
    }


@pytest.mark.skipif(not _MCP_AVAILABLE, reason=_NATIVE_REASON)
def test_mcp_json_mirrors_preserve_the_validated_object_without_indentation(
    tmp_path: Path,
) -> None:
    from mcp.types import CallToolResult

    from hashmarks.evidence_presentation_text import encode_record
    from hashmarks.mcp_server import build_server

    server = build_server(
        _repo(tmp_path), state_dir=tmp_path / "state", query_surfaces=("snapshot",)
    )

    async def exercise() -> None:
        for name, request in _mirror_requests().items():
            reply = await server.call_tool(name, request)
            assert isinstance(reply, CallToolResult) and not reply.is_error, name
            packet = assert_object(reply.structured_content)
            (block,) = reply.content
            text = _text_content(block)
            assert json.loads(text) == packet, name
            assert text == encode_record(packet), name
            assert text.splitlines() == [text], name
            assert len(text.encode()) < len(
                json.dumps(packet, ensure_ascii=False, indent=2).encode()
            ), name

    try:
        asyncio.run(exercise())
    finally:
        close_sdk_server(server)


@pytest.mark.skipif(not _MCP_AVAILABLE, reason=_NATIVE_REASON)
def test_cli_contract_reports_full_catalog_only(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    from hashmarks.cli import main
    from hashmarks.mcp_launch import current_contract_summary

    repo = _repo(tmp_path)
    state = tmp_path / "contract-state"
    args = [*mcp_server_args(repo, state_dir=state), "--contract"]
    assert main(args) == 0
    assert json.loads(capsys.readouterr().out) == current_contract_summary(
        str(repo), state_dir=str(state)
    )
    with pytest.raises(SystemExit, match="cannot be filtered"):
        main([*args, "--tool", MCP_TOOL_NAMES[0]])


@pytest.mark.skipif(not _MCP_AVAILABLE, reason=_NATIVE_REASON)
def test_response_measurement_observes_both_channels_at_registered_defaults(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from benchmarks.mcp_default_response_sizes import measure

    repo = tmp_path / "checkout"
    member = repo / "hashmarks/codemap/git_observation.py"
    member.parent.mkdir(parents=True)
    member.write_text(
        "def git_base_identity(): return 'base'\n"
        "def git_overlay_paths(): return {git_base_identity()}\n"
    )
    cache = tmp_path / "outside-cache"
    monkeypatch.setenv("XDG_CACHE_HOME", str(cache))
    monkeypatch.setenv("LOCALAPPDATA", str(cache))
    report = measure(str(repo))
    rows = {r["tool"]: r for r in report["rows"]}
    assert set(rows) == set(MCP_TOOL_NAMES)
    assert all(r["status"] == "ok" for r in rows.values())
    assert rows["task_evidence"]["schema"] == operation_schema(
        "task_evidence", "initial"
    )
    for row in rows.values():
        assert row["text_bytes"] > 0 and row["structured_bytes"] > 0
        assert row["sdk_result_bytes"] > row["text_bytes"] + row["structured_bytes"]
        assert row["response_wire_bytes"] > 0 and row["request_wire_bytes"] > 0
        assert len(row["response_sha256"]) == 64
    assert report["transport_bytes"] == sum(
        frame["bytes"] for frame in report["transport_frames"]
    )
    assert report["host_tokens"] is None
    assert not (repo / ".hashmarks").exists()
    assert not (cache / "hashmarks").exists()


@pytest.mark.parametrize(
    "invalid", ["duplicate-request", "duplicate-response", "missing", "unpaired"]
)
def test_native_wire_receipts_reject_unpaired_and_duplicate_ids(
    tmp_path: Path, invalid: str
) -> None:
    from benchmarks.mcp_default_response_sizes import _frame_receipt, _wire_calls

    request = _frame_receipt(
        "request", b'{"jsonrpc":"2.0","id":1,"method":"tools/call"}\n'
    )
    raw_response = '{"jsonrpc":"2.0","id":1,"result":{"text":"å"}}\n'.encode()
    response = _frame_receipt("response", raw_response)
    assert response["bytes"] == len(raw_response)
    log = tmp_path / "wire.jsonl"
    log.write_text("\n".join(json.dumps(row) for row in (request, response)))
    assert _wire_calls(log)[0]["response_wire_bytes"] == len(raw_response)
    frames = {
        "duplicate-request": [request, request, response],
        "duplicate-response": [request, response, response],
        "missing": [request],
        "unpaired": [request, {**response, "id": 2}],
    }[invalid]
    log.write_text("\n".join(json.dumps(row) for row in frames))
    with pytest.raises(ValueError, match="duplicate|unpaired"):
        _wire_calls(log)
