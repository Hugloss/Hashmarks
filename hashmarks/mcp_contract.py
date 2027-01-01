from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, cast

from .evidence_presentation import (
    FORMATS,
    presentation_source_identities,
    presentation_source_identity,
    validate_presentation,
)
from .operation_contract import (
    FIND_QUERY_HELP,
    MAX_DEPTH_HELP,
    PRESENTATION_HELP,
    TASK_BUDGET_HELP,
    TASK_LIMIT_HELP,
    TASK_MODE_HELP,
    TASK_ROLE_HELP,
    TEST_NAVIGATION_DEFAULT_LIMIT,
    operation_contract_manifest,
    operation_default_mode,
    operation_description,
    operation_modes,
    operation_schema,
    require_registered_operation,
    validate_operation_response,
)

if TYPE_CHECKING:
    from collections.abc import Sequence


MCP_CONTRACT_SCHEMA = "hashmarks.mcp-contract.v1"
MCP_PROJECTION_SCHEMA = "hashmarks.mcp-projection.v1"
MCP_OPTIONAL_PROJECTION_SCHEMA = "hashmarks.mcp-projection.v2"
MCP_TEST_NAVIGATION_MAX_DEPTH = 12
MCP_TEST_NAVIGATION_MAX_LIMIT = 50
MCP_MAX_QUERY_CHARS = 8_192
MCP_TEST_NAVIGATION_LIMIT_HELP = (
    f"maximum displayed test-path witnesses (navigation mode only, default "
    f"{TEST_NAVIGATION_DEFAULT_LIMIT}, up to {MCP_TEST_NAVIGATION_MAX_LIMIT}); "
    "use result_mode=default for the full observed path lists"
)
MCP_AGENT_VIEW_SCHEMA = "hashmarks.mcp-agent-view.v1"
MCP_AGENT_BRIEF_SCHEMA = "hashmarks.mcp-agent-brief.v1"
MCP_TASK_VIEWS = ("normal", "first_look", "source", "agent", "brief")
MCP_POST_CHANGE_VIEWS = ("normal", "changes", "agent", "brief")
MCP_AGENT_VIEW_HELP = (
    f"agent wraps the unchanged native result in {MCP_AGENT_VIEW_SCHEMA}; bounded qualified locators "
    "and exact next_reference (or null) are readable in structuredContent; pass next_reference "
    "unchanged as previous_evidence on the same server; brief returns only the same "
    "qualified view, bounded source/plan/test witnesses and reference in both channels, not a portable native packet"
)
MCP_ERROR_SCHEMA = "hashmarks.mcp-error.v1"
MCP_ERROR_REASONS = (
    "invalid-request",
    "stale-or-foreign-evidence",
    "continuity-mismatch",
    "unsupported-semantic",
    "transient-race-exhausted",
)
MCP_ERROR_RECOVERY_AUTHORITY = "consumer-owned"
MCP_SERVER_NAME = "Hashmarks"
MCP_SERVER_DESCRIPTION = (
    "Semantic read-only repository intelligence for behavior localization, "
    "ownership, impact, freshness, and verification evidence"
)
MCP_SERVER_INSTRUCTIONS = (
    "Hashmarks is the semantic repository-intelligence layer, not a text-search shortcut. "
    "For a task asking where behavior is implemented, which file or function owns it, "
    "what should be inspected next, or what tests are relevant when the exact "
    "implementation path is not already known, call task_evidence before exploratory "
    "grep, glob, or read. Its MCP default includes readable initial evidence in text "
    "and the bounded lossless initial packet in structuredContent. "
    f"{TASK_MODE_HELP} Task inputs use token_budget for the {TASK_BUDGET_HELP}, "
    f"per_role for the {TASK_ROLE_HELP} and limit for the {TASK_LIMIT_HELP}. "
    f"The presentation option can {PRESENTATION_HELP}. "
    "view=first_look shortens text only to qualified locators. "
    f"For task_evidence and post_change, view={MCP_AGENT_VIEW_HELP}. "
    "Choose view=brief for a coding decision when no portable native packet is needed. "
    "Use view=source (forces result_mode=default) "
    "for admitted source and structural_locality view=calls (forces default) for direct calls. Request "
    "result_mode=default only when the complete v5 packet is needed. task_evidence can "
    "separate supporting retrieval from ownership "
    "authority, resolve a unique owner when admissible, preserve ambiguity when it cannot, "
    "return bounded source evidence or an exact next-read, identify relevant test evidence "
    "and a verification plan, and report freshness. Prefer that semantic reduction over "
    "reconstructing ownership from repeated native search/read calls. For exact literal "
    "occurrences within already known paths, use source_observation with an explicit "
    "bounded member scope; literals mode observes up to eight distinct exact strings "
    "using one stable source read per member, not regex or repository-wide search. "
    "Use native read for "
    "a unique known path, a targeted next-read, or a source body needed for editing. For "
    "a known exact symbol whose path is unknown, use find. After edits, pass a retained "
    "reference to post_change before any call advances the generation; use change_impact independently. "
    "Caller-visible tool failures carry "
    "hashmarks.mcp-error.v1 JSON with consumer-owned recovery. Hashmarks does not replace "
    "editing, shell, tests, or git."
)
MCP_READ_ONLY_ANNOTATIONS = {
    "readOnlyHint": True,
    "destructiveHint": False,
    "idempotentHint": True,
    "openWorldHint": False,
}


