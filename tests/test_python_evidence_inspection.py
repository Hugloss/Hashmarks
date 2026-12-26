"""Small views must keep the original observation and its uncertainty available."""

from __future__ import annotations

import asyncio
import json
from copy import deepcopy
from typing import TYPE_CHECKING

import pytest
from contract_assertions import assert_array, assert_object, assert_records

from hashmarks import CodeMap
from hashmarks.codemap.python_ast import estimate_tokens
from hashmarks.codemap.task_evidence_initial import decode_initial_packet
from hashmarks.evidence_inspection import call_view, task_first_look, task_source_view
from hashmarks.mcp_sdk_server import close_sdk_server
from hashmarks.mcp_server import build_server
from hashmarks.mcp_surface import HashmarksMcpSurface, McpSurfaceError

if TYPE_CHECKING:
    from pathlib import Path

    from mcp.server import MCPServer

_TASK = "Inspect normalize_value behavior and its tests"
_PATH = "src/formatting.py"


def _fixture(root: Path, *, twin: bool = False) -> Path:
    (root / "src").mkdir(parents=True)
    (root / "tests").mkdir()
    for name in ("formatting", "formatting_alt") if twin else ("formatting",):
        (root / "src" / f"{name}.py").write_text(
            "def normalize_value(value: str) -> str:\n    return value.strip()\n"
        )
        (root / "tests" / f"test_{name}.py").write_text(
            f"from src.{name} import normalize_value\n\n"
            'def test_normalize_value():\n    assert normalize_value(" a ") == "a"\n'
        )
    return root


def test_qualified_anchor_round_trips_and_keeps_verification_coverage(
    tmp_path: Path,
) -> None:
    root = _fixture(tmp_path / "source")
    (root / _PATH).write_text(
        "class Alpha:\n    def normalize_value(self, value): return value.strip()\n"
    )
    (root / "tests/test_formatting.py").write_text(
        "import src.formatting as formatting\n\ndef test_normalize_value():\n    assert formatting\n"
    )
    with CodeMap(root, state_dir=tmp_path / "index") as cm:
        cm.index.sync()
        task = "Inspect normalize_value behavior"
        brief = cm.tasks.decision_brief(task)
        edit = assert_object(brief["edit"])
        assert edit["symbol"] == "Alpha.normalize_value"
        read = cm.source.read(f"{edit['path']}::{edit['symbol']}")
        assert read["qualname"] == edit["symbol"]
        native = cm.tasks.evidence(task)
        relevance = native["verification"]["relevance"]
        qualification = assert_object(brief["verification_qualification"])
        assert qualification == {
            key: relevance.get(key)
            for key in (
                "candidate_count",
                "selection_reason",
                "completeness",
                "truncation",
                "qualified_identity_ambiguous",
                "verifier_identity_ambiguous",
            )
            if key in relevance
        }


def test_first_look_does_not_promote_ambiguous_or_incomplete_evidence(
    tmp_path: Path,
) -> None:
    root = _fixture(tmp_path / "source", twin=True)
    with CodeMap(root, state_dir=tmp_path / "index") as cm:
        cm.index.sync()
        full = cm.tasks.evidence(_TASK)
        initial = cm.tasks.evidence(_TASK, result_mode="initial")
    before = deepcopy(full)
    view = task_first_look(full)
    assert task_first_look(initial) == view
    own = assert_object(view["ownership"])
    assert own["owner"] is None and own["display_qualified"] is False
    assert own["ambiguous"] is True
    assert (
        assert_object(view["verification_relevance"])["selection_reason"]
        == "no-edit-owner"
    )
    assert assert_object(view["structural_owners"])["shown"] == [
        _PATH,
        "src/formatting_alt.py",
    ]
    assert view["negative_evidence_admissible"] is False
    assert view["freshness"] == full["freshness"]
    assert full == before
    relevance = full["verification"]["relevance"]
    relevance["completeness"] = "incomplete"
    relevance["truncation"] = "truncated"
    relevance["qualified_identity_ambiguous"] = True
    relevance.pop("verifier_identity_ambiguous", None)
    projected = assert_object(task_first_look(full)["verification_relevance"])
    assert projected["completeness"] == "incomplete"
    assert projected["truncation"] == "truncated"
    assert projected["qualified_identity_ambiguous"] is True
    assert "verifier_identity_ambiguous" not in projected


