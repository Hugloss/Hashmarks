from __future__ import annotations

import copy
import re
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest

from hashmarks.mcp_contract import (
    MCP_BASIC_HOST_QUALIFICATION_TOOLS,
    MCP_ERROR_REASONS,
    MCP_ERROR_SCHEMA,
    MCP_PROJECTION_SCHEMA,
    MCP_READ_ONLY_ANNOTATIONS,
    MCP_SERVER_INSTRUCTIONS,
    MCP_SERVER_NAME,
    MCP_TOOL_CONTRACTS,
    MCP_TOOL_NAMES,
    McpToolContract,
    contract_summary,
    mcp_projection_instructions,
    mcp_projection_summary,
    normalize_mcp_query_surfaces,
    normalize_mcp_tool_names,
    qualification_response_schemas,
    qualify_mcp_observation,
    response_schema_for_mode,
    tool_contract,
    tool_description,
    validate_tool_response,
)

ROOT = Path(__file__).resolve().parents[1]


def _input_schema(contract: McpToolContract) -> dict[str, object]:
    properties: dict[str, object] = {
        "fixture": {"type": "string"},
        "presentation": {
            "type": "string",
            "enum": ["none", "structured", "compact", "text"],
            "default": contract.default_presentation,
        },
    }
    if contract.name == "repository_intelligence_query":
        from hashmarks.codemap.evidence_profiles import PROFILE_NAMES
        from hashmarks.codemap.repository_intelligence_query import QUERY_SURFACES

        properties["surface_name"] = {"enum": list(QUERY_SURFACES)}
        properties["profile"] = {"enum": list(PROFILE_NAMES), "default": "compact"}
    if contract.views:
        properties["view"] = {"enum": list(contract.views), "default": "normal"}
    if len(contract.response_modes) > 1:
        properties["result_mode"] = {
            "type": "string",
            "enum": list(contract.response_modes),
            "default": contract.default_response_mode,
        }
    return {
        "type": "object",
        "properties": properties,
    }


