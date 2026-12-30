from __future__ import annotations

import asyncio
import importlib.util
import os
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from unittest import mock

import pytest
from contract_assertions import assert_array, assert_object, assert_records

from hashmarks.codemap.cache_locations import default_base_snapshot
from hashmarks.codemap.evidence_profiles import PROFILE_NAMES
from hashmarks.codemap.repository_intelligence_query import QUERY_SURFACES
from hashmarks.evidence_presentation import FORMATS
from hashmarks.mcp_contract import (
    MCP_READ_ONLY_ANNOTATIONS,
    MCP_SERVER_INSTRUCTIONS,
    MCP_SERVER_NAME,
    MCP_TOOL_CONTRACTS,
    McpToolContract,
)
from scripts.host_qualification.chatgpt_secure_mcp_tunnel_handoff import (
    EXPECTED_TOOLS,
    HostGateError,
    _observe_mcp,
    _source_binding,
    _validate_observation,
    build_handoff,
    qualify_handoff,
)

_MCP_AVAILABLE = importlib.util.find_spec("mcp") is not None


def _input_schema(contract: McpToolContract) -> dict[str, object]:
    properties: dict[str, object] = {
        "presentation": {
            "type": "string",
            "enum": list(FORMATS),
            "default": contract.default_presentation,
        }
    }
    if contract.name == "repository_intelligence_query":
        properties["surface_name"] = {"enum": list(QUERY_SURFACES)}
        properties["profile"] = {"enum": list(PROFILE_NAMES), "default": "compact"}
    if contract.views:
        properties["view"] = {
            "type": "string",
            "enum": list(contract.views),
            "default": "normal",
        }
    if len(contract.response_modes) > 1:
        properties["result_mode"] = {
            "type": "string",
            "enum": list(contract.response_modes),
            "default": contract.default_response_mode,
        }
    return {"type": "object", "properties": properties}


def _observation() -> dict[str, object]:
    return {
        "protocol_version": "2026-07-28",
        "server": {
            "name": MCP_SERVER_NAME,
            "version": "0.26.1",
            "instructions": MCP_SERVER_INSTRUCTIONS,
        },
        "tools": [
            {
                "name": contract.name,
                "description": contract.description,
                "input_schema": _input_schema(contract),
                "output_schema": {"type": "object"},
                "annotations": dict(MCP_READ_ONLY_ANNOTATIONS),
            }
            for contract in MCP_TOOL_CONTRACTS
        ],
    }


def test_handoff_receipt_preserves_external_tunnel_authority(tmp_path: Path) -> None:
    executable = tmp_path / "hashmarks"
    executable.write_bytes(b"candidate")
    workspace = tmp_path / "repo"
    workspace.mkdir()
    with mock.patch(
        "scripts.host_qualification.chatgpt_secure_mcp_tunnel_handoff.completed_at",
        return_value="2026-10-04T15:00:00Z",
    ):
        receipt = build_handoff(
            executable=executable,
            workspace=workspace,
            state_dir=None,
            implementation={
                "executable": str(executable),
                "executable_sha256": "a" * 64,
                "version": "hashmarks version 0.26.1",
                "source": {
                    "root": "/source",
                    "repository_content_identity": "sha256:" + "b" * 64 + ":10",
                },
            },
            observation=_observation(),
        )

    assert receipt["status"] == "READY"
    assert receipt["authority"] == {
        "hashmarks_transport": "stdio",
        "remote_transport_owner": "openai-secure-mcp-tunnel",
        "chatgpt_configuration_owner": "external",
        "credentials_owner": "external",
    }
    assert receipt["mcp_command_argv"] == [
        str(executable),
        "--workspace",
        str(workspace),
        "mcp",
    ]
    assert receipt["hashmarks"]["executable_sha256"] == "a" * 64
    assert receipt["source"]["repository_content_identity"].startswith("sha256:")
    assert receipt["mcp"]["tools"][0]["name"] == "repository_context"
    assert receipt["mcp_contract"]["schema"] == "hashmarks.mcp-contract.v1"
    assert receipt["mcp_contract"]["contract_identity"].startswith("sha256:")
    assert receipt["mcp_contract"]["tools"] == list(EXPECTED_TOOLS)


def test_handoff_rejects_cli_mcp_version_split_brain(tmp_path: Path) -> None:
    executable = tmp_path / "hashmarks"
    executable.write_bytes(b"candidate")
    workspace = tmp_path / "repo"
    workspace.mkdir()
    observation = _observation()
    assert_object(observation["server"])["version"] = "0.25.0"
    with pytest.raises(HostGateError, match="CLI/MCP version authority differs"):
        build_handoff(
            executable=executable,
            workspace=workspace,
            state_dir=None,
            implementation={
                "executable": str(executable),
                "executable_sha256": "a" * 64,
                "version": "hashmarks version 0.26.1",
                "source": None,
            },
            observation=observation,
        )


def test_source_binding_rejects_generation_change(tmp_path: Path) -> None:
    source = tmp_path / "source"
    source.mkdir()
    venv = tmp_path / "venv"
    executable = venv / "bin" / "hashmarks"
    python = venv / "bin" / "python"
    executable.parent.mkdir(parents=True)
    executable.write_bytes(b"launcher")
    python.write_bytes(b"python")

    with (
        mock.patch(
            "scripts.host_qualification.chatgpt_secure_mcp_tunnel_handoff.run",
            return_value=type("Result", (), {"stdout": str(source) + "\n"})(),
        ),
        mock.patch(
            "hashmarks.test_shards.repository_content_identity",
            side_effect=("sha256:" + "a" * 64 + ":1", "sha256:" + "b" * 64 + ":1"),
        ),
    ):
        with pytest.raises(
            HostGateError,
            match="source changed during handoff identity observation",
        ):
            _source_binding(
                executable,
                source,
                workspace=source,
            )


