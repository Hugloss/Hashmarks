from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import sys
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, cast

from .evidence_presentation import (
    FORMATS,
    presentation_source_identities,
    presentation_source_identity,
    validate_presentation,
)
from .operation_contract import (
    operation_contract_manifest,
    operation_default_mode,
    operation_modes,
    operation_schema,
    require_registered_operation,
    validate_operation_response,
)

if TYPE_CHECKING:
    from collections.abc import Sequence

    from .mcp_surface import HashmarksMcpSurface

MCP_CONTRACT_SCHEMA = "hashmarks.mcp-contract.v1"
MCP_PROJECTION_SCHEMA = "hashmarks.mcp-projection.v1"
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
    "and the bounded lossless initial packet in structuredContent. view=first_look "
    "shortens text to qualified locators. Use view=source with result_mode=default "
    "for admitted source and structural_locality view=calls for direct calls. Request "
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
    "a known exact symbol whose path is unknown, use find. After changed paths exist, "
    "use change_impact or post_change when relevant. Caller-visible tool failures carry "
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
        self, result_mode: str | None = None, *, presentation: str = "none"
    ) -> str:
        validate_presentation(presentation)
        mode = self.default_response_mode if result_mode is None else result_mode
        native = operation_schema(self.operation, mode)
        return native if presentation == "none" else self.presentation_response_schema

    def validate_response(
        self,
        value: object,
        *,
        result_mode: str | None = None,
        presentation: str | None = None,
    ) -> dict[str, object]:
        selected = (
            self.default_presentation
            if presentation is None
            else validate_presentation(presentation)
        )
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
        (
            "Use for broad repository orientation only: freshness, languages, areas, "
            "and topology. For where behavior lives, who owns it, or which tests are relevant, "
            "use task_evidence."
        ),
        "repository_context",
    ),
    McpToolContract(
        "find",
        (
            "Use when you already know an exact path or symbol name but need to locate it. "
            "For behavior questions where the implementation is unknown, use task_evidence first."
        ),
        "find",
    ),
    McpToolContract(
        "task_evidence",
        (
            "Use first when behavior is described but implementation path is unknown. "
            "Find owning file/function, source/next-read, relevant tests and freshness. "
            "Default initial. view=first_look. result_mode=default for full v5."
        ),
        "task_evidence",
        "initial",
    ),
    McpToolContract(
        "change_impact",
        (
            "After reported changed paths, show structural and verifier evidence. "
            "Optional changed_line_spans prove source-bound indexed symbol overlap, "
            "not runtime impact. For pre-edit ownership use task_evidence."
        ),
        "change_impact",
    ),
    McpToolContract(
        "correlate_evidence",
        (
            "Correlate bounded external or derived observations to repository evidence "
            "while preserving ambiguity, provenance, completeness, and source equivalence."
        ),
        "correlate_evidence",
    ),
    McpToolContract(
        "dependency_codemap",
        (
            "Project dependency evidence as observation, explanation, or explicit "
            "endpoint comparison without executing a package manager."
        ),
        "dependency_codemap",
    ),
    McpToolContract(
        "repository_declarations",
        (
            "Project repository declarations as observation or explanation, or discover "
            "source syntax from selected Python model or interface paths. Preserve "
            "provenance, ambiguity, coverage, and freshness."
        ),
        "repository_declarations",
    ),
    McpToolContract(
        "post_change",
        (
            "Compare changed paths with pre-edit v5 evidence. On this server previous_evidence "
            "also accepts a retained initial packet or {source_evidence_identity}. "
            "view=changes returns locators and a new reference if retained."
        ),
        "post_change",
    ),
    McpToolContract(
        "repository_intelligence_query",
        (
            "Read-only bounded repository-intelligence facets: change description, "
            "profile, snapshot, delta, freshness, verification explanation, "
            "cross-repository and evidence economics. Previous snapshots are caller-supplied."
        ),
        "repository_intelligence_query",
    ),
    McpToolContract(
        "source_observation",
        (
            "Observe literals (not regex) in up to 32 paths; never infer "
            "repository-wide absence. One path also supports range bytes, "
            "ecmascript syntax, or qualified Python/JS/TS bindings. "
            "Runtime targets remain unknown."
        ),
        "source_observation",
    ),
    McpToolContract(
        "repository_evidence",
        (
            "Observe exact bindings, changed-path coverage, or supplied verification "
            "membership. Preserve source revisions, scope, and caller claims; "
            "collection and execution remain external."
        ),
        "repository_evidence",
    ),
    McpToolContract(
        "repository_findings",
        (
            "Read repository import, cache-ownership, concurrency and qualified filesystem check/use "
            "findings without starting analysis tools or choosing repairs."
        ),
        "repository_findings",
    ),
    McpToolContract(
        "structural_locality",
        (
            "Observe static calls, exact callers, unresolved targets, verifier paths "
            "and direct SCIP or supplied LSP relationship claims for one exact symbol. "
            "view=calls limits text to direct calls."
        ),
        "structural_locality",
    ),
    McpToolContract(
        "navigation_profile",
        (
            "Profile symbols or longest functions. overlap_file_limit 1–4096. "
            "overlap_preview=wide shows 32 groups/8 sites (default 8/4). "
            "Use overlap_cursor=cursor_prefix+suffix. result_mode=diagnostics adds costs."
        ),
        "navigation_profile",
    ),
    McpToolContract(
        "evidence_comparison",
        (
            "Compare structural, binding, diagnostic, or qualified relationship endpoints. "
            "Keep native incomparability and collection uncertainty; never infer fixes."
        ),
        "evidence_comparison",
    ),
)