@dataclass(frozen=True)
class McpToolContract:
    name: str
    description: str
    operation: str
    mcp_default_mode: str | None = None

    def __post_init__(self) -> None:
        require_registered_operation(self.operation)
        if (
            self.mcp_default_mode is not None
            and self.mcp_default_mode not in operation_modes(self.operation)
        ):
            raise ValueError(
                f"unsupported MCP default mode for {self.operation}: "
                f"{self.mcp_default_mode}"
            )

    @property
    def views(self) -> tuple[str, ...]:
        if self.operation == "task_evidence":
            return MCP_TASK_VIEWS
        if self.operation == "post_change":
            return MCP_POST_CHANGE_VIEWS
        return ()

    @property
    def default_presentation(self) -> str:
        return (
            "compact" if self.operation == "repository_intelligence_query" else "none"
        )

    @property
    def presentation_response_schema(self) -> str:
        return (
            self.default_response_schema
            if self.operation == "repository_intelligence_query"
            else operation_schema("evidence_presentation", "envelope")
        )

    @property
    def response_modes(self) -> tuple[str, ...]:
        return tuple(operation_modes(self.operation))

    @property
    def response_schemas(self) -> tuple[str, ...]:
        return tuple(operation_modes(self.operation).values())

    @property
    def default_response_mode(self) -> str:
        return self.mcp_default_mode or operation_default_mode(self.operation)

    @property
    def default_response_schema(self) -> str:
        return operation_schema(self.operation, self.default_response_mode)

    def response_schema_for_mode(
        self,
        result_mode: str | None = None,
        *,
        presentation: str = "none",
        view: str = "normal",
    ) -> str:
        validate_presentation(presentation)
        mode = self.default_response_mode if result_mode is None else result_mode
        native = operation_schema(self.operation, mode)
        if view in {"agent", "brief"}:
            if view not in self.views:
                raise ValueError(f"agent view unavailable for {self.operation}")
            return MCP_AGENT_VIEW_SCHEMA if view == "agent" else MCP_AGENT_BRIEF_SCHEMA
        return native if presentation == "none" else self.presentation_response_schema

    def validate_response(
        self,
        value: object,
        *,
        result_mode: str | None = None,
        presentation: str | None = None,
        view: str = "normal",
    ) -> dict[str, object]:
        selected = (
            self.default_presentation
            if presentation is None
            else validate_presentation(presentation)
        )
        validator = {"agent": _validate_agent_view, "brief": _validate_agent_brief}.get(
            view
        )
        if validator is not None:
            return validator(self, value, result_mode)
        mode = self.default_response_mode if result_mode is None else result_mode
        if selected == "none":
            result = validate_operation_response(self.operation, value, mode=mode)
            if (
                self.operation == "repository_intelligence_query"
                and "presentation" in result
            ):
                raise RuntimeError("unexpected query presentation")
            return result
        if self.operation == "repository_intelligence_query":
            result = validate_operation_response(self.operation, value, mode=mode)
            native = result.get("result")
            if not isinstance(native, dict) or result.get(
                "producer_schema"
            ) != native.get("schema"):
                raise RuntimeError("query producer schema drift")
        else:
            result = validate_operation_response(
                "evidence_presentation", value, mode="envelope"
            )
            if (
                result.get("operation") != self.operation
                or result.get("result_mode") != mode
            ):
                raise RuntimeError("presentation operation or result mode drift")
            if (
                result.get("authority") != "descriptive-only"
                or result.get("execution_effect") != "none"
            ):
                raise RuntimeError("presentation authority drift")
            native = validate_operation_response(
                self.operation, result.get("result"), mode=mode
            )
        _validate_projection(result, native, selected)

        return result


def _agent_projection(operation: str, native: dict[str, object]) -> dict[str, object]:
    from .evidence_inspection import post_change_view, task_first_look

    if operation == "task_evidence":
        return task_first_look(native)
    if operation == "post_change":
        return post_change_view(native)
    raise RuntimeError(f"agent view unavailable for {operation}")


def _agent_reference(identity: str, retained: str | None) -> dict[str, str] | None:
    if retained is None:
        return None
    if retained != identity:
        raise RuntimeError("agent view retained identity drift")
    return {"source_evidence_identity": retained}


def agent_view_response(
    contract: McpToolContract,
    native: dict[str, object],
    *,
    identity: str,
    retained_identity: str | None,
    result_mode: str | None = None,
) -> dict[str, object]:
    """Opt-in transport envelope; the native result is not reinterpreted."""
    mode = contract.default_response_mode if result_mode is None else result_mode
    result = {
        "schema": MCP_AGENT_VIEW_SCHEMA,
        "operation": contract.operation,
        "result_mode": mode,
        "result": native,
        "view": _agent_projection(contract.operation, native),
        "source_evidence_identity": identity,
        "next_reference": _agent_reference(identity, retained_identity),
    }
    return contract.validate_response(result, result_mode=mode, view="agent")