def _observation() -> dict[str, Any]:
    return {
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


def test_agent_routing_descriptions_are_plain_intent_and_bounded() -> None:
    context = tool_contract("repository_context").description
    find = tool_contract("find").description
    task = tool_contract("task_evidence").description

    for description in (context, find, task):
        assert len(description) < 220

    assert "broad repository orientation" in context
    assert "which tests are relevant" in context
    assert "use task_evidence" in context

    assert "exact path or symbol name" in find
    assert "implementation is unknown" in find
    assert "use task_evidence first" in find

    assert "Use first" in task
    assert "implementation path is unknown" in task
    assert "owning file/function" in task
    assert "relevant tests" in task
    assert "Default initial" in task
    assert "result_mode=default" in task


def test_scoped_literal_tool_description_stays_within_public_catalog_limit() -> None:
    """Agent guidance must preserve strict discovery semantics within 220 chars."""
    description = tool_contract("source_observation").description
    assert len(description) < 220
    assert "literal" in description
    assert "not regex" in description
    assert "32" in description
    assert "repository-wide absence" in description


def test_task_evidence_mcp_default_is_bounded_without_changing_core_default() -> None:
    from hashmarks.operation_contract import operation_default_mode

    contract = tool_contract("task_evidence")
    assert operation_default_mode("task_evidence") == "default"
    assert contract.default_response_mode == "initial"
    assert contract.default_response_schema == "hashmarks.task-evidence-initial.v2"
    assert "default" in contract.response_modes
    assert "initial" in contract.response_modes


@pytest.mark.parametrize(
    ("mode", "expected_schema"),
    [
        (None, "hashmarks.task-evidence-initial.v2"),
        ("initial", "hashmarks.task-evidence-initial.v2"),
        ("default", "hashmarks.task-evidence.v5"),
    ],
)
def test_task_evidence_schema_lookup_preserves_mcp_default_and_explicit_modes(
    mode: str | None, expected_schema: str
) -> None:
    assert response_schema_for_mode("task_evidence", mode) == expected_schema


def test_mcp_contract_manifest_is_deterministic_and_complete() -> None:
    first = qualify_mcp_observation(_observation())
    second = qualify_mcp_observation(copy.deepcopy(_observation()))

    assert first == second
    identity = first["contract_identity"]
    server = first["server"]
    tools = first["tools"]
    operation_contract = first["operation_contract"]
    assert isinstance(identity, str)
    assert isinstance(server, dict)
    assert isinstance(tools, list)
    assert isinstance(operation_contract, dict)
    assert first["schema"] == "hashmarks.mcp-contract.v1"
    assert operation_contract["schema"] == "hashmarks.operation-contract.v1"
    assert str(operation_contract["contract_identity"]).startswith("sha256:")
    assert first["errors"] == {
        "schema": MCP_ERROR_SCHEMA,
        "reasons": list(MCP_ERROR_REASONS),
        "recovery_authority": "consumer-owned",
    }
    assert identity.startswith("sha256:")
    assert server["name"] == MCP_SERVER_NAME
    assert server["version"] == "0.26.1"
    assert all(isinstance(row, dict) for row in tools)
    tool_rows = [row for row in tools if isinstance(row, dict)]
    assert [row["name"] for row in tool_rows] == list(MCP_TOOL_NAMES)
    assert tool_rows[5]["response_schemas"] == [
        "hashmarks.dependency-codemap.v1",
        "hashmarks.dependency-resolution-explain.v1",
        "hashmarks.dependency-resolution-delta.v3",
    ]
    assert tool_rows[5]["response_modes"] == {
        "observation": "hashmarks.dependency-codemap.v1",
        "explain": "hashmarks.dependency-resolution-explain.v1",
        "compare": "hashmarks.dependency-resolution-delta.v3",
    }
    assert tool_rows[7]["response_modes"] == {
        "default": "hashmarks.task-post-change-delta.v2"
    }

    summary = contract_summary(first)
    assert summary == {
        "schema": "hashmarks.mcp-contract.v1",
        "contract_identity": identity,
        "server_version": "0.26.1",
        "tools": list(MCP_TOOL_NAMES),
        "operation_contract_identity": operation_contract["contract_identity"],
        "error_schema": MCP_ERROR_SCHEMA,
        "error_reasons": list(MCP_ERROR_REASONS),
        "error_recovery_authority": "consumer-owned",
    }


def test_mcp_contract_summary_rejects_tampered_manifest() -> None:
    manifest = qualify_mcp_observation(_observation())
    server = manifest["server"]
    assert isinstance(server, dict)
    server["version"] = "forged"

    with pytest.raises(ValueError, match="contract identity mismatch"):
        contract_summary(manifest)


def test_mcp_contract_identity_binds_wire_schema_and_server_version() -> None:
    original = qualify_mcp_observation(_observation())

    changed_schema = _observation()
    changed_schema["tools"][0]["input_schema"]["properties"]["fixture"] = {
        "type": "integer"
    }
    schema_manifest = qualify_mcp_observation(changed_schema)

    changed_version = _observation()
    changed_version["server"]["version"] = "0.26.2"
    version_manifest = qualify_mcp_observation(changed_version)

    assert schema_manifest["contract_identity"] != original["contract_identity"]
    assert version_manifest["contract_identity"] != original["contract_identity"]


@pytest.mark.parametrize(
    ("mutation", "message"),
    [
        (
            lambda value: value["tools"].reverse(),
            "tool catalog differs",
        ),
        (
            lambda value: value["tools"][0].update({"description": "drifted"}),
            "tool description differs",
        ),
        (
            lambda value: value["tools"][0].update({"output_schema": None}),
            "output schema is unavailable",
        ),
        (
            lambda value: value["tools"][0]["annotations"].update(
                {"openWorldHint": True}
            ),
            "annotations are not read-only",
        ),
    ],
)
def test_mcp_contract_rejects_independent_catalog_drift(
    mutation: Callable[[object], object],
    message: str,
) -> None:
    observation = _observation()
    mutation(observation)
    with pytest.raises(ValueError, match=message):
        qualify_mcp_observation(observation)


@pytest.mark.parametrize(
    ("name", "mutation", "message"),
    [
        (
            "dependency_codemap",
            lambda schema: schema["properties"].pop("result_mode"),
            "result_mode schema is unavailable",
        ),
        (
            "dependency_codemap",
            lambda schema: schema["properties"]["result_mode"].update(
                {"enum": ["observation", "compare"]}
            ),
            "result_mode enum differs",
        ),
        (
            "repository_declarations",
            lambda schema: schema["properties"]["result_mode"].update(
                {"default": "explain"}
            ),
            "result_mode default differs",
        ),
        (
            "repository_declarations",
            lambda schema: schema.update({"required": ["result_mode"]}),
            "result_mode default is not omittable",
        ),
    ],
)
def test_mcp_contract_rejects_native_result_mode_schema_drift(
    name: str,
    mutation: Callable[[object], object],
    message: str,
) -> None:
    observation = _observation()
    tool = next(row for row in observation["tools"] if row["name"] == name)
    schema = tool["input_schema"]
    mutation(schema)

    with pytest.raises(ValueError, match=message):
        qualify_mcp_observation(observation)


def test_response_schema_authority_is_mode_specific() -> None:
    assert response_schema_for_mode("find") == "hashmarks.find.v2"
    assert (
        response_schema_for_mode("dependency_codemap", "observation")
        == "hashmarks.dependency-codemap.v1"
    )
    assert (
        response_schema_for_mode("dependency_codemap", "explain")
        == "hashmarks.dependency-resolution-explain.v1"
    )
    assert (
        response_schema_for_mode("dependency_codemap", "compare")
        == "hashmarks.dependency-resolution-delta.v3"
    )
    assert (
        response_schema_for_mode("repository_declarations", "explain")
        == "hashmarks.repository-declaration-explain.v1"
    )
    assert (
        response_schema_for_mode("post_change") == "hashmarks.task-post-change-delta.v2"
    )


def test_response_schema_authority_rejects_runtime_drift() -> None:
    packet = {"schema": "hashmarks.task-post-change-delta.v2", "change": "unchanged"}
    assert validate_tool_response("post_change", packet) is packet

    with pytest.raises(RuntimeError, match="response schema drift"):
        validate_tool_response(
            "post_change",
            {"schema": "hashmarks.task-post-change-delta.v1"},
        )
    with pytest.raises(RuntimeError, match="response schema drift"):
        validate_tool_response(
            "dependency_codemap",
            {"schema": "hashmarks.dependency-resolution-explain.v1"},
            result_mode="compare",
        )
    with pytest.raises(RuntimeError, match="non-object response"):
        validate_tool_response("find", ["not", "an", "object"])


def test_tool_contract_owns_response_validation() -> None:
    contract = tool_contract("post_change")
    packet = {"schema": "hashmarks.task-post-change-delta.v2"}
    assert contract.validate_response(packet) is packet

    with pytest.raises(RuntimeError, match="response schema drift"):
        contract.validate_response({"schema": "hashmarks.task-post-change-delta.v1"})


def test_mcp_server_consumes_one_contract_object_per_tool() -> None:
    source = (ROOT / "hashmarks" / "mcp_server.py").read_text(encoding="utf-8")

    assert "tool_description(" not in source
    assert "validate_tool_response(" not in source
    for name in MCP_TOOL_NAMES:
        assert source.count(f'tool_contract("{name}")') == 1
        assert f'name="{name}"' not in source
        assert f'_call_surface("{name}"' not in source


def test_host_schema_expectations_derive_from_canonical_contract() -> None:
    plain = qualification_response_schemas(MCP_BASIC_HOST_QUALIFICATION_TOOLS)
    proxy = qualification_response_schemas(
        MCP_BASIC_HOST_QUALIFICATION_TOOLS,
        name_prefix="hashmarks_",
    )

    assert plain == {
        "repository_context": "hashmarks.repository-capsule.v1",
        "find": "hashmarks.find.v2",
    }
    assert proxy == {
        "hashmarks_repository_context": "hashmarks.repository-capsule.v1",
        "hashmarks_find": "hashmarks.find.v2",
    }


def test_mcp_tool_projection_is_canonical_order_and_identity_bound() -> None:
    canonical: dict[str, object] = {
        "contract_identity": "sha256:canonical",
    }
    assert normalize_mcp_tool_names(["task_evidence", "find"]) == (
        "find",
        "task_evidence",
    )
    summary = mcp_projection_summary(
        canonical,
        ("task_evidence",),
    )
    assert summary["schema"] == MCP_PROJECTION_SCHEMA
    assert summary["source_contract_identity"] == "sha256:canonical"
    assert summary["tools"] == ["task_evidence"]
    assert str(summary["projection_identity"]).startswith("sha256:")
    assert "task_evidence" in str(summary["instructions"])
    assert "intentionally withheld" in str(summary["instructions"])

    changed = mcp_projection_summary(canonical, ("find",))
    assert changed["projection_identity"] != summary["projection_identity"]


def test_restricted_projection_intent_hints_use_only_canonical_selected_tools() -> None:
    # A projected server may expose less than the full catalog. Its discovery
    # hints must never instruct the model to invoke a deliberately hidden tool.
    broad = mcp_projection_instructions(("repository_context",))
    assert "repository_context: Use for broad repository orientation only" in broad
    assert "task_evidence" not in broad
    assert "source_observation" not in broad

    task = mcp_projection_instructions(("task_evidence",))
    assert (
        "task_evidence: " + tool_description("task_evidence").split(". ", 1)[0] in task
    )
    assert "repository_context:" not in task
    assert "find:" not in task

    selected = mcp_projection_instructions(
        ("task_evidence", "find", "source_observation")
    )
    assert "find: Use when you already know an exact path" in selected
    assert "task_evidence: Use first when behavior is described" in selected
    assert "source_observation: Observe literals" in selected
    assert "repository_context:" not in selected
    assert selected == mcp_projection_instructions(
        ("source_observation", "find", "task_evidence")
    )
    # Default catalog is intentionally untouched: this is opt-in projection
    # discovery, not a new default routing policy or additional MCP tool.
    assert mcp_projection_instructions(MCP_TOOL_NAMES) == MCP_SERVER_INSTRUCTIONS


def test_all_selected_specialist_tools_share_canonical_intent_source() -> None:
    # A narrow specialist projection must not lose discovery semantics simply
    # because its tool was not in a separately maintained core-tool shortlist.
    selected = (
        "structural_locality",
        "navigation_profile",
        "repository_findings",
        "repository_declarations",
        "dependency_codemap",
    )
    observed = mcp_projection_instructions(selected)
    canonical = normalize_mcp_tool_names(selected)
    for name in canonical:
        first_sentence = tool_description(name).split(". ", 1)[0].rstrip(".")
        assert f"{name}: {first_sentence}." in observed
    assert observed == mcp_projection_instructions(tuple(reversed(selected)))
    assert "task_evidence:" not in observed
    assert "find:" not in observed
    assert "intentional" in observed

    summary = mcp_projection_summary(
        {"contract_identity": "sha256:canonical"}, selected
    )
    assert summary["tools"] == list(canonical)
    assert summary["instructions"] == observed
    assert summary["source_contract_identity"] == "sha256:canonical"
    assert str(summary["projection_identity"]).startswith("sha256:")
    assert mcp_projection_instructions(MCP_TOOL_NAMES) == MCP_SERVER_INSTRUCTIONS


def test_mcp_query_surface_projection_is_canonical_and_identity_bound() -> None:
    canonical: dict[str, object] = {"contract_identity": "sha256:canonical"}

    assert normalize_mcp_query_surfaces(["verification-explanation", "freshness"]) == (
        "verification-explanation",
        "freshness",
    )
    summary = mcp_projection_summary(
        canonical,
        ("repository_intelligence_query",),
        query_surfaces=("verification-explanation",),
    )
    assert summary["tools"] == ["repository_intelligence_query"]
    assert summary["repository_intelligence_query_surfaces"] == [
        "verification-explanation"
    ]
    assert "verification-explanation" in str(summary["instructions"])
    assert str(summary["projection_identity"]).startswith("sha256:")

    changed = mcp_projection_summary(
        canonical,
        ("repository_intelligence_query",),
        query_surfaces=("freshness",),
    )
    assert changed["projection_identity"] != summary["projection_identity"]


def test_mcp_query_surface_projection_rejects_invalid_authority() -> None:
    canonical: dict[str, object] = {"contract_identity": "sha256:canonical"}

    with pytest.raises(ValueError, match="at least one surface"):
        normalize_mcp_query_surfaces([])
    with pytest.raises(ValueError, match="duplicate surfaces"):
        normalize_mcp_query_surfaces(["freshness", "freshness"])
    with pytest.raises(ValueError, match="unknown"):
        normalize_mcp_query_surfaces(["not-a-surface"])
    with pytest.raises(ValueError, match="requires repository_intelligence_query"):
        mcp_projection_summary(
            canonical,
            ("find",),
            query_surfaces=("freshness",),
        )


def test_projection_identity_and_instructions_use_the_same_surface_selection() -> None:
    class ChangingSurfaces(list[str]):
        def __iter__(self) -> Iterator[str]:
            yield from super().__iter__()
            self[:] = ["snapshot"]

    canonical: dict[str, object] = {"contract_identity": "sha256:example"}
    tools = ("repository_intelligence_query",)
    requested = ChangingSurfaces(["freshness"])
    observed = mcp_projection_summary(canonical, tools, query_surfaces=requested)
    assert requested == ["snapshot"]
    assert observed == mcp_projection_summary(
        canonical, tools, query_surfaces=("freshness",)
    )


def test_explicit_all_surfaces_preserves_the_projection_identity_distinction() -> None:
    canonical: dict[str, object] = {"contract_identity": "sha256:example"}
    implicit = mcp_projection_summary(canonical, MCP_TOOL_NAMES)
    surfaces = normalize_mcp_query_surfaces(None)
    explicit = mcp_projection_summary(
        canonical, MCP_TOOL_NAMES, query_surfaces=surfaces
    )
    assert implicit["instructions"] == MCP_SERVER_INSTRUCTIONS
    assert "repository_intelligence_query_surfaces" not in implicit
    assert explicit["repository_intelligence_query_surfaces"] == list(surfaces)
    assert explicit["projection_identity"] != implicit["projection_identity"]


def test_query_surface_projection_does_not_change_legacy_tool_projection() -> None:
    canonical: dict[str, object] = {"contract_identity": "sha256:canonical"}
    legacy = mcp_projection_summary(canonical, ("task_evidence",))

    assert "repository_intelligence_query_surfaces" not in legacy
    assert mcp_projection_instructions(MCP_TOOL_NAMES) == MCP_SERVER_INSTRUCTIONS


def test_mcp_tool_projection_rejects_empty_duplicate_and_unknown_tools() -> None:
    with pytest.raises(ValueError, match="at least one"):
        normalize_mcp_tool_names([])
    with pytest.raises(ValueError, match="duplicate"):
        normalize_mcp_tool_names(["find", "find"])
    with pytest.raises(ValueError, match="unknown"):
        normalize_mcp_tool_names(["not-a-tool"])


def test_full_projection_preserves_canonical_server_instructions() -> None:
    assert mcp_projection_instructions(MCP_TOOL_NAMES) == MCP_SERVER_INSTRUCTIONS


def test_public_readme_lists_exact_canonical_mcp_tool_catalog() -> None:
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    tool_section = readme.split("## MCP server for coding agents", 1)[1].split(
        "### From exploratory grep to qualified evidence", 1
    )[0]
    documented = re.findall(r"^\| `([a-z_]+)` \|", tool_section, re.MULTILINE)
    assert documented == list(MCP_TOOL_NAMES)


@pytest.mark.parametrize("stage", ["listing", "summary"])
def test_current_catalog_always_closes_server_on_failure(stage: str) -> None:
    from unittest.mock import AsyncMock, Mock, patch

    from hashmarks.mcp_launch import current_contract_summary

    server = Mock()
    server.list_tools = AsyncMock(return_value=[])
    if stage == "listing":
        server.list_tools.side_effect = ValueError(stage)
    with (
        patch("hashmarks.mcp_server.build_server", return_value=server),
        patch("hashmarks.mcp_sdk_server.close_sdk_server") as close,
        patch(
            "hashmarks.mcp_launch.contract_from_tool_models",
            side_effect=ValueError("summary"),
        ),
        pytest.raises(ValueError, match=stage),
    ):
        current_contract_summary()
    close.assert_called_once_with(server)


def test_retained_post_change_order_is_discoverable_in_selected_catalog() -> None:
    description = tool_contract("post_change").description
    assert "before another request advances the retained generation" in description
    assert "retained initial/ref or full v5" in description
    assert len(description) < 220
    assert (
        "before another request advances the retained generation"
        in mcp_projection_instructions(("post_change", "change_impact"))
    )
    assert (
        "post_change before any call advances the generation" in MCP_SERVER_INSTRUCTIONS
    )
