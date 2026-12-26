"""A small change display must be bound to the packet from that comparison."""

from __future__ import annotations

import asyncio
import json
from copy import deepcopy
from typing import TYPE_CHECKING

import pytest
from contract_assertions import (
    assert_array,
    assert_object,
    assert_present,
    assert_records,
    is_available_plan,
)

from hashmarks import CodeMap, mcp_surface
from hashmarks.codemap.python_ast import estimate_tokens
from hashmarks.codemap.task_evidence_contract import read_post_change_delta
from hashmarks.evidence_inspection import post_change_view
from hashmarks.mcp_sdk_server import close_sdk_server
from hashmarks.mcp_server import build_server
from hashmarks.mcp_surface import HashmarksMcpSurface, McpSurfaceError

if TYPE_CHECKING:
    from pathlib import Path

    from hashmarks.codemap.task_evidence_types import TaskPostChangeDelta

_TASK = "Inspect normalize_value behavior"
_SOURCE = "src/formatting.py"
_TEST = "tests/test_formatting.py"


def _write_owner(root: Path, owner: str) -> None:
    (root / _SOURCE).write_text(
        f"class {owner}:\n    def normalize_value(self, text):\n"
        + "        text = text.strip()\n" * 140
        + "        return text.strip()\n",
        encoding="utf-8",
    )


def _fixture(root: Path) -> Path:
    (root / "src").mkdir(parents=True)
    (root / "tests").mkdir()
    _write_owner(root, "Alpha")
    (root / _TEST).write_text(
        "import src.formatting as formatting\n\ndef test_formatting():\n    assert formatting\n"
    )
    return root


def test_current_observation_is_independent_and_reusable_for_the_next_edit(
    tmp_path: Path,
) -> None:
    root = _fixture(tmp_path / "source")
    with CodeMap(root, state_dir=tmp_path / "state") as cm:
        cm.index.sync()
        previous = cm.tasks.evidence(_TASK)
        _write_owner(root, "Beta")
        delta, current = cm.changes.task_delta_observation(
            _TASK, [_SOURCE], previous_evidence=previous
        )
        assert (
            current["evidence_receipt"]["codemap_generation"]
            == delta["generation_after"]
        )
        ownership = assert_present(
            assert_present(delta.get("replacement")).get("ownership")
        )
        assert_present(ownership["owner"])["path"] = "unrelated.py"
        assert assert_present(current["ownership"]["owner"])["path"] == _SOURCE
        _write_owner(root, "Gamma")
        updated = cm.changes.task_delta(_TASK, [_SOURCE], previous_evidence=current)
    assert updated["generation_before"] == delta["generation_after"]
    assert "owner" in updated["invalidated"]


def test_paths_are_bounded_after_role_and_plan_changes_are_observed(
    tmp_path: Path,
) -> None:
    root = _fixture(tmp_path / "source")
    (root / _SOURCE).write_text("def normalize_value(text): return text.strip()\n")
    test = "from src.formatting import normalize_value\n\ndef test_strip(): assert normalize_value(' a ') == 'a'\n"
    (root / _TEST).write_text(test)
    with CodeMap(root, state_dir=tmp_path / "state") as cm:
        cm.index.sync()
        previous = cm.tasks.evidence(_TASK)
        extras = [f"src/other_{index}.py" for index in range(4)]
        for path in extras:
            (root / path).write_text("enabled = True\n")
        (root / _TEST).write_text(test.replace("test_strip", "test_spaces"))
        delta = cm.changes.task_delta(
            _TASK, [*extras, _TEST], previous_evidence=previous
        )
    original = deepcopy(delta)
    view = post_change_view(delta)
    assert len(assert_records(view["path_changes"])) == 3
    assert view["path_changes_omitted"] == 2
    assert view["invalidated"] == delta["invalidated"]
    assert "verification-plan" in delta["invalidated"]
    assert view["negative_evidence_admissible"] is False
    verification = assert_object(assert_object(view["replacement"])["verification"])
    assert assert_object(verification["selected"])["symbol"] == "test_spaces"
    plan = assert_object(verification["plan"])
    assert "argv" not in plan
    assert plan["execution_authority"] == "external"
    native = assert_present(
        assert_present(delta.get("replacement")).get("verification")
    )
    native_plan = native["plan"]
    assert is_available_plan(native_plan)
    assert plan["confidence"] == native_plan["confidence"]
    relevance = assert_object(verification["relevance"])
    assert relevance["completeness"] == native["relevance"].get("completeness")
    selected = assert_object(relevance["selected"])
    assert selected["direct_reference"] is True
    assert selected["indirect_reference"] is False
    assert_array(view["invalidated"]).clear()
    assert delta == original