def agent_brief_response(
    contract: McpToolContract,
    native: dict[str, object],
    *,
    identity: str,
    retained_identity: str | None,
    result_mode: str | None = None,
) -> dict[str, object]:
    """Project the validated native result once; retain its identity, not its bytes."""
    mode = contract.default_response_mode if result_mode is None else result_mode
    # The task producer already constructs and retains its full v5 packet.
    # Initial brief uses the same semantic initial projection, without preparing
    # or decoding an opaque wire envelope that will not be transmitted.
    native_mode = "default" if contract.operation == "task_evidence" else mode
    native = contract.validate_response(
        native, result_mode=native_mode, presentation="none"
    )
    if contract.operation == "task_evidence" and mode == "initial":
        from .codemap.task_evidence_initial import initial_task_evidence
        from .evidence_inspection import task_first_look_initial_projection

        projection = task_first_look_initial_projection(initial_task_evidence(native))
    else:
        projection = _agent_projection(contract.operation, native)
    from .evidence_inspection import post_change_brief_details, task_brief_details

    details = (
        task_brief_details(native)
        if contract.operation == "task_evidence"
        else post_change_brief_details(native)
    )
    result = {
        "schema": MCP_AGENT_BRIEF_SCHEMA,
        "operation": contract.operation,
        "result_mode": mode,
        "source_schema": operation_schema(contract.operation, mode),
        "view": projection,
        "details": details,
        "source_evidence_identity": identity,
        "next_reference": _agent_reference(identity, retained_identity),
    }
    return contract.validate_response(result, result_mode=mode, view="brief")


def _validate_agent_brief(
    contract: McpToolContract, value: object, result_mode: str | None
) -> dict[str, object]:
    # The native packet is intentionally not transported. Validate this
    # projection's shape/identity, never claim independent native verification.
    mode = contract.default_response_mode if result_mode is None else result_mode
    if "brief" not in contract.views or not isinstance(value, dict):
        raise RuntimeError("agent brief schema or operation drift")
    if (
        set(value)
        != {
            "schema",
            "operation",
            "result_mode",
            "source_schema",
            "view",
            "details",
            "source_evidence_identity",
            "next_reference",
        }
        or value["schema"] != MCP_AGENT_BRIEF_SCHEMA
        or value["operation"] != contract.operation
        or value["result_mode"] != mode
        or value["source_schema"] != operation_schema(contract.operation, mode)
    ):
        raise RuntimeError("agent brief schema or operation drift")
    from .evidence_inspection import validate_brief_details

    validate_brief_details(value["details"])
    projection = value["view"]
    required = (
        {"ownership", "freshness", "verification_relevance", "retrieval"}
        if contract.operation == "task_evidence"
        else {
            "generation_before",
            "generation_after",
            "freshness",
            "invalidated",
            "reused",
        }
    )
    coverage = (
        "locators-only"
        if contract.operation == "task_evidence"
        else "changed-role-locators-only"
    )
    if (
        not isinstance(projection, dict)
        or not required <= projection.keys()
        or projection.get("coverage") != coverage
        or projection.get("negative_evidence_admissible") is not False
    ):
        raise RuntimeError("agent brief projection shape drift")
    identity = value["source_evidence_identity"]
    if (
        not isinstance(identity, str)
        or re.fullmatch(r"sha256:[0-9a-f]{64}", identity) is None
    ):
        raise RuntimeError("agent brief source identity invalid")
    if (
        contract.operation == "task_evidence"
        and projection.get("source_evidence_identity") != identity
    ):
        raise RuntimeError("agent brief source identity drift")
    if value["next_reference"] not in (None, {"source_evidence_identity": identity}):
        raise RuntimeError("agent brief next reference drift")
    return value


def _validate_agent_view(
    contract: McpToolContract, value: object, result_mode: str | None
) -> dict[str, object]:
    mode = contract.default_response_mode if result_mode is None else result_mode
    if "agent" not in contract.views or not isinstance(value, dict):
        raise RuntimeError("agent view envelope schema or operation drift")
    if (
        set(value)
        != {
            "schema",
            "operation",
            "result_mode",
            "result",
            "view",
            "source_evidence_identity",
            "next_reference",
        }
        or value["schema"] != MCP_AGENT_VIEW_SCHEMA
        or value["operation"] != contract.operation
        or value["result_mode"] != mode
    ):
        raise RuntimeError("agent view envelope schema or operation drift")
    native = contract.validate_response(
        value["result"], result_mode=mode, presentation="none"
    )
    projection = _agent_projection(contract.operation, native)
    if value["view"] != projection:
        raise RuntimeError("agent view projection drift")
    identity = value["source_evidence_identity"]
    if (
        not isinstance(identity, str)
        or re.fullmatch(r"sha256:[0-9a-f]{64}", identity) is None
    ):
        raise RuntimeError("agent view source identity invalid")
    if (
        contract.operation == "task_evidence"
        and projection.get("source_evidence_identity") != identity
    ):
        raise RuntimeError("agent view source identity drift")
    # The after-packet identity isn't a delta field. It comes from the same
    # server observation as the delta and is usable only through retention.
    if value["next_reference"] not in (None, {"source_evidence_identity": identity}):
        raise RuntimeError("agent view next reference drift")
    return value