def test_too_large_source_keeps_the_native_next_range(tmp_path: Path) -> None:
    root = _fixture(tmp_path / "source")
    (root / _PATH).write_text(
        "def normalize_value(text):\n"
        + "    text = text.strip()\n" * 100
        + "    return text\n"
    )
    with CodeMap(root, state_dir=tmp_path / "index") as cm:
        cm.index.sync()
        full = cm.tasks.evidence(_TASK, token_budget=64)
    source = task_source_view(full)
    assert assert_object(source["source_evidence"])["representation"] == "signature"
    assert assert_object(source["source_budget"])["complete"] is False
    pending = assert_object(source["next_read"])
    assert pending["lines"] == [1, 102]
    assert (
        pending["estimated_tokens"]
        == assert_object(full["ownership"]["next_read"])["estimated_tokens"]
    )
    assert task_first_look(full)["next_read"] == pending


def test_calls_preserve_receiver_uncertainty_and_both_limits(tmp_path: Path) -> None:
    root = _fixture(tmp_path / "source")
    (root / "worker.py").write_text(
        "class Worker:\n"
        "    def __init__(self, value): self.work = value\n"
        "    def work(self): return 1\n"
        "    def run(self):\n" + "        self.work()\n" * 6
    )
    with CodeMap(root, state_dir=tmp_path / "index") as cm:
        cm.index.sync()
        raw = cm.structure.locality(
            "worker.py::Worker.run", max_depth=1, call_limit_per_symbol=5
        )
        reverse = cm.structure.locality("worker.py::Worker.work", max_depth=1)
    view = call_view(raw)
    calls = assert_object(view["calls"])
    assert calls["omitted"] == 2
    assert all(
        row["resolved_symbol_id"] is None for row in assert_records(calls["shown"])
    )
    assert view["unresolved_calls"] == 5
    assert assert_records(view["call_limits"])[0]["limit"] == 5
    assert view["negative_evidence_admissible"] is False
    incoming = call_view(reverse)
    assert assert_object(incoming["exact_callers"])["shown"] == []
    assert assert_object(incoming["unresolved_caller_candidates"])["shown"]


async def _observe(server: MCPServer) -> dict[str, object]:
    from mcp.types import CallToolResult, TextContent

    args = {"task": _TASK, "view": "first_look"}
    first = await server.call_tool("task_evidence", args)
    assert isinstance(first, CallToolResult)
    text = first.content[0]
    assert isinstance(text, TextContent)
    initial = assert_object(first.structured_content)
    assert (
        decode_initial_packet(initial)["source_evidence_identity"]
        == initial["source_evidence_identity"]
    )
    assert json.loads(text.text) == task_first_look(initial)
    assert estimate_tokens(text.text) < 300
    # Presentation is accepted with focused views; the display projection is
    # unchanged and the structured form stays the lossless initial packet.
    presented = await server.call_tool(
        "task_evidence", {**args, "presentation": "text"}
    )
    assert isinstance(presented, CallToolResult)
    assert isinstance(presented.content[0], TextContent)
    assert json.loads(presented.content[0].text) == task_first_look(initial)
    assert presented.structured_content == first.structured_content
    # view=source implies result_mode=default instead of rejecting the call.
    implied = await server.call_tool("task_evidence", {**args, "view": "source"})
    assert isinstance(implied, CallToolResult)
    assert (
        assert_object(implied.structured_content)["schema"]
        == "hashmarks.task-evidence.v5"
    )
    source = await server.call_tool(
        "task_evidence", {**args, "view": "source", "result_mode": "default"}
    )
    assert isinstance(source, CallToolResult)
    full = assert_object(source.structured_content)
    content = source.content[0]
    assert isinstance(content, TextContent)
    assert json.loads(content.text) == task_source_view(full)
    assert full["evidence_packet_identity"] == initial["source_evidence_identity"]
    calls = await server.call_tool(
        "structural_locality",
        {
            "target": _PATH + "::normalize_value",
            "view": "calls",
            "presentation": "compact",
            "result_mode": "relationships",
        },
    )
    assert isinstance(calls, CallToolResult)
    displayed = calls.content[0]
    assert isinstance(displayed, TextContent)
    assert json.loads(displayed.text) == call_view(
        assert_object(calls.structured_content)
    )
    return initial