def test_unchanged_paths_cannot_hide_modified_and_removed_members(
    tmp_path: Path,
) -> None:
    root = _fixture(tmp_path / "source")
    same = [f"src/other_{index}.py" for index in range(4)]
    for path in same:
        (root / path).write_text("enabled = True\n")
    with CodeMap(root, state_dir=tmp_path / "state") as cm:
        cm.index.sync()
        previous = cm.tasks.evidence(_TASK)
        _write_owner(root, "Beta")
        (root / _TEST).unlink()
        (root / "added.py").write_text("enabled = False\n")
        delta = cm.changes.task_delta(
            _TASK, [*same, _SOURCE, _TEST, "added.py"], previous_evidence=previous
        )
    view = post_change_view(delta)
    assert view["path_changes"] == [
        p for p in delta["path_changes"] if p["state"] != "unchanged"
    ]
    assert view["path_changes_omitted"] == len(same)
    assert view["omitted_path_states"] == {"unchanged": len(same)}
    assert len(delta["path_changes"]) == len(same) + 3


def _assert_rename_display(name: str, text: str, native: TaskPostChangeDelta) -> str:
    visible = json.loads(text)
    identity = visible.pop("source_evidence_identity")
    assert isinstance(identity, str)
    assert visible == post_change_view(native)
    ownership = visible["replacement"]["ownership"]
    assert ownership["owner"]["symbol"] == name + ".normalize_value"
    assert ownership["display_qualified"] == (native["freshness"] == "current")
    assert "text.strip" not in text
    original = assert_present(
        assert_present(native.get("replacement")).get("ownership")
    )
    assert "text.strip" in assert_present(original["source_evidence"])["content"]
    assert estimate_tokens(text) < 350
    return identity


@pytest.mark.host_mcp_sdk
def test_one_exact_mcp_reference_per_edit_without_resending_source(
    tmp_path: Path,
) -> None:
    from mcp.server.mcpserver.exceptions import ToolError
    from mcp.types import CallToolResult, TextContent

    root = _fixture(tmp_path / "source")
    server = build_server(root, state_dir=tmp_path / "state")

    async def observe() -> None:
        first = await server.call_tool(
            "task_evidence", {"task": _TASK, "view": "first_look"}
        )
        assert isinstance(first, CallToolResult)
        previous = assert_object(first.structured_content)
        last_generation = None
        for name in ("Beta", "Gamma"):
            _write_owner(root, name)
            args = {
                "task": _TASK,
                "changed_paths": [_SOURCE],
                "previous_evidence": previous,
                "view": "changes",
            }
            # presentation is accepted with the focused view; the display and
            # structured delta are the same as with presentation=none.
            reply = await server.call_tool(
                "post_change", {**args, "presentation": "text"}
            )
            assert isinstance(reply, CallToolResult)
            native = read_post_change_delta(reply.structured_content)
            assert native["path_changes"][0]["state"] == "changed"
            if last_generation is not None:
                assert native["generation_before"] == last_generation
            last_generation = native["generation_after"]
            content = reply.content[0]
            assert isinstance(content, TextContent)
            identity = _assert_rename_display(name, content.text, native)
            with pytest.raises(ToolError, match="codemap-generation-mismatch"):
                await server.call_tool("post_change", args)
            previous = {"source_evidence_identity": identity}
        current = await server.call_tool(
            "task_evidence", {"task": _TASK, "result_mode": "default"}
        )
        assert isinstance(current, CallToolResult)
        assert (
            previous["source_evidence_identity"]
            == assert_object(current.structured_content)["evidence_packet_identity"]
        )

    try:
        asyncio.run(observe())
    finally:
        close_sdk_server(server)


def test_changed_baseline_obeys_the_same_byte_limit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = _fixture(tmp_path / "source")
    surface = HashmarksMcpSurface(str(root), state_dir=str(tmp_path / "state"))
    try:
        initial = surface.task_evidence(_TASK, result_mode="initial")
        _write_owner(root, "Beta")
        monkeypatch.setattr(mcp_surface, "_MAX_PREVIOUS_EVIDENCE_BYTES", 512)
        reference = {"source_evidence_identity": initial["source_evidence_identity"]}
        delta, identity = surface.post_change_observation(_TASK, [_SOURCE], reference)
        assert identity is None
        assert "owner" in delta["invalidated"]
        with pytest.raises(McpSurfaceError, match="codemap-generation-mismatch"):
            surface.post_change(_TASK, [_SOURCE], reference)
    finally:
        surface.close()