def _validate_projection(
    result: dict[str, object], native: dict[str, object], selected: str
) -> None:
    projection = validate_operation_response(
        "evidence_presentation", result.get("presentation"), mode="projection"
    )
    if projection.get("source_evidence_identity") != presentation_source_identity(
        native
    ):
        raise RuntimeError("presentation source identity drift")
    if projection.get("source_identities") != presentation_source_identities(native):
        raise RuntimeError("presentation source identities drift")
    if projection.get("format") != selected or projection.get(
        "source_schema"
    ) != native.get("schema"):
        raise RuntimeError("presentation format or source schema drift")
    if (
        projection.get("authority") != "descriptive-only"
        or projection.get("execution_effect") != "none"
    ):
        raise RuntimeError("presentation authority drift")


MCP_TOOL_CONTRACTS = (
    McpToolContract(
        "repository_context",
        operation_description("repository_context") + " For that, use task_evidence.",
        "repository_context",
    ),
    McpToolContract(
        "find",
        operation_description("find") + " For that, use task_evidence first.",
        "find",
    ),
    McpToolContract(
        "task_evidence",
        operation_description("task_evidence")
        + " Default initial. view=brief source/test/ref; result_mode=default full v5.",
        "task_evidence",
        "initial",
    ),
    McpToolContract(
        "change_impact",
        operation_description("change_impact")
        + " For pre-edit ownership use task_evidence.",
        "change_impact",
    ),
    McpToolContract(
        "correlate_evidence",
        operation_description("correlate_evidence"),
        "correlate_evidence",
    ),
    McpToolContract(
        "dependency_codemap",
        operation_description("dependency_codemap"),
        "dependency_codemap",
    ),
    McpToolContract(
        "repository_declarations",
        operation_description("repository_declarations"),
        "repository_declarations",
    ),
    McpToolContract(
        "post_change",
        operation_description("post_change")
        + " Same server: retained initial/ref or full v5. view=brief omits native.",
        "post_change",
    ),
    McpToolContract(
        "repository_intelligence_query",
        operation_description("repository_intelligence_query")
        + " Previous snapshots are caller-supplied.",
        "repository_intelligence_query",
    ),
    McpToolContract(
        "source_observation",
        "Observe literals (not regex) in up to 32 paths; never infer repository-wide absence. "
        + operation_description("source_observation")
        + " One path supports range, syntax or bindings.",
        "source_observation",
    ),
    McpToolContract(
        "repository_evidence",
        operation_description("repository_evidence"),
        "repository_evidence",
    ),
    McpToolContract(
        "repository_findings",
        operation_description("repository_findings"),
        "repository_findings",
    ),
    McpToolContract(
        "structural_locality",
        operation_description("structural_locality")
        + " dependents: callers, name mentions, tests. view=calls: direct calls text.",
        "structural_locality",
    ),
    McpToolContract(
        "navigation_profile",
        operation_description("navigation_profile")
        + " overlap_cursor continues a page; result_mode=diagnostics adds costs.",
        "navigation_profile",
    ),
    McpToolContract(
        "evidence_comparison",
        operation_description("evidence_comparison"),
        "evidence_comparison",
    ),
)

# The frozen full catalog stays unchanged. These additional operations are
# available only through an explicitly requested tool projection.
MCP_OPTIONAL_TOOL_CONTRACTS = (
    McpToolContract(
        "tests",
        "Observe related test paths for a known member or symbol before editing. "
        "Navigation returns ordered import/relationship witnesses and omitted counts; "
        "not test selection, coverage or proof of absence. Full v1 is explicit.",
        "tests",
        "navigation",
    ),
)
MCP_TOOL_NAMES = tuple(contract.name for contract in MCP_TOOL_CONTRACTS)
MCP_OPTIONAL_TOOL_NAMES = tuple(
    contract.name for contract in MCP_OPTIONAL_TOOL_CONTRACTS
)
MCP_AVAILABLE_TOOL_NAMES = MCP_TOOL_NAMES + MCP_OPTIONAL_TOOL_NAMES
MCP_BASIC_HOST_QUALIFICATION_TOOLS = ("repository_context", "find")
MCP_WORKFLOW_HOST_QUALIFICATION_TOOLS = (
    "repository_context",
    "find",
    "task_evidence",
    "change_impact",
    "post_change",
)
_TOOL_BY_NAME = {
    contract.name: contract
    for contract in (*MCP_TOOL_CONTRACTS, *MCP_OPTIONAL_TOOL_CONTRACTS)
}


def normalize_mcp_tool_names(
    names: tuple[str, ...] | list[str] | None,
) -> tuple[str, ...]:
    """Return a canonical-order explicit selection or the frozen default catalog."""

    if names is None:
        return MCP_TOOL_NAMES
    requested = tuple(str(name) for name in names)
    if not requested:
        raise ValueError("MCP tool projection must expose at least one tool")
    if len(set(requested)) != len(requested):
        raise ValueError("MCP tool projection contains duplicate tools")
    unknown = sorted(set(requested) - set(MCP_AVAILABLE_TOOL_NAMES))
    if unknown:
        raise ValueError(
            "unknown Hashmarks MCP projection tool(s): " + ", ".join(unknown)
        )
    selected = set(requested)
    return tuple(name for name in MCP_AVAILABLE_TOOL_NAMES if name in selected)


