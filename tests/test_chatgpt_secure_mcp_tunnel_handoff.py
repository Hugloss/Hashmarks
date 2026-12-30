from __future__ import annotations

import asyncio
import importlib.util
import os
import subprocess
import sys
from collections.abc import Callable
from copy import deepcopy
from pathlib import Path
from unittest import mock

import pytest
from contract_assertions import assert_array, assert_object, assert_records

from hashmarks.codemap.cache_locations import default_base_snapshot
from hashmarks.codemap.evidence_profiles import PROFILE_NAMES
from hashmarks.codemap.repository_intelligence_query import QUERY_SURFACES
from hashmarks.evidence_presentation import FORMATS
from hashmarks.mcp_contract import (
    MCP_AVAILABLE_TOOL_NAMES,
    MCP_OPTIONAL_PROJECTION_SCHEMA,
    MCP_READ_ONLY_ANNOTATIONS,
    MCP_SERVER_INSTRUCTIONS,
    MCP_SERVER_NAME,
    MCP_TOOL_CONTRACTS,
    MCP_TOOL_NAMES,
    McpToolContract,
    mcp_projection_instructions,
    mcp_query_surface_description,
    tool_model_observation,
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


def _projected_catalog(
    canonical: dict[str, object],
    tools: tuple[str, ...],
    surfaces: tuple[str, ...] | None = None,
) -> dict[str, object]:
    result = deepcopy(canonical)
    assert_object(result["server"])["instructions"] = mcp_projection_instructions(
        tools, query_surfaces=surfaces
    )
    rows = [row for row in assert_records(result["tools"]) if row["name"] in tools]
    result["tools"] = rows
    if surfaces is not None:
        query = next(
            row for row in rows if row["name"] == "repository_intelligence_query"
        )
        query["description"] = mcp_query_surface_description(surfaces)
        selector = assert_object(
            assert_object(assert_object(query["input_schema"])["properties"])[
                "surface_name"
            ]
        )
        del selector["enum"]
        if len(surfaces) == 1:
            selector["const"] = surfaces[0]
        else:
            selector["enum"] = list(surfaces)
    return result


def _projected_receipt(
    workspace: Path,
    canonical: dict[str, object],
    projected: dict[str, object] | None,
    tools: tuple[str, ...] | None,
    surfaces: tuple[str, ...] | None = None,
) -> dict[str, object]:
    return build_handoff(
        executable=workspace / "hashmarks",
        workspace=workspace,
        state_dir=workspace / "state",
        implementation={"version": "hashmarks version 0.26.1"},
        observation=canonical,
        projected_observation=projected,
        tool_names=tools,
        query_surfaces=surfaces,
    )


def test_explicit_handoff_preserves_canonical_identity_and_observed_projection(
    tmp_path: Path,
) -> None:
    canonical = _observation()
    projected = _projected_catalog(canonical, ("find", "task_evidence"))
    legacy = _projected_receipt(tmp_path, canonical, None, None)
    receipt = _projected_receipt(
        tmp_path, canonical, projected, ("task_evidence", "find")
    )
    assert "mcp_projection" not in legacy and "canonical_mcp" not in legacy
    assert receipt["mcp"] == projected and receipt["canonical_mcp"] == canonical
    assert receipt["mcp_contract"] == legacy["mcp_contract"]
    assert receipt["authority"] == legacy["authority"]
    summary = assert_object(receipt["mcp_projection"])
    assert summary["schema"] == "hashmarks.mcp-projection.v1"
    assert (
        summary["source_contract_identity"]
        == assert_object(receipt["mcp_contract"])["contract_identity"]
    )
    assert summary["tools"] == ["find", "task_evidence"]
    assert str(summary["projection_identity"]).startswith("sha256:")
    assert assert_array(receipt["mcp_command_argv"])[-4:] == [
        "--tool",
        "find",
        "--tool",
        "task_evidence",
    ]


@pytest.mark.parametrize(
    "surfaces", [("freshness",), ("freshness", "snapshot"), QUERY_SURFACES]
)
def test_explicit_query_surface_handoff(
    tmp_path: Path, surfaces: tuple[str, ...]
) -> None:
    canonical = _observation()
    tools = ("find", "repository_intelligence_query")
    projected = _projected_catalog(canonical, tools, surfaces)
    receipt = _projected_receipt(
        tmp_path, canonical, projected, tools, tuple(reversed(surfaces))
    )
    summary = assert_object(receipt["mcp_projection"])
    assert summary["repository_intelligence_query_surfaces"] == list(surfaces)
    assert receipt["mcp"] == projected
    assert assert_array(receipt["mcp_command_argv"])[-2:] == [
        "--query-surface",
        surfaces[-1],
    ]


@pytest.mark.parametrize("mutation", ["extra", "missing", "order", "foreign"])
def test_projection_rejects_inventory_drift(tmp_path: Path, mutation: str) -> None:
    canonical = _observation()
    tools = ("find", "task_evidence")
    projected = _projected_catalog(canonical, tools)
    rows = assert_records(projected["tools"])
    if mutation == "extra":
        projected["tools"] = [*rows, assert_records(canonical["tools"])[0]]
    elif mutation == "missing":
        projected["tools"] = rows[:-1]
    elif mutation == "order":
        projected["tools"] = list(reversed(rows))
    else:
        projected = _projected_catalog(canonical, ("find", "post_change"))
    with pytest.raises(HostGateError, match="projected"):
        _projected_receipt(tmp_path, canonical, projected, tools)


@pytest.mark.parametrize(
    "mutation",
    [
        "instructions",
        "version",
        "protocol",
        "annotations",
        "input",
        "output",
        "description",
    ],
)
def test_projection_rejects_catalog_field_drift(tmp_path: Path, mutation: str) -> None:
    canonical = _observation()
    tools = ("find", "task_evidence")
    projected = _projected_catalog(canonical, tools)
    rows = assert_records(projected["tools"])
    if mutation == "instructions":
        assert_object(projected["server"])["instructions"] = "foreign"
    elif mutation == "version":
        assert_object(projected["server"])["version"] = "0.0.1"
    elif mutation == "protocol":
        projected["protocol_version"] = "0"
    elif mutation == "annotations":
        assert_object(rows[0]["annotations"])["readOnlyHint"] = False
    elif mutation == "input":
        assert_object(rows[0]["input_schema"])["required"] = ["presentation"]
    elif mutation == "output":
        assert_object(rows[0]["output_schema"])["type"] = "string"
    else:
        rows[0]["description"] = "drifted"
    with pytest.raises(HostGateError, match="projected"):
        _projected_receipt(tmp_path, canonical, projected, tools)


@pytest.mark.parametrize(
    "mutation", ["surface", "both", "missing", "description", "other-schema"]
)
def test_query_projection_rejects_selector_or_schema_drift(
    tmp_path: Path, mutation: str
) -> None:
    canonical = _observation()
    tools = ("repository_intelligence_query",)
    surfaces = ("freshness",)
    projected = _projected_catalog(canonical, tools, surfaces)
    row = assert_records(projected["tools"])[0]
    props = assert_object(assert_object(row["input_schema"])["properties"])
    selector = assert_object(props["surface_name"])
    if mutation == "surface":
        selector["const"] = "snapshot"
    elif mutation == "both":
        selector["enum"] = ["freshness"]
    elif mutation == "missing":
        del props["surface_name"]
    elif mutation == "description":
        row["description"] = "foreign"
    else:
        assert_object(props["profile"])["default"] = "foreign"
    with pytest.raises(HostGateError, match="projected query"):
        _projected_receipt(tmp_path, canonical, projected, tools, surfaces)


@pytest.mark.parametrize(
    ("tools", "surfaces"),
    [
        ((), None),
        (("unknown",), None),
        (("find", "find"), None),
        (("find",), ("freshness",)),
        (("repository_intelligence_query",), ()),
        (("repository_intelligence_query",), ("unknown",)),
        (("repository_intelligence_query",), ("freshness", "freshness")),
    ],
)
def test_invalid_projection_fails_before_identity_or_process_launch(
    tmp_path: Path, tools: tuple[str, ...], surfaces: tuple[str, ...] | None
) -> None:
    with mock.patch(
        "scripts.host_qualification.chatgpt_secure_mcp_tunnel_handoff._implementation_identity"
    ) as identity:
        with pytest.raises(HostGateError):
            asyncio.run(
                qualify_handoff(
                    executable=tmp_path / "hashmarks",
                    workspace=tmp_path,
                    state_dir=None,
                    source_root=None,
                    tool_names=tools,
                    query_surfaces=surfaces,
                )
            )
        identity.assert_not_called()


def test_handoff_snapshots_selection_before_async_observation(tmp_path: Path) -> None:
    canonical = _observation()
    requested_tools = ["repository_intelligence_query", "find"]
    requested_surfaces = ["freshness"]
    expected_tools = ("find", "repository_intelligence_query")
    expected_surfaces = ("freshness",)
    selected = _projected_catalog(canonical, expected_tools, expected_surfaces)

    async def observe(*_args: object, **kwargs: object) -> dict[str, object]:
        if not kwargs:
            requested_tools[:] = ["post_change"]
            requested_surfaces[:] = ["snapshot"]
            return canonical
        assert kwargs == {
            "tool_names": expected_tools,
            "query_surfaces": expected_surfaces,
        }
        return selected

    with (
        mock.patch(
            "scripts.host_qualification.chatgpt_secure_mcp_tunnel_handoff._implementation_identity",
            return_value={"version": "hashmarks version 0.26.1"},
        ),
        mock.patch(
            "scripts.host_qualification.chatgpt_secure_mcp_tunnel_handoff._observe_mcp",
            side_effect=observe,
        ),
    ):
        receipt = asyncio.run(
            qualify_handoff(
                executable=tmp_path / "hashmarks",
                workspace=tmp_path,
                state_dir=None,
                source_root=None,
                tool_names=requested_tools,
                query_surfaces=requested_surfaces,
            )
        )
    assert assert_object(receipt["mcp_projection"])["tools"] == list(expected_tools)
    assert assert_object(receipt["mcp_projection"])[
        "repository_intelligence_query_surfaces"
    ] == list(expected_surfaces)


def test_projection_cannot_be_forged_without_exact_separate_observation(
    tmp_path: Path,
) -> None:
    canonical = _observation()
    projected = _projected_catalog(canonical, ("find",))
    with pytest.raises(HostGateError, match="independent projected observation"):
        _projected_receipt(tmp_path, canonical, None, ("find",))
    with pytest.raises(HostGateError, match="independent projected observation"):
        _projected_receipt(tmp_path, canonical, projected, None)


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
    from mcp.client.stdio import stdio_client

    with mock.patch("mcp.client.stdio.stdio_client", wraps=stdio_client) as launch:
        observation = asyncio.run(_observe_mcp(executable, workspace, None))
    # Native subprocess logging must use the current live descriptor, never
    # the SDK's default bound when an earlier test imported the module.
    launch.assert_called_once()
    errlog = launch.call_args.kwargs["errlog"]
    assert errlog is sys.stderr and errlog.fileno() >= 0
    assert not stale.exists()
    assert not list(cache.rglob("artifacts.sqlite3"))
    assert not list(home.rglob("artifacts.sqlite3"))
    _validate_observation(observation)

    assert observation["server"]["name"] == "Hashmarks"
    assert tuple(row["name"] for row in observation["tools"]) == EXPECTED_TOOLS


@pytest.mark.host_mcp_sdk
@pytest.mark.skipif(not _MCP_AVAILABLE, reason="MCP extra is not installed")
@pytest.mark.parametrize(
    "tools,surfaces",
    [
        (("task_evidence", "find"), None),
        (("repository_intelligence_query", "find"), ("freshness",)),
        (("repository_intelligence_query",), ("snapshot", "freshness")),
    ],
)
def test_projected_native_handoff(
    tmp_path: Path, tools: tuple[str, ...], surfaces: tuple[str, ...] | None
) -> None:
    suffix = ".exe" if sys.platform == "win32" else ""
    executable = Path(sys.executable).parent / f"hashmarks{suffix}"
    if not executable.is_file():
        pytest.skip("project Hashmarks console script is not installed")
    workspace = tmp_path / "repo"
    workspace.mkdir()
    (workspace / "owner.py").write_text("def owner(): return 1\n", encoding="utf-8")
    receipt = asyncio.run(
        qualify_handoff(
            executable=executable,
            workspace=workspace,
            state_dir=tmp_path / "state",
            source_root=None,
            tool_names=tools,
            query_surfaces=surfaces,
        )
    )
    projection = assert_object(receipt["mcp_projection"])
    assert projection["tools"] == [name for name in MCP_TOOL_NAMES if name in tools]
    assert len(assert_records(assert_object(receipt["canonical_mcp"])["tools"])) == len(
        EXPECTED_TOOLS
    )
    observed = assert_object(receipt["mcp"])
    assert [row["name"] for row in assert_records(observed["tools"])] == projection[
        "tools"
    ]
    assert (
        assert_object(observed["server"])["instructions"] == projection["instructions"]
    )


@pytest.fixture
def optional_catalogs(
    tmp_path: Path,
) -> tuple[dict[str, object], dict[str, object], dict[str, object]]:
    """Use an actual installed SDK tool model in the otherwise synthetic contract fixture."""
    pytest.importorskip("mcp")
    from hashmarks.mcp_sdk_server import close_sdk_server
    from hashmarks.mcp_server import build_server

    server = build_server(tmp_path, state_dir=tmp_path / "state", tool_names=("tests",))
    try:
        (tool,) = asyncio.run(server.list_tools())
        raw = tool_model_observation(tool)
        assert tool.annotations is not None
        raw["annotations"] = tool.annotations.model_dump(mode="json", by_alias=True)
    finally:
        close_sdk_server(server)
    canonical = _observation()
    optional = _projected_catalog(canonical, ("tests",))
    optional["tools"] = [raw]
    projected = _projected_catalog(canonical, ("find", "tests"))
    projected["tools"] = [*assert_records(projected["tools"]), deepcopy(raw)]
    return canonical, optional, projected


def _optional_receipt(
    workspace: Path,
    canonical: dict[str, object],
    optional: dict[str, object] | None,
    projected: dict[str, object] | None,
    *,
    selected: tuple[str, ...] | None = ("tests", "find"),
) -> dict[str, object]:
    return build_handoff(
        executable=workspace / "hashmarks",
        workspace=workspace,
        state_dir=workspace / "state",
        implementation={"version": "hashmarks version 0.26.1"},
        observation=canonical,
        projected_observation=projected,
        optional_observation=optional,
        tool_names=selected,
    )


@pytest.mark.host_mcp_sdk
def test_optional_handoff_requires_independent_reference(
    tmp_path: Path,
    optional_catalogs: tuple[dict[str, object], dict[str, object], dict[str, object]],
) -> None:
    canonical, optional, projected = optional_catalogs
    legacy = _projected_receipt(tmp_path, canonical, None, None)
    receipt = _optional_receipt(tmp_path, canonical, optional, projected)
    assert receipt["schema"] == "hashmarks.chatgpt-secure-mcp-tunnel-handoff.v2"
    assert legacy["schema"] == "hashmarks.chatgpt-secure-mcp-tunnel-handoff.v1"
    assert "optional_mcp" not in legacy
    assert receipt["canonical_mcp"] == canonical and receipt["mcp"] == projected
    assert receipt["optional_mcp"] == optional
    assert receipt["mcp_contract"] == legacy["mcp_contract"]
    projection = assert_object(receipt["mcp_projection"])
    assert projection["schema"] == MCP_OPTIONAL_PROJECTION_SCHEMA
    assert projection["tools"] == ["find", "tests"]
    assert assert_records(projection["optional_tool_contracts"])[0]["name"] == "tests"
    with pytest.raises(HostGateError, match="independent optional-only observation"):
        _optional_receipt(tmp_path, canonical, None, projected)
    with pytest.raises(
        HostGateError, match="optional observation requires an explicit projection"
    ):
        _optional_receipt(tmp_path, canonical, optional, None, selected=None)
    legacy_projected = _projected_catalog(canonical, ("find",))
    with pytest.raises(HostGateError, match="independent optional-only observation"):
        _optional_receipt(
            tmp_path, canonical, optional, legacy_projected, selected=("find",)
        )


@pytest.mark.host_mcp_sdk
@pytest.mark.parametrize(
    "drift", ["instructions", "version", "protocol", "missing", "extra"]
)
def test_optional_reference_rejects_identity_or_inventory_drift(
    tmp_path: Path,
    optional_catalogs: tuple[dict[str, object], dict[str, object], dict[str, object]],
    drift: str,
) -> None:
    canonical, optional, projected = optional_catalogs
    if drift == "instructions":
        assert_object(optional["server"])["instructions"] = "foreign"
    elif drift == "version":
        assert_object(optional["server"])["version"] = "0.0.0"
    elif drift == "protocol":
        optional["protocol_version"] = "foreign"
    elif drift == "missing":
        optional["tools"] = []
    else:
        optional["tools"] = [
            *assert_records(optional["tools"]),
            assert_records(canonical["tools"])[0],
        ]
    with pytest.raises(HostGateError, match="projected"):
        _optional_receipt(tmp_path, canonical, optional, projected)


@pytest.mark.host_mcp_sdk
@pytest.mark.parametrize(
    "drift",
    [
        "readonly",
        "readonly-int",
        "annotation-extra",
        "description",
        "mode",
        "limit",
        "output",
        "query-enum",
        "query-max",
        "limit-maximum",
        "presentation-type",
        "extra-property",
        "output-narrow",
        "depth-bool",
    ],
)
def test_optional_reference_qualifies_declared_contract_even_if_both_observations_drift(
    tmp_path: Path,
    optional_catalogs: tuple[dict[str, object], dict[str, object], dict[str, object]],
    drift: str,
) -> None:
    canonical, optional, projected = optional_catalogs
    row = assert_records(optional["tools"])[0]
    properties = assert_object(assert_object(row["input_schema"])["properties"])
    property_drifts = {
        "mode": ("result_mode", {"default": "default"}),
        "query-enum": ("query", {"enum": ["only-this-member"]}),
        "query-max": ("query", {"maxLength": 1}),
        "limit-maximum": ("limit", {"maximum": 1}),
        "presentation-type": ("presentation", {"type": "boolean"}),
        "depth-bool": ("max_depth", {"minimum": True}),
    }
    annotation_drifts = {
        "readonly": {"readOnlyHint": False},
        "readonly-int": {"readOnlyHint": 1},
        "annotation-extra": {"foreignHint": True},
    }
    if drift in property_drifts:
        field, patch = property_drifts[drift]
        assert_object(properties[field]).update(patch)
    elif drift in annotation_drifts:
        assert_object(row["annotations"]).update(annotation_drifts[drift])
    elif drift == "description":
        row["description"] = "foreign"
    elif drift == "limit":
        assert_object(assert_array(assert_object(properties["limit"])["anyOf"])[0])[
            "maximum"
        ] = 51
    elif drift == "extra-property":
        properties["title"] = {"type": "string"}
    elif drift == "output-narrow":
        assert_object(row["output_schema"])["additionalProperties"] = False
    else:
        assert_object(row["output_schema"])["type"] = "array"
    projected["tools"] = [assert_records(projected["tools"])[0], deepcopy(row)]
    with pytest.raises(HostGateError, match="projected optional catalog"):
        _optional_receipt(tmp_path, canonical, optional, projected)


@pytest.mark.host_mcp_sdk
def test_optional_selected_row_requires_exact_optional_reference(
    tmp_path: Path,
    optional_catalogs: tuple[dict[str, object], dict[str, object], dict[str, object]],
) -> None:
    canonical, optional, projected = optional_catalogs
    # Input titles are SDK metadata, not operation selectors; complete observed
    # row equality still rejects a changed selected catalog even when a native
    # selector alone would accept its schema.
    row = assert_records(projected["tools"])[1]
    assert_object(row["input_schema"])["title"] = "foreign"
    with pytest.raises(HostGateError, match="projected catalog differs"):
        _optional_receipt(tmp_path, canonical, optional, projected)


@pytest.mark.host_mcp_sdk
def test_optional_handoff_snapshots_selection_before_three_observations(
    tmp_path: Path,
    optional_catalogs: tuple[dict[str, object], dict[str, object], dict[str, object]],
) -> None:
    canonical, optional, projected = optional_catalogs
    requested = ["tests", "find"]
    calls: list[dict[str, object]] = []

    async def observe(*_args: object, **kwargs: object) -> dict[str, object]:
        calls.append(kwargs)
        if not kwargs:
            requested[:] = ["post_change"]
            return canonical
        if kwargs == {"tool_names": ("tests",)}:
            return optional
        assert kwargs == {"tool_names": ("find", "tests"), "query_surfaces": None}
        return projected

    with (
        mock.patch(
            "scripts.host_qualification.chatgpt_secure_mcp_tunnel_handoff._implementation_identity",
            return_value={"version": "hashmarks version 0.26.1"},
        ),
        mock.patch(
            "scripts.host_qualification.chatgpt_secure_mcp_tunnel_handoff._observe_mcp",
            side_effect=observe,
        ),
    ):
        receipt = asyncio.run(
            qualify_handoff(
                executable=tmp_path / "hashmarks",
                workspace=tmp_path,
                state_dir=None,
                source_root=None,
                tool_names=requested,
            )
        )
    assert calls == [
        {},
        {"tool_names": ("tests",)},
        {"tool_names": ("find", "tests"), "query_surfaces": None},
    ]
    assert receipt["optional_mcp"] == optional and receipt["mcp"] == projected


@pytest.mark.host_mcp_sdk
@pytest.mark.skipif(not _MCP_AVAILABLE, reason="MCP extra is not installed")
@pytest.mark.parametrize(
    "tools,surfaces",
    [
        (("tests",), None),
        (("tests", "find"), None),
        (("tests", "repository_intelligence_query"), ("freshness",)),
    ],
)
def test_optional_native_handoff_observes_reference_and_selected_catalogs(
    tmp_path: Path, tools: tuple[str, ...], surfaces: tuple[str, ...] | None
) -> None:
    suffix = ".exe" if sys.platform == "win32" else ""
    executable = Path(sys.executable).parent / f"hashmarks{suffix}"
    if not executable.is_file():
        pytest.skip("project Hashmarks console script is not installed")
    workspace = tmp_path / "repo"
    workspace.mkdir()
    (workspace / "owner.py").write_text("def owner(): return 1\n", encoding="utf-8")
    receipt = asyncio.run(
        qualify_handoff(
            executable=executable,
            workspace=workspace,
            state_dir=tmp_path / "state",
            source_root=None,
            tool_names=tools,
            query_surfaces=surfaces,
        )
    )
    projection = assert_object(receipt["mcp_projection"])
    assert receipt["schema"] == "hashmarks.chatgpt-secure-mcp-tunnel-handoff.v2"
    assert projection["schema"] == MCP_OPTIONAL_PROJECTION_SCHEMA
    assert projection["tools"] == [
        name for name in MCP_AVAILABLE_TOOL_NAMES if name in tools
    ]
    assert len(assert_records(assert_object(receipt["canonical_mcp"])["tools"])) == 15
    (reference,) = assert_records(assert_object(receipt["optional_mcp"])["tools"])
    assert reference["name"] == "tests"
    rows = assert_records(assert_object(receipt["mcp"])["tools"])
    assert rows[-1] == reference
    assert [row["name"] for row in rows] == projection["tools"]
