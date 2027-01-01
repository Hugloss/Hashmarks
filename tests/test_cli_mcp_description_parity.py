"""Follow the advertised modes on the CLI and the native MCP channels."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest

from hashmarks.cli import main
from hashmarks.codemap.task_evidence_initial import decode_initial_packet
from hashmarks.mcp_sdk_server import close_sdk_server
from hashmarks.mcp_server import build_server


@pytest.mark.host_mcp_sdk
def test_shorter_requests_keep_the_original_ambiguity(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    pytest.importorskip("mcp")
    from mcp.types import CallToolResult, TextContent

    for name in ("left", "right"):
        (tmp_path / f"{name}.py").write_text("def calculate(): return 42\n")
    task = "fix calculate"
    args = ["--workspace", str(tmp_path), "task-evidence", task]
    assert main([*args, "--presentation", "text"]) == 0
    full = json.loads(capsys.readouterr().out)
    hint = full["presentation"]["text"]
    assert hint.count("--result-mode initial --presentation text") == 1
    assert "shorter_request" not in full
    assert main([*args, "--result-mode", "initial", "--presentation", "text"]) == 0
    short = decode_initial_packet(json.loads(capsys.readouterr().out)["result"])
    assert (
        short["source_evidence_identity"] == full["result"]["evidence_packet_identity"]
    )
    assert (
        full["result"]["ownership"]["status"]
        == short["ownership"]["status"]
        == "ambiguous"
    )

    async def compare() -> None:
        server = build_server(tmp_path)
        try:
            long = await server.call_tool(
                "task_evidence",
                {"task": task, "result_mode": "default", "presentation": "text"},
            )
            normal = await server.call_tool("task_evidence", {"task": task})
            brief = await server.call_tool(
                "task_evidence", {"task": task, "view": "first_look"}
            )
            assert isinstance(long, CallToolResult)
            assert isinstance(brief, CallToolResult)
            assert isinstance(normal, CallToolResult)
            assert long.structured_content is not None
            assert long.structured_content["result"] == full["result"]
            assert long.structured_content["presentation"]["text"] == hint
            assert len(long.content) == 1
            assert isinstance(long.content[0], TextContent)
            assert isinstance(brief.content[0], TextContent)
            assert isinstance(normal.content[0], TextContent)
            assert long.content[0].text.count("view=first_look") == 1
            assert brief.structured_content == normal.structured_content
            assert brief.structured_content is not None
            assert decode_initial_packet(brief.structured_content) == short
            assert "view=first_look" not in brief.content[0].text
            assert len(brief.content[0].text) < len(normal.content[0].text)
        finally:
            close_sdk_server(server)

    asyncio.run(compare())


@pytest.mark.host_mcp_sdk
@pytest.mark.host_console_script
def test_installed_help_and_native_catalog_share_operation_prose(
    tmp_path: Path,
) -> None:
    """The actual registered catalog and CLI consume one owner, not parallel text."""
    import os
    import subprocess
    import sys

    from hashmarks import operation_contract as help_owner

    pytest.importorskip("mcp")
    from mcp.types import Tool

    executable = Path(sys.executable).with_name(
        "hashmarks.exe" if os.name == "nt" else "hashmarks"
    )

    async def catalog() -> dict[str, Tool]:
        server = build_server(tmp_path)
        try:
            return {tool.name: tool for tool in await server.list_tools()}
        finally:
            close_sdk_server(server)

    registered = asyncio.run(catalog())
    commands = {
        "repository_context": ("orient",),
        "find": ("find",),
        "task_evidence": ("task-evidence",),
        "change_impact": ("change-impact",),
        "correlate_evidence": ("correlate-evidence",),
        "dependency_codemap": ("dependency-codemap",),
        "repository_declarations": ("repository-declarations",),
        "post_change": ("post-change",),
        "repository_intelligence_query": ("repository-intelligence-query",),
        "source_observation": ("source-observation",),
        "repository_findings": ("map", "findings"),
        "structural_locality": ("structural-locality",),
        "navigation_profile": ("navigation-profile",),
    }
    fields = {
        "find": {
            "query": help_owner.FIND_QUERY_HELP,
            "limit": help_owner.TASK_LIMIT_HELP,
        },
        "task_evidence": {
            "task": help_owner.TASK_QUERY_HELP,
            "limit": help_owner.TASK_LIMIT_HELP,
            "per_role": help_owner.TASK_ROLE_HELP,
            "token_budget": help_owner.TASK_BUDGET_HELP,
            "presentation": help_owner.PRESENTATION_HELP,
            "result_mode": help_owner.TASK_MODE_HELP,
            "supplied_observations": help_owner.SUPPLIED_OBSERVATIONS_HELP,
        },
        "change_impact": {
            "changed_paths": help_owner.CHANGED_PATHS_HELP,
            "max_depth": help_owner.MAX_DEPTH_HELP,
            "changed_line_spans": help_owner.CHANGED_LINES_HELP,
        },
        "correlate_evidence": {
            "bundles": help_owner.CORRELATION_BUNDLES_HELP,
            "path_mappings": help_owner.PATH_MAPPINGS_HELP,
            "previous_correlation": help_owner.PREVIOUS_CORRELATION_HELP,
            "include_relationships": help_owner.RELATIONSHIPS_HELP,
            "relationship_limit_per_path": help_owner.RELATIONSHIP_LIMIT_HELP,
        },
        "dependency_codemap": {
            "snapshot": help_owner.DEPENDENCY_SNAPSHOT_HELP,
            "queries": help_owner.DEPENDENCY_QUERIES_HELP,
            "previous_observation": help_owner.PREVIOUS_OBSERVATION_HELP,
            "result_mode": help_owner.DEPENDENCY_MODE_HELP,
        },
        "repository_intelligence_query": {
            "surface_name": help_owner.QUERY_SURFACE_HELP,
            "task": help_owner.TASK_QUERY_HELP,
            "changed_paths": help_owner.CHANGED_PATHS_HELP,
            "profile": help_owner.QUERY_PROFILE_HELP,
            "member_path": help_owner.MEMBER_PATH_HELP,
            "previous_snapshot": help_owner.PREVIOUS_SNAPSHOT_HELP,
        },
        "post_change": {"previous_evidence": help_owner.PREVIOUS_V5_HELP},
        "repository_declarations": {
            "source_selection": help_owner.DECLARATION_SELECTION_HELP,
            "previous_observation": help_owner.PREVIOUS_OBSERVATION_HELP,
        },
        "source_observation": {
            "result_mode": help_owner.SOURCE_MODE_HELP,
            "max_bytes": help_owner.SOURCE_BYTES_HELP,
            "limit": help_owner.SOURCE_LIMIT_HELP,
        },
        "repository_findings": {"paths": help_owner.FINDINGS_SCOPE_HELP},
        "structural_locality": {
            "target": help_owner.TARGET_HELP,
            "max_depth": help_owner.MAX_DEPTH_HELP,
            "ref_limit": help_owner.REF_LIMIT_HELP,
            "result_mode": help_owner.LOCALITY_MODE_HELP,
        },
        "navigation_profile": {
            "targets": help_owner.NAV_TARGETS_HELP,
            "path": help_owner.NAV_PATH_HELP,
            "overlap_cursor": help_owner.NAV_CURSOR_HELP,
            "overlap_file_limit": help_owner.NAV_FILE_LIMIT_HELP,
            "overlap_preview": help_owner.NAV_PREVIEW_HELP,
        },
    }
    for name, command in commands.items():
        output = subprocess.run(
            [str(executable), *command, "--help"],
            capture_output=True,
            text=True,
            check=True,
            timeout=30,
        ).stdout
        installed_help = "".join(output.split())
        question = help_owner.operation_description(name)
        assert question
        tool = registered[name]
        assert "".join(question.split()) in installed_help
        assert question in (tool.description or "")
        for field, phrase in fields.get(name, {}).items():
            assert "".join(phrase.split()) in installed_help
            assert phrase in tool.input_schema["properties"][field]["description"]