def normalize_mcp_query_surfaces(
    surfaces: tuple[str, ...] | list[str] | None,
) -> tuple[str, ...]:
    """Return canonical-order repository-intelligence query surfaces."""

    from .codemap.repository_intelligence_query import QUERY_SURFACES

    if surfaces is None:
        return tuple(QUERY_SURFACES)
    requested = tuple(str(name) for name in surfaces)
    if not requested:
        raise ValueError(
            "repository_intelligence_query projection must expose at least one surface"
        )
    if len(set(requested)) != len(requested):
        raise ValueError(
            "repository_intelligence_query projection contains duplicate surfaces"
        )
    unknown = sorted(set(requested) - set(QUERY_SURFACES))
    if unknown:
        raise ValueError(
            "unknown repository_intelligence_query projection surface(s): "
            + ", ".join(unknown)
        )
    selected = set(requested)
    return tuple(name for name in QUERY_SURFACES if name in selected)


def _projection_selection(
    names: tuple[str, ...] | list[str] | None,
    query_surfaces: tuple[str, ...] | list[str] | None,
) -> tuple[tuple[str, ...], tuple[str, ...]]:
    selected_tools = normalize_mcp_tool_names(names)
    selected_surfaces = normalize_mcp_query_surfaces(query_surfaces)
    if (
        query_surfaces is not None
        and "repository_intelligence_query" not in selected_tools
    ):
        raise ValueError(
            "repository_intelligence_query surface projection requires "
            "repository_intelligence_query to be exposed"
        )
    return selected_tools, selected_surfaces


def mcp_query_surface_description(surfaces: tuple[str, ...] | list[str]) -> str:
    """Describe the admitted query surface selection using its canonical tool."""
    description = tool_contract("repository_intelligence_query").description
    if tuple(surfaces) != normalize_mcp_query_surfaces(None):
        description += (
            " This server projection permits only these surfaces: "
            + ", ".join(surfaces)
            + "."
        )
    return description


def mcp_projection_instructions(
    names: tuple[str, ...] | list[str] | None,
    *,
    query_surfaces: tuple[str, ...] | list[str] | None = None,
) -> str:
    selected, selected_surfaces = _projection_selection(names, query_surfaces)
    return _projection_instructions(
        selected, None if query_surfaces is None else selected_surfaces
    )


def _projection_instructions(
    selected: tuple[str, ...], selected_surfaces: tuple[str, ...] | None
) -> str:
    """Render the already admitted selection without rereading caller inputs."""
    if selected == MCP_TOOL_NAMES and selected_surfaces is None:
        return MCP_SERVER_INSTRUCTIONS
    query_note = ""
    if selected_surfaces is not None:
        query_note = (
            " repository_intelligence_query is restricted to these query surfaces: "
            + ", ".join(selected_surfaces)
            + ". Other repository_intelligence_query surfaces are intentionally withheld."
        )
    # Every selected tool gets its existing canonical intent, rather than
    # maintaining a second hand-picked catalog of tools that deserve hints.
    # Tool descriptions remain the sole owner of their discovery semantics.
    selected_names = set(selected)
    intent_hints = " ".join(
        contract.name + ": " + contract.description.split(". ", 1)[0].rstrip(".") + "."
        for contract in (*MCP_TOOL_CONTRACTS, *MCP_OPTIONAL_TOOL_CONTRACTS)
        if contract.name in selected_names
    )
    return (
        "Hashmarks read-only MCP tool projection derived from the canonical "
        "repository-intelligence contract. Available tools: "
        + ", ".join(selected)
        + "."
        + query_note
        + (
            " Intent hints from selected tool contracts: " + intent_hints
            if intent_hints
            else ""
        )
        + " Use only advertised tools and query surfaces; unavailable Hashmarks "
        "capabilities are intentionally withheld "
        + (
            "by the explicit selection. "
            if selected_names.intersection(MCP_OPTIONAL_TOOL_NAMES)
            else "by the caller's experiment. "
        )
        + "Hashmarks remains descriptive repository intelligence and does not replace "
        "editing, shell, tests, or git."
    )


