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


def test_brief_mirrors_readable_evidence_and_retains_two_edits(tmp_path: Path) -> None:
    from mcp.server.mcpserver.exceptions import ToolError
    from mcp.types import CallToolResult, TextContent

    from hashmarks.mcp_contract import MCP_AGENT_BRIEF_SCHEMA

    root = _fixture(tmp_path / "repo")
    server = build_server(root, state_dir=tmp_path / "state")

    async def brief(tool: str, args: dict[str, object]) -> dict[str, object]:
        reply = await server.call_tool(tool, {**args, "view": "brief"})
        assert isinstance(reply, CallToolResult) and not reply.is_error
        body = assert_object(reply.structured_content)
        block = reply.content[0]
        assert isinstance(block, TextContent)
        assert json.loads(block.text) == body
        assert body["schema"] == MCP_AGENT_BRIEF_SCHEMA
        assert "result" not in body
        assert validate_tool_response(tool, body, view="brief") == body
        return body

    async def run() -> None:
        full = await _call(server, "task_evidence", {"task": _TASK, "view": "agent"})
        first = await brief("task_evidence", {"task": _TASK})
        for key in ("view", "source_evidence_identity", "next_reference"):
            assert first[key] == full[key]
        for key, value in (
            ("schema", "bad"),
            ("source_schema", "bad"),
            ("view", {}),
            ("next_reference", {"source_evidence_identity": "bad"}),
        ):
            with pytest.raises((RuntimeError, ValueError)):
                validate_tool_response(
                    "task_evidence", {**first, key: value}, view="brief"
                )
        _owner(root, "Beta")
        delta = await brief(
            "post_change",
            {
                "task": _TASK,
                "changed_paths": [_PATH],
                "previous_evidence": first["next_reference"],
            },
        )
        assert delta["next_reference"] is not None
        with pytest.raises(ToolError, match="codemap-generation-mismatch"):
            await brief(
                "post_change",
                {
                    "task": _TASK,
                    "changed_paths": [_PATH],
                    "previous_evidence": first["next_reference"],
                },
            )
        _owner(root, "Gamma")
        current = await brief(
            "post_change",
            {
                "task": _TASK,
                "changed_paths": [_PATH],
                "previous_evidence": delta["next_reference"],
            },
        )
        assert current["next_reference"] is not None
        assert (
            assert_object(current["view"])["generation_before"]
            == assert_object(delta["view"])["generation_after"]
        )

    try:
        asyncio.run(run())
    finally:
        close_sdk_server(server)


async def _assert_brief_complete_source(server: MCPServer, task: str) -> None:
    full = await _call(
        server, "task_evidence", {"task": task, "result_mode": "default"}
    )
    brief = await _call(server, "task_evidence", {"task": task, "view": "brief"})
    source = assert_object(assert_object(brief["details"])["source_observation"])
    assert (
        source["source_evidence"] == assert_object(full["ownership"])["source_evidence"]
    )
    assert "content" in assert_object(source["source_evidence"])


def test_brief_contains_bounded_admitted_source_and_advisory_plan(
    tmp_path: Path,
) -> None:
    root = tmp_path / "repo"
    (root / "src").mkdir(parents=True)
    (root / "tests").mkdir()
    path = root / "src/feature.py"
    path.write_text("def normalize_value(text):\n    return text.strip()\n")
    (root / "tests/test_feature.py").write_text(
        "from src.feature import normalize_value\n"
        "def test_normalize():\n    assert normalize_value(' a ') == 'a'\n"
    )
    (root / "tests/test_other.py").write_text(
        "from src.feature import normalize_value as clean\n"
        "def test_alias():\n    assert clean(' b ') == 'b'\n"
    )
    server = build_server(root, state_dir=tmp_path / "state")
    task = "Inspect src/feature.py::normalize_value"

    async def run() -> None:
        full = await _call(
            server, "task_evidence", {"task": task, "result_mode": "default"}
        )
        brief = await _call(server, "task_evidence", {"task": task, "view": "brief"})
        details = assert_object(brief["details"])
        source = assert_object(details["source_observation"])
        assert (
            source["source_evidence"]
            == assert_object(full["ownership"])["source_evidence"]
        )
        assert source["display_qualified"] is False
        plan = assert_object(details["verification_plan"])
        assert plan["plan"] == assert_object(full["verification"])["plan"]
        assert assert_object(plan["plan"])["execution_authority"] == "external"
        assert (
            assert_object(plan["plan"])["command_intent_authority"] == "advisory-only"
        )
        alternatives = assert_object(details["verification_candidates"])
        assert alternatives["negative_evidence_admissible"] is False
        from contract_assertions import assert_records

        witnesses = assert_records(alternatives["shown"])
        assert witnesses[0]["path"] == "tests/test_other.py"
        assert witnesses[0]["test_symbol"] == "test_alias"
        assert witnesses[0]["verification_selection_authority"] is False
        assert alternatives["omitted_candidate_rows"] == 0
        path.write_text(
            "def normalize_value(text):\n"
            + "    text = text.strip()\n" * 36
            + "    return text\n"
        )
        await _assert_brief_complete_source(server, task)
        path.write_text(
            "def normalize_value(text):\n"
            + "    text = text.strip()\n" * 140
            + "    return text\n"
        )
        long = await _call(server, "task_evidence", {"task": task, "view": "brief"})
        detail = assert_object(
            assert_object(long["details"]).get("source_observation", {})
        )
        # The producer may decline an over-budget range; never emit a clipped
        # body or imply that unavailable source is complete.
        assert "content" not in assert_object(detail.get("source_evidence", {}))

    try:
        asyncio.run(run())
    finally:
        close_sdk_server(server)


