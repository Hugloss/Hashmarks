"""The native MCP agent view exposes facts and exactly one usable receipt."""

from __future__ import annotations

import asyncio
import json
from copy import deepcopy
from typing import TYPE_CHECKING

import pytest
from contract_assertions import assert_object

from hashmarks import mcp_surface
from hashmarks.codemap.task_evidence_initial import decode_initial_packet
from hashmarks.evidence_inspection import post_change_view, task_first_look
from hashmarks.mcp_contract import (
    MCP_AGENT_VIEW_SCHEMA,
    response_schema_for_mode,
    validate_tool_response,
)
from hashmarks.mcp_sdk_server import close_sdk_server
from hashmarks.mcp_server import build_server

if TYPE_CHECKING:
    from pathlib import Path

    from mcp.server import MCPServer

pytestmark = pytest.mark.host_mcp_sdk
_TASK = "Inspect normalize_value behavior"
_PATH = "src/formatting.py"


def _owner(root: Path, name: str) -> None:
    (root / _PATH).write_text(
        f"class {name}:\n    def normalize_value(self, text):\n"
        + "        text = text.strip()\n" * 140
        + "        return text.strip()\n"
    )


def _fixture(root: Path) -> Path:
    (root / "src").mkdir(parents=True)
    (root / "tests").mkdir()
    _owner(root, "Alpha")
    (root / "tests/test_formatting.py").write_text(
        "import src.formatting as formatting\n\ndef test_formatting():\n    assert formatting\n"
    )
    return root


async def _call(
    server: MCPServer, tool: str, args: dict[str, object]
) -> dict[str, object]:
    from mcp.types import CallToolResult

    reply = await server.call_tool(tool, args)
    assert isinstance(reply, CallToolResult) and not reply.is_error
    return assert_object(reply.structured_content)


async def _edit(
    server: MCPServer, reference: object, paths: list[str] | None = None
) -> dict[str, object]:
    return await _call(
        server,
        "post_change",
        {
            "task": _TASK,
            "changed_paths": paths or [_PATH],
            "previous_evidence": reference,
            "view": "agent",
        },
    )


def test_structured_agent_native_modes_and_retained_two_edit_continuity(
    tmp_path: Path,
) -> None:
    from mcp.server.mcpserver.exceptions import ToolError

    root = _fixture(tmp_path / "repo")
    server = build_server(root, state_dir=tmp_path / "state")

    async def run() -> None:
        initial = await _call(server, "task_evidence", {"task": _TASK})
        agent = await _call(server, "task_evidence", {"task": _TASK, "view": "agent"})
        assert agent["result"] == initial
        assert agent["view"] == task_first_look(initial)
        assert _PATH not in json.dumps(initial) and _PATH in json.dumps(agent["view"])
        assert decode_initial_packet(
            assert_object(agent["result"])
        ) == decode_initial_packet(initial)
        assert agent["schema"] == MCP_AGENT_VIEW_SCHEMA
        assert agent["next_reference"] == {
            "source_evidence_identity": initial["source_evidence_identity"]
        }
        reference = agent["next_reference"]
        full = await _call(
            server, "task_evidence", {"task": _TASK, "result_mode": "default"}
        )
        full_agent = await _call(
            server,
            "task_evidence",
            {"task": _TASK, "view": "agent", "result_mode": "default"},
        )
        assert (
            full_agent["result"] == full and full_agent["next_reference"] == reference
        )
        _owner(root, "Beta")
        first = await _edit(server, reference)
        native = assert_object(first["result"])
        assert first["view"] == post_change_view(native)
        assert first["source_evidence_identity"] != initial["source_evidence_identity"]
        with pytest.raises(ToolError, match="codemap-generation-mismatch"):
            await _edit(server, reference)
        _owner(root, "Gamma")
        second = await _edit(server, first["next_reference"])
        assert (
            assert_object(second["result"])["generation_before"]
            == native["generation_after"]
        )
        current = await _call(
            server, "task_evidence", {"task": _TASK, "result_mode": "default"}
        )
        assert second["next_reference"] == {
            "source_evidence_identity": current["evidence_packet_identity"]
        }

    try:
        asyncio.run(run())
    finally:
        close_sdk_server(server)


def test_agent_view_unretained_identity_and_legacy_full_workflow(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from mcp.server.mcpserver.exceptions import ToolError

    root = _fixture(tmp_path / "repo")
    server = build_server(root, state_dir=tmp_path / "state")

    async def run() -> None:
        first = await _call(server, "task_evidence", {"task": _TASK, "view": "agent"})
        monkeypatch.setattr(mcp_surface, "_MAX_PREVIOUS_EVIDENCE_BYTES", 512)
        _owner(root, "Beta")
        delta = await _edit(server, first["next_reference"])
        assert delta["next_reference"] is None
        second = await _call(server, "task_evidence", {"task": _TASK, "view": "agent"})
        assert second["next_reference"] is None
        assert delta["source_evidence_identity"] == second["source_evidence_identity"]
        with pytest.raises(ToolError, match="unavailable or mismatched"):
            await _edit(
                server, {"source_evidence_identity": second["source_evidence_identity"]}
            )
        monkeypatch.undo()
        full = await _call(
            server, "task_evidence", {"task": _TASK, "result_mode": "default"}
        )
        _owner(root, "Gamma")
        assert (await _edit(server, full))["next_reference"] is not None

    try:
        asyncio.run(run())
    finally:
        close_sdk_server(server)


def test_agent_view_ambiguity_omissions_and_fail_closed_envelope(
    tmp_path: Path,
) -> None:
    root = _fixture(tmp_path / "repo")
    for i in range(6):
        name = "formatting" if i == 0 else f"formatting_{i}"
        (root / "src" / f"{name}.py").write_text(
            "def normalize_value(value): return value.strip()\n"
        )
        (root / "tests" / f"test_{name}.py").write_text(
            f"from src.{name} import normalize_value\n\ndef test_normalize_value():\n"
            '    assert normalize_value(" a ")=="a"\n'
        )
    server = build_server(root, state_dir=tmp_path / "state")

    async def run() -> None:
        result = await _call(server, "task_evidence", {"task": _TASK, "view": "agent"})
        view = assert_object(result["view"])
        ownership = assert_object(view["ownership"])
        assert ownership["owner"] is None and ownership["ambiguous"] is True
        assert ownership["display_qualified"] is False
        assert view["negative_evidence_admissible"] is False
        assert assert_object(view["structural_owners"])["omitted"] == 3
        assert validate_tool_response("task_evidence", result, view="agent") == result
        assert (
            response_schema_for_mode("task_evidence", view="agent")
            == MCP_AGENT_VIEW_SCHEMA
        )
        for key, value in (
            ("schema", "bad"),
            ("operation", "post_change"),
            ("result_mode", "default"),
            ("view", {}),
            ("source_evidence_identity", "sha256:" + "a" * 64),
            ("next_reference", {"source_evidence_identity": "bad"}),
            ("result", {}),
        ):
            tampered = deepcopy(result)
            tampered[key] = value
            with pytest.raises((RuntimeError, ValueError)):
                validate_tool_response("task_evidence", tampered, view="agent")
        with pytest.raises(ValueError, match="presentation"):
            validate_tool_response(
                "task_evidence", result, view="agent", presentation="bogus"
            )
        with pytest.raises(RuntimeError, match="response schema drift"):
            validate_tool_response("task_evidence", result)

    try:
        asyncio.run(run())
    finally:
        close_sdk_server(server)