def _test_navigation_projection_contract(
    contract: McpToolContract,
) -> dict[str, object]:
    """The versioned, explicitly selected test-navigation tool contract.

    Semantic schema is declared here from the shared operation selectors and
    transport bounds. SDK registration derives its arguments from those same
    owners, and installed catalog qualification compares the semantic schema
    exactly. Only presentation titles are SDK-generated metadata.
    """
    return {
        "name": contract.name,
        "description": contract.description,
        "operation": contract.operation,
        "default_response_mode": contract.default_response_mode,
        "response_modes": operation_modes(contract.operation),
        "input_schema": {
            "type": "object",
            "required": ["query"],
            "properties": {
                "query": {
                    "type": "string",
                    "description": FIND_QUERY_HELP,
                    "minLength": 1,
                    "maxLength": MCP_MAX_QUERY_CHARS,
                },
                "max_depth": {
                    "type": "integer",
                    "description": MAX_DEPTH_HELP,
                    "minimum": 1,
                    "maximum": MCP_TEST_NAVIGATION_MAX_DEPTH,
                    "default": MCP_TEST_NAVIGATION_MAX_DEPTH,
                },
                "limit": {
                    "anyOf": [
                        {
                            "type": "integer",
                            "minimum": 1,
                            "maximum": MCP_TEST_NAVIGATION_MAX_LIMIT,
                        },
                        {"type": "null"},
                    ],
                    "description": MCP_TEST_NAVIGATION_LIMIT_HELP,
                    "default": None,
                },
                "result_mode": {
                    "type": "string",
                    "enum": list(contract.response_modes),
                    "default": contract.default_response_mode,
                },
                "presentation": {
                    "type": "string",
                    "enum": list(FORMATS),
                    "description": PRESENTATION_HELP,
                    "default": contract.default_presentation,
                },
            },
        },
        "output_schema": {"type": "object", "additionalProperties": True},
        "annotations": dict(MCP_READ_ONLY_ANNOTATIONS),
        "runtime_constraints": {
            "blank_query_invalid": True,
            "full_result_rejects_limit": True,
            "navigation_limit_when_null": TEST_NAVIGATION_DEFAULT_LIMIT,
        },
    }


def mcp_projection_summary(
    canonical_summary: dict[str, object],
    names: tuple[str, ...] | list[str],
    *,
    query_surfaces: tuple[str, ...] | list[str] | None = None,
) -> dict[str, object]:
    selected, selected_surfaces = _projection_selection(names, query_surfaces)
    contract_identity = canonical_summary.get("contract_identity")
    if not isinstance(contract_identity, str):
        raise ValueError("canonical MCP contract identity is unavailable")
    instructions = _projection_instructions(
        selected, None if query_surfaces is None else selected_surfaces
    )
    optional = [
        _test_navigation_projection_contract(contract)
        for contract in MCP_OPTIONAL_TOOL_CONTRACTS
        if contract.name in selected
    ]
    payload = {
        "schema": MCP_OPTIONAL_PROJECTION_SCHEMA if optional else MCP_PROJECTION_SCHEMA,
        "source_contract_identity": contract_identity,
        **({"optional_tool_contracts": optional} if optional else {}),
        "tools": list(selected),
        "instructions": instructions,
        **(
            {
                "repository_intelligence_query_surfaces": list(selected_surfaces),
            }
            if query_surfaces is not None
            else {}
        ),
    }
    encoded = json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")
    return {
        **payload,
        "projection_identity": "sha256:" + hashlib.sha256(encoded).hexdigest(),
    }


def tool_contract(name: str) -> McpToolContract:
    try:
        return _TOOL_BY_NAME[name]
    except KeyError as exc:
        raise ValueError(f"unknown Hashmarks MCP tool: {name}") from exc


def default_response_schema(name: str) -> str:
    return tool_contract(name).default_response_schema


def response_schemas(name: str) -> tuple[str, ...]:
    return tool_contract(name).response_schemas


def response_schema_for_mode(
    name: str,
    result_mode: str | None = None,
    *,
    presentation: str = "none",
    view: str = "normal",
) -> str:
    return tool_contract(name).response_schema_for_mode(
        result_mode, presentation=presentation, view=view
    )


def validate_tool_response(
    name: str,
    value: object,
    *,
    result_mode: str | None = None,
    presentation: str | None = None,
    view: str = "normal",
) -> dict[str, object]:
    return tool_contract(name).validate_response(
        value,
        result_mode=result_mode,
        presentation=presentation,
        view=view,
    )


def tool_description(name: str) -> str:
    return tool_contract(name).description


def qualification_response_schemas(
    names: tuple[str, ...],
    *,
    name_prefix: str = "",
) -> dict[str, str]:
    return {f"{name_prefix}{name}": default_response_schema(name) for name in names}


def _json_model(value: object | None) -> object | None:
    if value is None:
        return None
    model_dump = getattr(value, "model_dump", None)
    if callable(model_dump):
        return model_dump(mode="json", by_alias=True)
    return value


def _canonical_annotations(value: object) -> dict[str, bool]:
    raw = _json_model(value)
    if not isinstance(raw, dict):
        raise ValueError("Hashmarks MCP tool annotations are unavailable")
    normalized = {key: raw.get(key) for key in MCP_READ_ONLY_ANNOTATIONS}
    if normalized != MCP_READ_ONLY_ANNOTATIONS:
        raise ValueError("Hashmarks MCP tool annotations are not read-only")
    return dict(MCP_READ_ONLY_ANNOTATIONS)


def _canonical_schema(value: object, *, label: str) -> dict[str, Any]:
    raw = _json_model(value)
    if not isinstance(raw, dict):
        raise ValueError(f"Hashmarks MCP {label} is unavailable")
    return raw


