from __future__ import annotations

from hashmarks.mcp_contract import tool_description


def test_task_evidence_descriptions_agree_on_modes() -> None:
    description = tool_description("task_evidence")
    # MCP default is the shorter initial envelope; full packet is opt-in.
    assert "Default initial" in description
    assert "result_mode=default" in description


def test_find_description_matches_cli_exact_symbol_rule() -> None:
    description = tool_description("find")
    assert "exact" in description
    assert "task_evidence" in description


def test_change_impact_description_requires_changed_paths() -> None:
    description = tool_description("change_impact")
    assert "changed paths" in description
    assert "task_evidence" in description