def test_brief_initial_does_not_encode_unused_native_wire_packet(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    root = _fixture(tmp_path / "repo")
    server = build_server(root, state_dir=tmp_path / "state")

    def unexpected(*_args: object, **_kwargs: object) -> object:
        raise AssertionError("brief must not encode unused initial wire evidence")

    async def run() -> None:
        full = await _call(server, "task_evidence", {"task": _TASK, "view": "agent"})
        monkeypatch.setattr(mcp_surface, "initial_response", unexpected)
        brief = await _call(server, "task_evidence", {"task": _TASK, "view": "brief"})
        assert brief["view"] == full["view"]
        assert brief["next_reference"] == full["next_reference"]
        monkeypatch.setattr(mcp_surface, "_MAX_PREVIOUS_EVIDENCE_BYTES", 512)
        _owner(root, "Beta")
        delta = await _call(
            server,
            "post_change",
            {
                "task": _TASK,
                "changed_paths": [_PATH],
                "previous_evidence": brief["next_reference"],
                "view": "brief",
            },
        )
        assert delta["next_reference"] is None
        current = await _call(server, "task_evidence", {"task": _TASK, "view": "brief"})
        assert current["source_evidence_identity"] == delta["source_evidence_identity"]
        assert current["next_reference"] is None

    try:
        asyncio.run(run())
    finally:
        close_sdk_server(server)


def test_brief_retains_positive_retrieval_locators_when_owner_is_unresolved(
    tmp_path: Path,
) -> None:
    root = tmp_path / "repo"
    (root / "src").mkdir(parents=True)
    (root / "tests").mkdir()
    for path in ("src/new.py", "src/legacy.py"):
        (root / path).write_text("def calculate_total(value):\n    return value + 1\n")
    for name in ("new", "legacy"):
        (root / "tests" / f"test_{name}.py").write_text(
            f"from src.{name} import calculate_total\n"
            "def test_totals():\n    assert calculate_total(1) == 2\n"
        )
    server = build_server(root, state_dir=tmp_path / "state")
    task = "Inspect calculate_total behavior"

    async def run() -> None:
        full = await _call(
            server, "task_evidence", {"task": task, "result_mode": "default"}
        )
        brief = await _call(server, "task_evidence", {"task": task, "view": "brief"})
        assert assert_object(full["ownership"])["owner"] is None
        details = assert_object(brief["details"])
        candidates = assert_object(details["retrieval_candidates"])
        assert candidates["ownership_authority"] is False
        assert candidates["negative_evidence_admissible"] is False
        from contract_assertions import assert_records

        rows = assert_records(assert_object(full["retrieval"])["results"])
        shown = assert_records(candidates["shown"])
        assert shown and len(shown) <= 3
        assert candidates["observed_candidate_rows"] == len(rows)
        assert candidates["omitted_candidate_rows"] == len(rows) - len(shown)
        for actual, expected in zip(shown, rows, strict=False):
            assert actual["path"] == expected["path"]
            assert actual.get("symbol") == expected.get("symbol")
            assert actual.get("roles") == expected.get("roles")
            assert actual["basis"] == expected.get("supplement", "canonical-retrieval")
        for key, value in (
            ("ownership_authority", True),
            ("negative_evidence_admissible", True),
            ("omitted_candidate_rows", -1),
        ):
            modified = {
                **brief,
                "details": {
                    **details,
                    "retrieval_candidates": {**candidates, key: value},
                },
            }
            with pytest.raises(RuntimeError, match="retrieval"):
                validate_tool_response("task_evidence", modified, view="brief")

    try:
        asyncio.run(run())
    finally:
        close_sdk_server(server)