def _canonical_tool_input_schema(
    expected: McpToolContract,
    value: object,
) -> dict[str, Any]:
    schema = _canonical_schema(value, label=f"{expected.name} input schema")
    properties = schema.get("properties")
    if not isinstance(properties, dict):
        raise ValueError(
            f"Hashmarks MCP {expected.name} input properties are unavailable"
        )
    selectors: dict[str, tuple[tuple[str, ...], str | None]] = {
        "presentation": (FORMATS, expected.default_presentation)
    }
    if expected.views:
        selectors["view"] = (expected.views, "normal")
    if len(expected.response_modes) > 1:
        selectors["result_mode"] = (
            expected.response_modes,
            expected.default_response_mode,
        )
    if expected.operation == "repository_intelligence_query":
        from .codemap.evidence_profiles import PROFILE_NAMES
        from .codemap.repository_intelligence_query import QUERY_SURFACES

        selectors["surface_name"] = (QUERY_SURFACES, None)
        selectors["profile"] = (PROFILE_NAMES, "compact")
    for key, (choices, default) in selectors.items():
        _validate_selector(expected.name, schema, key, choices, default)

    return schema


def _validate_selector(
    name: str,
    schema: dict[str, Any],
    key: str,
    choices: tuple[str, ...],
    default: str | None,
) -> None:
    field = schema["properties"].get(key)
    if not isinstance(field, dict):
        raise ValueError(f"Hashmarks MCP {name} {key} schema is unavailable")
    if field.get("enum") != list(choices):
        raise ValueError(
            f"Hashmarks MCP {name} {key} enum differs from the operation contract"
        )
    if default is not None and field.get("default") != default:
        raise ValueError(
            f"Hashmarks MCP {name} {key} default differs from the operation contract"
        )
    if default is not None and key in schema.get("required", []):
        raise ValueError(f"Hashmarks MCP {name} {key} default is not omittable")


def _contract_identity(value: dict[str, object]) -> str:
    encoded = json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")
    digest = hashlib.sha256(
        MCP_CONTRACT_SCHEMA.encode("utf-8") + b"\0" + encoded
    ).hexdigest()
    return f"sha256:{digest}"


def _qualified_server(observation: dict[str, Any]) -> str:
    server = observation.get("server")
    if not isinstance(server, dict) or server.get("name") != MCP_SERVER_NAME:
        raise ValueError("MCP observation did not initialize the Hashmarks server")
    version = server.get("version")
    if not isinstance(version, str) or not version:
        raise ValueError("Hashmarks MCP server version is unavailable")
    if server.get("instructions") != MCP_SERVER_INSTRUCTIONS:
        raise ValueError("Hashmarks MCP routing instructions differ from the contract")
    return version


def _qualified_tool(
    expected: McpToolContract,
    raw: object,
) -> dict[str, object]:
    if not isinstance(raw, dict):
        raise ValueError("Hashmarks MCP catalog contains a malformed tool")
    if raw.get("description") != expected.description:
        raise ValueError(
            f"Hashmarks MCP tool description differs from the contract: {expected.name}"
        )
    return {
        "name": expected.name,
        "description": expected.description,
        "input_schema": _canonical_tool_input_schema(
            expected,
            raw.get("input_schema"),
        ),
        "output_schema": _canonical_schema(
            raw.get("output_schema"), label=f"{expected.name} output schema"
        ),
        "annotations": _canonical_annotations(raw.get("annotations")),
        "operation": expected.operation,
        "response_schemas": list(expected.response_schemas),
        "response_modes": operation_modes(expected.operation),
        **(
            {
                "views": {
                    "choices": list(expected.views),
                    "default": "normal",
                    "agent_response_schema": MCP_AGENT_VIEW_SCHEMA,
                    "brief_response_schema": MCP_AGENT_BRIEF_SCHEMA,
                }
            }
            if expected.views
            else {}
        ),
        "presentation": {
            "formats": list(FORMATS),
            "default": expected.default_presentation,
            "projection_schema": operation_schema(
                "evidence_presentation", "projection"
            ),
            "response_schema": expected.presentation_response_schema,
        },
    }


def _semantic_tool_schema(
    value: object, *, label: str, depth: int = 0
) -> dict[str, object]:
    """Remove only cosmetic SDK titles at schema nodes, not property names.

    No restriction or relaxation keyword is discarded. Descriptions remain
    part of the tool contract; extra schema keywords and property names must
    fail exact semantic comparison rather than silently narrowing a catalog.
    """
    if depth > 2:
        raise ValueError(f"Hashmarks MCP {label} has unsupported schema nesting")
    schema = dict(_canonical_schema(value, label=label))
    if "title" in schema and not isinstance(schema.pop("title"), str):
        raise ValueError(f"Hashmarks MCP {label} title is malformed")
    if "properties" in schema:
        properties = schema["properties"]
        if not isinstance(properties, dict):
            raise ValueError(f"Hashmarks MCP {label} properties are malformed")
        schema["properties"] = {
            name: _semantic_tool_schema(field, label=label, depth=depth + 1)
            for name, field in properties.items()
        }
    if "anyOf" in schema:
        choices = schema["anyOf"]
        if not isinstance(choices, list):
            raise ValueError(f"Hashmarks MCP {label} choices are malformed")
        schema["anyOf"] = [
            _semantic_tool_schema(choice, label=label, depth=depth + 1)
            for choice in choices
        ]
    return schema


def _semantic_schema_encoding(value: object) -> str:
    # JSON comparison preserves the distinction between booleans and integers.
    try:
        return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise ValueError(
            "Hashmarks MCP optional tool semantic schema is malformed"
        ) from exc