@pytest.mark.host_mcp_sdk
@pytest.mark.parametrize("use_reference", [True, False])
def test_registered_views_and_post_change_share_only_the_retained_native_baseline(
    tmp_path: Path, use_reference: bool
) -> None:
    from mcp.server.mcpserver.exceptions import ToolError
    from mcp.types import CallToolResult

    root = _fixture(tmp_path / "source")
    server = build_server(root, state_dir=tmp_path / "index")

    async def compare() -> None:
        initial = await _observe(server)
        previous = (
            {"source_evidence_identity": initial["source_evidence_identity"]}
            if use_reference
            else initial
        )
        args = {"task": _TASK, "changed_paths": [_PATH], "previous_evidence": previous}
        (root / _PATH).write_text("def normalize_value(value): return value.lower()\n")
        response = await server.call_tool("post_change", args)
        assert isinstance(response, CallToolResult)
        delta = assert_object(response.structured_content)
        assert "candidate-source-revision" in assert_array(delta["invalidated"])
        assert "owner" in assert_array(delta["reused"])
        with pytest.raises(ToolError, match="codemap-generation-mismatch"):
            await server.call_tool("post_change", args)

    try:
        asyncio.run(compare())
    finally:
        close_sdk_server(server)


def test_tampering_eviction_and_restart_cannot_reconstitute_v5(tmp_path: Path) -> None:
    root = _fixture(tmp_path / "source")
    surface = HashmarksMcpSurface(str(root), state_dir=str(tmp_path / "index"))
    try:
        wire = surface.task_evidence(_TASK, result_mode="initial")
        reference = {"source_evidence_identity": wire["source_evidence_identity"]}
        with pytest.raises(McpSurfaceError, match="mismatched") as caught:
            surface.post_change(_TASK, [_PATH], {**wire, "data": "changed"})
        assert caught.value.reason == "stale-or-foreign-evidence"
        with pytest.raises(McpSurfaceError, match="task-mismatch"):
            surface.post_change("different task", [_PATH], reference)
        with pytest.raises(McpSurfaceError, match="v5"):
            surface.post_change(_TASK, [_PATH], {**reference, "ownership": {}})
        for i in range(4):
            surface.task_evidence(f"Inspect normalize_value {i}", result_mode="initial")
        with pytest.raises(McpSurfaceError, match="unavailable"):
            surface.post_change(_TASK, [_PATH], reference)
        full = surface.task_evidence(_TASK)
        reference = {"source_evidence_identity": full["evidence_packet_identity"]}
    finally:
        surface.close()
    reopened = HashmarksMcpSurface(str(root), state_dir=str(tmp_path / "index"))
    try:
        with pytest.raises(McpSurfaceError, match="unavailable"):
            reopened.post_change(_TASK, [_PATH], reference)
        assert reopened.post_change(_TASK, [_PATH], full)["change"] == "unchanged"
    finally:
        reopened.close()


def test_mcp_noop_comparison_respects_the_original_retrieval_scope(
    tmp_path: Path,
) -> None:
    root = _fixture(tmp_path / "source", twin=True)
    surface = HashmarksMcpSurface(str(root), state_dir=str(tmp_path / "index"))
    task = f"Inspect normalize_value in {_PATH}"
    try:
        initial = surface.task_evidence(
            task, limit=1, per_role=1, result_mode="initial"
        )
        delta = surface.post_change(task, [_PATH], initial)
        assert delta["invalidated"] == []
        assert delta["change"] == "unchanged"
    finally:
        surface.close()