MCP_TOOL_NAMES = tuple(contract.name for contract in MCP_TOOL_CONTRACTS)
MCP_BASIC_HOST_QUALIFICATION_TOOLS = ("repository_context", "find")
MCP_WORKFLOW_HOST_QUALIFICATION_TOOLS = (
    "repository_context",
    "find",
    "task_evidence",
    "change_impact",
    "post_change",
)
_TOOL_BY_NAME = {contract.name: contract for contract in MCP_TOOL_CONTRACTS}


def normalize_mcp_tool_names(
    names: tuple[str, ...] | list[str] | None,
) -> tuple[str, ...]:
    """Return one canonical-order tool projection or the complete MCP surface."""

    if names is None:
        return MCP_TOOL_NAMES
    requested = tuple(str(name) for name in names)
    if not requested:
        raise ValueError("MCP tool projection must expose at least one tool")
    if len(set(requested)) != len(requested):
        raise ValueError("MCP tool projection contains duplicate tools")
    unknown = sorted(set(requested) - set(MCP_TOOL_NAMES))
    if unknown:
        raise ValueError(
            "unknown Hashmarks MCP projection tool(s): " + ", ".join(unknown)
        )
    selected = set(requested)
    return tuple(name for name in MCP_TOOL_NAMES if name in selected)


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
        for contract in MCP_TOOL_CONTRACTS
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
        "capabilities are intentionally withheld by the caller's experiment. "
        "Hashmarks remains descriptive repository intelligence and does not replace "
        "editing, shell, tests, or git."
    )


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
    payload = {
        "schema": MCP_PROJECTION_SCHEMA,
        "source_contract_identity": contract_identity,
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
    name: str, result_mode: str | None = None, *, presentation: str = "none"
) -> str:
    return tool_contract(name).response_schema_for_mode(
        result_mode, presentation=presentation
    )


def validate_tool_response(
    name: str,
    value: object,
    *,
    result_mode: str | None = None,
    presentation: str | None = None,
) -> dict[str, object]:
    return tool_contract(name).validate_response(
        value,
        result_mode=result_mode,
        presentation=presentation,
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
        "presentation": {
            "formats": list(FORMATS),
            "default": expected.default_presentation,
            "projection_schema": operation_schema(
                "evidence_presentation", "projection"
            ),
            "response_schema": expected.presentation_response_schema,
        },
    }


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


def contract_from_tool_models(
    version: str,
    tools: Sequence[object],
) -> dict[str, object]:
    catalog: list[dict[str, object | None]] = []
    for tool in tools:
        catalog.append(
            {
                "name": getattr(tool, "name", None),
                "description": getattr(tool, "description", None),
                "input_schema": getattr(tool, "input_schema", None),
                "output_schema": getattr(tool, "output_schema", None),
                "annotations": getattr(tool, "annotations", None),
            }
        )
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


async def _current_contract_summary(
    workspace: str,
    *,
    state_dir: str | None = None,
) -> dict[str, object]:
    from ._version import __version__
    from .mcp_sdk_server import close_sdk_server
    from .mcp_server import build_server

    server = build_server(workspace, state_dir=state_dir)
    try:
        tools = await server.list_tools()
        return contract_summary(contract_from_tool_models(__version__, tools))
    finally:
        close_sdk_server(server)


def current_contract_summary(
    workspace: str = ".",
    *,
    state_dir: str | None = None,
) -> dict[str, object]:
    """Return the current local MCP contract summary for diagnostics."""

    return asyncio.run(
        _current_contract_summary(
            workspace,
            state_dir=state_dir,
        )
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Emit the canonical contract identity for one installed Hashmarks MCP server."
    )
    parser.add_argument("--workspace", default=".")
    parser.add_argument("--state-dir", default=None)
    args = parser.parse_args(argv)
    sys.stdout.write(
        json.dumps(
            current_contract_summary(
                args.workspace,
                state_dir=args.state_dir,
            ),
            sort_keys=True,
        )
        + "\n"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