def qualify_optional_mcp_tool(raw: dict[str, object | None]) -> dict[str, object]:
    """Qualify an observed explicitly selected tool, not a default contract row."""
    name = raw.get("name")
    if not isinstance(name, str) or name not in MCP_OPTIONAL_TOOL_NAMES:
        raise ValueError("Hashmarks optional MCP tool is unavailable")
    contract = tool_contract(name)
    qualified = _qualified_tool(contract, raw)
    expected = _test_navigation_projection_contract(contract)
    annotations = _canonical_schema(raw.get("annotations"), label=f"{name} annotations")
    semantic_annotations = dict(annotations)
    title = semantic_annotations.pop("title", None)
    if (title is not None and not isinstance(title, str)) or _semantic_schema_encoding(
        semantic_annotations
    ) != _semantic_schema_encoding(expected["annotations"]):
        raise ValueError(
            f"Hashmarks MCP {name} annotations differ from the semantic contract"
        )
    for key in ("input_schema", "output_schema"):
        actual = _semantic_tool_schema(qualified[key], label=f"{name} {key}")
        if _semantic_schema_encoding(actual) != _semantic_schema_encoding(
            expected[key]
        ):
            raise ValueError(
                f"Hashmarks MCP {name} {key} differs from the semantic contract"
            )
    return qualified


def _qualified_tools(observation: dict[str, Any]) -> list[dict[str, object]]:
    raw_tools = observation.get("tools")
    if not isinstance(raw_tools, list):
        raise ValueError("Hashmarks MCP tool catalog is unavailable")
    names = tuple(str(row.get("name")) for row in raw_tools if isinstance(row, dict))
    if names != MCP_TOOL_NAMES:
        raise ValueError(
            f"Hashmarks MCP tool catalog differs from the contract: {names!r}"
        )
    if len(raw_tools) != len(MCP_TOOL_CONTRACTS):
        raise ValueError("Hashmarks MCP tool catalog contains malformed entries")
    return [
        _qualified_tool(expected, raw)
        for expected, raw in zip(MCP_TOOL_CONTRACTS, raw_tools, strict=True)
    ]


def qualify_mcp_observation(observation: dict[str, Any]) -> dict[str, object]:
    version = _qualified_server(observation)
    tools = _qualified_tools(observation)
    manifest: dict[str, object] = {
        "schema": MCP_CONTRACT_SCHEMA,
        "server": {
            "name": MCP_SERVER_NAME,
            "version": version,
            "description": MCP_SERVER_DESCRIPTION,
            "instructions": MCP_SERVER_INSTRUCTIONS,
        },
        "operation_contract": operation_contract_manifest(),
        "tools": tools,
        "errors": {
            "schema": MCP_ERROR_SCHEMA,
            "reasons": list(MCP_ERROR_REASONS),
            "recovery_authority": MCP_ERROR_RECOVERY_AUTHORITY,
        },
    }
    manifest["contract_identity"] = _contract_identity(manifest)
    return manifest


def tool_model_observation(tool: object) -> dict[str, object | None]:
    """Normalize an installed SDK tool model for existing catalog qualification."""
    return {
        "name": getattr(tool, "name", None),
        "description": getattr(tool, "description", None),
        "input_schema": getattr(tool, "input_schema", None),
        "output_schema": getattr(tool, "output_schema", None),
        "annotations": getattr(tool, "annotations", None),
    }


def contract_from_tool_models(
    version: str,
    tools: Sequence[object],
) -> dict[str, object]:
    catalog = [tool_model_observation(tool) for tool in tools]
    return qualify_mcp_observation(
        {
            "server": {
                "name": MCP_SERVER_NAME,
                "version": version,
                "instructions": MCP_SERVER_INSTRUCTIONS,
            },
            "tools": catalog,
        }
    )


def contract_summary(manifest: dict[str, object]) -> dict[str, object]:
    server = manifest.get("server")
    tools = manifest.get("tools")
    operation_contract = manifest.get("operation_contract")
    errors = manifest.get("errors")
    identity = manifest.get("contract_identity")
    if manifest.get("schema") != MCP_CONTRACT_SCHEMA:
        raise ValueError("invalid Hashmarks MCP contract manifest")
    if not all(
        (
            isinstance(server, dict),
            isinstance(tools, list),
            isinstance(operation_contract, dict),
            isinstance(errors, dict),
            isinstance(identity, str),
        )
    ):
        raise ValueError("invalid Hashmarks MCP contract manifest")
    identity_payload = {
        key: value for key, value in manifest.items() if key != "contract_identity"
    }
    if identity != _contract_identity(identity_payload):
        raise ValueError("Hashmarks MCP contract identity mismatch")
    server = cast("dict[str, object]", server)
    tools = cast("list[object]", tools)
    operation_contract = cast("dict[str, object]", operation_contract)
    errors = cast("dict[str, object]", errors)
    return {
        "schema": MCP_CONTRACT_SCHEMA,
        "contract_identity": identity,
        "server_version": server.get("version"),
        "tools": [str(row.get("name")) for row in tools if isinstance(row, dict)],
        "operation_contract_identity": operation_contract.get("contract_identity"),
        "error_schema": errors.get("schema"),
        "error_reasons": errors.get("reasons"),
        "error_recovery_authority": errors.get("recovery_authority"),
    }