def test_handoff_rejects_implementation_generation_change(
    tmp_path: Path,
) -> None:
    executable = tmp_path / "hashmarks"
    executable.write_bytes(b"candidate")
    workspace = tmp_path / "repo"
    workspace.mkdir()
    before = {
        "executable": str(executable),
        "executable_sha256": "a" * 64,
        "version": "hashmarks version 0.26.1",
        "source": None,
    }
    after = {
        **before,
        "executable_sha256": "b" * 64,
    }
    with (
        mock.patch(
            "scripts.host_qualification.chatgpt_secure_mcp_tunnel_handoff._implementation_identity",
            side_effect=(before, after),
        ),
        mock.patch(
            "scripts.host_qualification.chatgpt_secure_mcp_tunnel_handoff._observe_mcp",
            return_value=_observation(),
        ),
    ):
        with pytest.raises(
            HostGateError,
            match="implementation changed while MCP handoff was being qualified",
        ):
            asyncio.run(
                qualify_handoff(
                    executable=executable,
                    workspace=workspace,
                    state_dir=None,
                    source_root=None,
                )
            )


@pytest.mark.parametrize(
    ("mutation", "message"),
    [
        (
            lambda value: value["server"].update({"name": "Other"}),
            "did not initialize the Hashmarks server",
        ),
        (
            lambda value: value["server"].update({"instructions": "generic"}),
            "routing instructions",
        ),
        (
            lambda value: value["tools"].pop(),
            "tool catalog differs",
        ),
        (
            lambda value: value["tools"][0]["annotations"].update(
                {"readOnlyHint": False}
            ),
            "annotations are not read-only",
        ),
        (
            lambda value: value["tools"][0].update({"description": "drifted"}),
            "tool description differs",
        ),
    ],
)
def test_handoff_rejects_unqualified_catalog(
    mutation: Callable[[dict[str, object]], object],
    message: str,
) -> None:
    value = _observation()
    mutation(value)
    with pytest.raises(HostGateError, match=message):
        _validate_observation(value)


@pytest.mark.parametrize("name", ("task_evidence", "post_change"))
@pytest.mark.parametrize(
    ("drift", "message"),
    (
        ("missing", "view schema is unavailable"),
        ("enum", "view enum differs"),
        ("default", "view default differs"),
        ("required", "view default is not omittable"),
    ),
)
def test_handoff_rejects_missing_or_drifted_agent_view_selector(
    name: str, drift: str, message: str
) -> None:
    # This is a new current-contract handoff, not requalification of an
    # historical pinned receipt. The exact current catalog is required.
    observation = _observation()
    row = next(
        row for row in assert_records(observation["tools"]) if row["name"] == name
    )
    schema = assert_object(row["input_schema"])
    properties = assert_object(schema["properties"])
    selector = assert_object(properties["view"])
    if drift == "missing":
        del properties["view"]
    elif drift == "enum":
        selector["enum"] = [
            option for option in assert_array(selector["enum"]) if option != "agent"
        ]
    elif drift == "default":
        selector["default"] = "agent"
    else:
        schema["required"] = ["view"]
    with pytest.raises(HostGateError, match=rf"{name} {message}"):
        _validate_observation(observation)


@pytest.mark.host_mcp_sdk
@pytest.mark.host_git
@pytest.mark.skipif(not _MCP_AVAILABLE, reason="MCP extra is not installed")
def test_native_handoff_observes_project_stdio_catalog(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    suffix = ".exe" if sys.platform == "win32" else ""
    executable = Path(sys.executable).parent / f"hashmarks{suffix}"
    if not executable.is_file():
        pytest.skip("project Hashmarks console script is not installed")

    workspace = tmp_path / "repo"
    workspace.mkdir()
    subprocess.run(["git", "init", "-q", str(workspace)], check=True)
    (workspace / "owner.py").write_text(
        "def owner() -> int:\n    return 1\n",
        encoding="utf-8",
    )
    home, cache = tmp_path / "home", tmp_path / "cache"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.setenv("XDG_CACHE_HOME", str(cache))
    monkeypatch.setenv("LOCALAPPDATA", str(cache))
    monkeypatch.delenv("HASHMARKS_DISABLE_AUTO_PRUNE", raising=False)
    # A catalog-only connection should maintain the selected Git cache
    # without creating an artifact database in either profile.
    stale = default_base_snapshot(workspace, "a" * 40)
    stale.parent.mkdir(parents=True)
    stale.write_text("{}")
    os.utime(stale, (1, 1))
    observation = asyncio.run(_observe_mcp(executable, workspace, None))
    assert not stale.exists()
    assert not list(cache.rglob("artifacts.sqlite3"))
    assert not list(home.rglob("artifacts.sqlite3"))
    _validate_observation(observation)

    assert observation["server"]["name"] == "Hashmarks"
    assert tuple(row["name"] for row in observation["tools"]) == EXPECTED_TOOLS
