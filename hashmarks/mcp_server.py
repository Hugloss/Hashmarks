from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Annotated, Any, Literal

from . import operation_contract as _help
from ._version import __version__
from .codemap.change_impact import CHANGE_IMPACT_DEFAULT_REQUEST
from .codemap.evidence_packet import TASK_EVIDENCE_DEFAULT_OPTIONS
from .codemap.evidence_profiles import ProfileName
from .codemap.find_engine import FIND_DEFAULT_OPTIONS
from .codemap.repository_intelligence_query import QUERY_SURFACES, QuerySurface
from .codemap.structural_locality_model import DEFAULT_REF_LIMIT
from .errors import OptionalFeatureError
from .evidence_presentation import (
    FORMATS,
    PresentationFormat,
    present_repository_evidence,
    validate_presentation,
)
from .evidence_presentation_response import presentation_response
from .evidence_presentation_text import encode_record
from .mcp_contract import (
    MCP_AGENT_VIEW_HELP,
    MCP_MAX_QUERY_CHARS,
    MCP_POST_CHANGE_VIEWS,
    MCP_READ_ONLY_ANNOTATIONS,
    MCP_SERVER_DESCRIPTION,
    MCP_SERVER_INSTRUCTIONS,
    MCP_SERVER_NAME,
    MCP_TASK_VIEWS,
    MCP_TEST_NAVIGATION_LIMIT_HELP,
    MCP_TEST_NAVIGATION_MAX_DEPTH,
    MCP_TEST_NAVIGATION_MAX_LIMIT,
    MCP_TOOL_NAMES,
    McpToolContract,
    _projection_instructions,
    _projection_selection,
    agent_brief_response,
    agent_view_response,
    mcp_query_surface_description,
    tool_contract,
)
from .mcp_surface import (
    MCP_MAX_CONTEXT_LINES,
    MCP_MAX_LIMIT,
    MCP_MAX_PER_ROLE,
    MCP_MAX_SOURCE_BYTES,
    MCP_MAX_TOKEN_BUDGET,
    HashmarksMcpSurface,
    McpSurfaceError,
    TaskEvidenceRetention,
)
from .operation_contract import operation_modes

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping
    from pathlib import Path

    from mcp.server import MCPServer
    from mcp.server.mcpserver.exceptions import ToolError
    from mcp.types import CallToolResult, ToolAnnotations
    from pydantic import GetJsonSchemaHandler
    from pydantic.json_schema import JsonSchemaValue
    from pydantic_core import CoreSchema


_INSTALL_HINT = (
    'Hashmarks MCP support requires the optional extra: pip install "hashmarks[mcp]"'
)

_SERVER_INSTRUCTIONS = MCP_SERVER_INSTRUCTIONS

_QuerySurface = QuerySurface
_Profile = ProfileName

if TYPE_CHECKING:
    # Static checkers cannot evaluate computed Literal arguments. Runtime tool
    # schemas still derive their exact selectors from the operation owner.
    _DependencyCodemapResultMode = str
    _RepositoryDeclarationsResultMode = str
    _SourceObservationResultMode = str
    _RepositoryEvidenceResultMode = str
    _EvidenceComparisonResultMode = str
    _TaskEvidenceResultMode = str
    _TestNavigationResultMode = str
    _TaskView = str
    _PostChangeView = str
else:
    _DependencyCodemapResultMode = Literal[
        *tuple(operation_modes("dependency_codemap"))
    ]
    _RepositoryDeclarationsResultMode = Literal[
        *tuple(operation_modes("repository_declarations"))
    ]
    _SourceObservationResultMode = Literal[
        *tuple(operation_modes("source_observation"))
    ]
    _RepositoryEvidenceResultMode = Literal[
        *tuple(operation_modes("repository_evidence"))
    ]
    _EvidenceComparisonResultMode = Literal[
        *tuple(operation_modes("evidence_comparison"))
    ]
    _TaskEvidenceResultMode = Literal[*tuple(operation_modes("task_evidence"))]
    _TestNavigationResultMode = Literal[*tuple(operation_modes("tests"))]
    _TaskView = Literal[*MCP_TASK_VIEWS]
    _PostChangeView = Literal[*MCP_POST_CHANGE_VIEWS]


class _StrictSdkInteger:
    """Disable SDK coercion without importing its optional schema dependency."""

    @classmethod
    def __get_pydantic_core_schema__(
        cls, _source_type: object, _handler: object
    ) -> object:
        # The native SDK evaluates this hook while registering the tool. Plain
        # module imports and catalog-only adapters never load Pydantic.
        from pydantic_core import core_schema

        return core_schema.int_schema(strict=True)


class _StrictSdkBoolean:
    """A wider source scan must be requested with an actual boolean."""

    @classmethod
    def __get_pydantic_core_schema__(
        cls, _source_type: object, _handler: object
    ) -> object:
        from pydantic_core import core_schema

        return core_schema.bool_schema(strict=True)


@dataclass(frozen=True)
class _SdkBounds:
    """Expose the surface limits while preserving its typed invalid-request errors."""

    maximum: int
    minimum: int = 1

    def __get_pydantic_json_schema__(
        self, schema: CoreSchema, handler: GetJsonSchemaHandler
    ) -> JsonSchemaValue:
        return {**handler(schema), "minimum": self.minimum, "maximum": self.maximum}


@dataclass(frozen=True)
class _SdkTextBounds:
    """Advertise the same text length bounds enforced by the surface owner."""

    maximum: int

    def __get_pydantic_json_schema__(
        self, schema: CoreSchema, handler: GetJsonSchemaHandler
    ) -> JsonSchemaValue:
        return {**handler(schema), "minLength": 1, "maxLength": self.maximum}


@dataclass(frozen=True)
class _SdkHelp:
    """Project shared input prose without changing validation or loading the optional SDK."""

    text: str

    def __get_pydantic_json_schema__(
        self, schema: CoreSchema, handler: GetJsonSchemaHandler
    ) -> JsonSchemaValue:
        return {**handler(schema), "description": self.text}


_SourceInteger = Annotated[int, _StrictSdkInteger]
_ResultLimit = Annotated[
    int, _SdkBounds(MCP_MAX_LIMIT), _SdkHelp(_help.TASK_LIMIT_HELP)
]
_TokenBudget = Annotated[
    int, _SdkBounds(MCP_MAX_TOKEN_BUDGET), _SdkHelp(_help.TASK_BUDGET_HELP)
]
_ContextRadius = Annotated[_SourceInteger, _SdkBounds(MCP_MAX_CONTEXT_LINES, minimum=0)]
_Presentation = Annotated[PresentationFormat, _SdkHelp(_help.PRESENTATION_HELP)]
_TaskQuestion = Annotated[str, _SdkHelp(_help.TASK_QUERY_HELP)]
_ChangedPaths = Annotated[list[str], _SdkHelp(_help.CHANGED_PATHS_HELP)]
_MaxDepth = Annotated[int, _SdkHelp(_help.MAX_DEPTH_HELP)]
_SuppliedObservations = Annotated[
    list[dict[str, Any]] | None, _SdkHelp(_help.SUPPLIED_OBSERVATIONS_HELP)
]
_PreviousObservation = Annotated[
    dict[str, Any] | None, _SdkHelp(_help.PREVIOUS_OBSERVATION_HELP)
]


def _sdk() -> tuple[type[MCPServer], type[ToolAnnotations], type[ToolError]]:
    try:
        from mcp.server import MCPServer
        from mcp.server.mcpserver.exceptions import ToolError
        from mcp.types import ToolAnnotations

    except ImportError as exc:  # pragma: no cover - exercised through CLI boundary
        raise OptionalFeatureError(_INSTALL_HINT) from exc
    return MCPServer, ToolAnnotations, ToolError


def _compact_json_tool_result(
    result: dict[str, object], *, display: dict[str, object] | None = None
) -> CallToolResult:
    """Keep the validated native object when a host requests narrower text."""
    from mcp.types import CallToolResult, TextContent

    return CallToolResult(
        content=[
            TextContent(
                type="text",
                text=encode_record(result if display is None else display),
            )
        ],
        structured_content=result,
    )


def _agent_tool_result(
    contract: McpToolContract,
    result: dict[str, object],
    receipt: TaskEvidenceRetention | None,
    *,
    mode: str | None = None,
    view: str = "agent",
) -> CallToolResult:
    if receipt is None:
        raise RuntimeError("agent view observation identity unavailable")
    if view == "brief":
        brief = agent_brief_response(
            contract,
            result,
            identity=receipt.identity,
            retained_identity=receipt.retained_identity,
            result_mode=mode,
        )
        return _compact_json_tool_result(brief)
    envelope = agent_view_response(
        contract,
        result,
        identity=receipt.identity,
        retained_identity=receipt.retained_identity,
        result_mode=mode,
    )
    # Text is only a projection, not a second incomplete v1 envelope.
    display = {
        key: value for key, value in envelope.items() if key not in {"schema", "result"}
    }
    return _compact_json_tool_result(envelope, display=display)


def _task_evidence_tool_result(
    result: dict[str, Any], mode: str, presentation: str, view: str
) -> CallToolResult:
    if view != "normal":
        from .evidence_inspection import task_first_look, task_source_view

        display = (
            task_first_look(result)
            if view == "first_look"
            else task_source_view(result)
        )
        return _compact_json_tool_result(result, display=display)
    if mode != "initial":
        return _compact_json_tool_result(result)
    from mcp.types import CallToolResult, TextContent

    native = result.get("result", result)
    projection = result.get("presentation")
    if projection is None:
        projection = present_repository_evidence(native, format="text")
    if presentation in {"none", "text"}:
        text = str(projection["text"])
    else:
        text = encode_record(projection)
    return CallToolResult(
        content=[TextContent(type="text", text=text)], structured_content=native
    )


def _register_json_mirror_tool(
    server: MCPServer,
    contract: McpToolContract,
    annotations: ToolAnnotations,
    handler: Callable[..., CallToolResult],
    *,
    description: str | None = None,
) -> None:
    from mcp.types import CallToolResult

    # Preserve structured-output validation and the object output schema while
    # accepting an explicit compact JSON mirror through the supported SDK API.
    handler.__annotations__["return"] = Annotated[CallToolResult, dict[str, object]]
    server.tool(
        name=contract.name,
        description=contract.description if description is None else description,
        annotations=annotations,
    )(handler)


def _call_surface(
    contract: McpToolContract,
    tool_error: type[Exception],
    operation: Callable[..., Mapping[str, object]],
    /,
    *args: object,
    response_mode: str | None = None,
    presentation: str = "none",
    view: str = "normal",
    **kwargs: object,
) -> dict[str, object]:
    """Translate consumer errors and enforce the canonical response contract."""

    try:
        if presentation not in FORMATS:
            raise McpSurfaceError(f"presentation must be one of: {', '.join(FORMATS)}")
        validate_presentation(presentation)
        # Focused views supply their own display and retain the native packet.
        if view != "normal":
            presentation = "none"
        if view in {"source", "calls"}:
            kwargs["result_mode"] = response_mode = "default"
        elif view == "witnesses" and contract.operation == "structural_locality":
            kwargs["result_mode"] = response_mode = "dependents-witnesses"
        if contract.operation == "repository_intelligence_query":
            kwargs["presentation"] = presentation
        result = dict(operation(*args, **kwargs))
        contract.validate_response(
            result,
            result_mode=response_mode,
            presentation=presentation
            if contract.operation == "repository_intelligence_query"
            else "none",
        )
        if contract.operation != "repository_intelligence_query":
            result = presentation_response(
                contract.operation,
                result,
                format=presentation,
                result_mode=response_mode,
            )
    except McpSurfaceError as exc:
        raise tool_error(exc.transport_message()) from exc
    return contract.validate_response(
        result, result_mode=response_mode, presentation=presentation
    )


def _register_task_evidence_tool(
    server: MCPServer,
    surface: HashmarksMcpSurface,
    annotations: ToolAnnotations,
    tool_error: type[Exception],
) -> None:
    task_evidence_contract = tool_contract("task_evidence")

    def task_evidence(  # noqa: PLR0913 - preserve explicit MCP inputs with disclosure mode
        task: _TaskQuestion,
        *,
        limit: _ResultLimit = TASK_EVIDENCE_DEFAULT_OPTIONS.limit,
        per_role: Annotated[
            int, _SdkBounds(MCP_MAX_PER_ROLE), _SdkHelp(_help.TASK_ROLE_HELP)
        ] = TASK_EVIDENCE_DEFAULT_OPTIONS.per_role,
        token_budget: _TokenBudget = TASK_EVIDENCE_DEFAULT_OPTIONS.token_budget,
        presentation: _Presentation = "none",
        supplied_observations: _SuppliedObservations = None,
        result_mode: Annotated[
            _TaskEvidenceResultMode,
            _SdkHelp(_help.TASK_MODE_HELP + " MCP defaults to initial."),
        ] = task_evidence_contract.default_response_mode,
        view: Annotated[
            _TaskView,
            _SdkHelp(
                "first_look narrows text only; source forces full default mode and narrows text to admitted source. These legacy views leave structured evidence unchanged; focused views ignore presentation. "
                + MCP_AGENT_VIEW_HELP
            ),
        ] = "normal",
    ) -> CallToolResult:
        receipt: TaskEvidenceRetention | None = None

        def observe(*, result_mode: str) -> Mapping[str, object]:
            nonlocal receipt
            if view not in {"agent", "brief"}:
                return surface.task_evidence(
                    task,
                    limit=limit,
                    per_role=per_role,
                    token_budget=token_budget,
                    supplied_observations=supplied_observations,
                    result_mode=result_mode,
                )
            result, receipt = surface.task_evidence_observation(
                task,
                limit=limit,
                per_role=per_role,
                token_budget=token_budget,
                supplied_observations=supplied_observations,
                result_mode=result_mode,
            )
            return result

        # A brief initial projection is derived from the same retained full
        # observation; no compressed initial wire packet is required.
        native_mode = "default" if view == "brief" else result_mode
        result = _call_surface(
            task_evidence_contract,
            tool_error,
            observe,
            result_mode=native_mode,
            response_mode=native_mode,
            presentation=presentation,
            view=view,
        )
        if view in {"agent", "brief"}:
            return _agent_tool_result(
                task_evidence_contract, result, receipt, mode=result_mode, view=view
            )
        return _task_evidence_tool_result(result, result_mode, presentation, view)

    _register_json_mirror_tool(
        server, task_evidence_contract, annotations, task_evidence
    )


def _register_post_change_tool(
    server: MCPServer,
    surface: HashmarksMcpSurface,
    annotations: ToolAnnotations,
    tool_error: type[Exception],
) -> None:
    """Keep the caller's delta and optional reference together for a single request."""
    post_change_contract = tool_contract("post_change")

    def post_change(  # noqa: PLR0913 - preserve comparison arguments and text selectors
        task: _TaskQuestion,
        changed_paths: _ChangedPaths,
        previous_evidence: Annotated[
            dict[str, Any],
            _SdkHelp(
                _help.PREVIOUS_V5_HELP
                + "; same server also accepts retained initial evidence or {source_evidence_identity}"
            ),
        ],
        token_budget: _TokenBudget = TASK_EVIDENCE_DEFAULT_OPTIONS.token_budget,
        presentation: _Presentation = "none",
        view: Annotated[
            _PostChangeView,
            _SdkHelp(
                "changes narrows text to locators and a new reference if retained; native structured result remains. "
                + MCP_AGENT_VIEW_HELP
            ),
        ] = "normal",
    ) -> CallToolResult:
        from .evidence_inspection import post_change_view

        receipt: TaskEvidenceRetention | None = None
        identity: str | None = None

        def compare() -> Mapping[str, object]:
            nonlocal receipt, identity
            if view == "normal":
                return surface.post_change(
                    task, changed_paths, previous_evidence, token_budget=token_budget
                )
            if view == "changes":
                delta, identity = surface.post_change_observation(
                    task,
                    changed_paths,
                    previous_evidence,
                    token_budget=token_budget,
                )
                return delta
            delta, receipt = surface.post_change_retained_observation(
                task,
                changed_paths,
                previous_evidence,
                token_budget=token_budget,
            )
            return delta

        result = _call_surface(
            post_change_contract,
            tool_error,
            compare,
            presentation=presentation,
            view=view,
        )
        if view == "normal":
            return _compact_json_tool_result(result)
        if view in {"agent", "brief"}:
            return _agent_tool_result(post_change_contract, result, receipt, view=view)
        display = post_change_view(result)
        display["source_evidence_identity"] = identity
        return _compact_json_tool_result(result, display=display)

    _register_json_mirror_tool(server, post_change_contract, annotations, post_change)


def _register_repository_declarations_tool(
    server: MCPServer,
    surface: HashmarksMcpSurface,
    annotations: ToolAnnotations,
    tool_error: type[Exception],
) -> None:
    contract = tool_contract("repository_declarations")

    def repository_declarations(
        groups: Annotated[
            list[dict[str, Any]],
            _SdkHelp(
                "producer-normalized declaration groups; empty list for discovery"
            ),
        ],
        previous_observation: _PreviousObservation = None,
        result_mode: _RepositoryDeclarationsResultMode = contract.default_response_mode,
        presentation: _Presentation = "none",
        source_selection: Annotated[
            dict[str, Any] | None, _SdkHelp(_help.DECLARATION_SELECTION_HELP)
        ] = None,
    ) -> CallToolResult:
        selectors: dict[str, Any] = (
            {"source_selection": source_selection}
            if source_selection is not None
            else {}
        )
        result = _call_surface(
            contract,
            tool_error,
            surface.repository_declarations,
            groups,
            previous_observation=previous_observation,
            result_mode=result_mode,
            response_mode=result_mode,
            presentation=presentation,
            **selectors,
        )
        return _compact_json_tool_result(result)

    _register_json_mirror_tool(server, contract, annotations, repository_declarations)


def _set_query_surface_annotation(
    handler: Callable[..., object], surfaces: tuple[str, ...] | list[str]
) -> None:
    if not TYPE_CHECKING:
        handler.__annotations__["surface_name"] = Annotated[
            Literal.__getitem__(tuple(surfaces)), _SdkHelp(_help.QUERY_SURFACE_HELP)
        ]


def _register_agent_evidence_tools(
    server: MCPServer,
    surface: HashmarksMcpSurface,
    annotations: ToolAnnotations,
    tool_error: type[Exception],
    query_surfaces: tuple[str, ...] | list[str] | None = None,
) -> None:
    """Expose existing producers while keeping MCP registration bounded."""
    intelligence_contract = tool_contract("repository_intelligence_query")
    selected_surfaces = QUERY_SURFACES if query_surfaces is None else query_surfaces

    query_description = mcp_query_surface_description(selected_surfaces)

    def repository_intelligence_query(  # noqa: PLR0913 - explicit MCP query inputs
        surface_name: _QuerySurface,
        task: _TaskQuestion,
        changed_paths: Annotated[
            list[str] | None, _SdkHelp(_help.CHANGED_PATHS_HELP)
        ] = None,
        profile: Annotated[_Profile, _SdkHelp(_help.QUERY_PROFILE_HELP)] = "compact",
        presentation: _Presentation = "compact",
        member_path: Annotated[str | None, _SdkHelp(_help.MEMBER_PATH_HELP)] = None,
        previous_snapshot: Annotated[
            dict[str, Any] | None, _SdkHelp(_help.PREVIOUS_SNAPSHOT_HELP)
        ] = None,
    ) -> CallToolResult:
        if surface_name not in selected_surfaces:
            error = McpSurfaceError(
                "repository_intelligence_query surface is unavailable in this "
                "server projection: " + str(surface_name)
            )
            raise tool_error(error.transport_message())
        result = _call_surface(
            intelligence_contract,
            tool_error,
            surface.repository_intelligence_query,
            surface_name,
            task,
            changed_paths,
            profile=profile,
            presentation=presentation,
            member_path=member_path,
            previous_snapshot=previous_snapshot,
        )
        return _compact_json_tool_result(result)

    # MCP derives the public input schema from this annotation. A projected
    # server must advertise the same allowlist enforced by the handler rather
    # than the complete canonical Literal used by an unprojected server.
    _set_query_surface_annotation(repository_intelligence_query, selected_surfaces)
    _register_json_mirror_tool(
        server,
        intelligence_contract,
        annotations,
        repository_intelligence_query,
        description=query_description,
    )

    source_contract = tool_contract("source_observation")

    def source_observation(  # noqa: PLR0913 - stable selectors and explicit source byte bounds
        paths: Annotated[
            list[str],
            _SdkHelp(
                "explicit repository-relative members; up to 32 paths, one in member/range/ecmascript/bindings modes"
            ),
        ],
        literal: Annotated[
            str | list[str] | None,
            _SdkHelp(
                "exact literal string, or up to eight distinct strings in literals mode; not regex"
            ),
        ] = None,
        result_mode: Annotated[
            _SourceObservationResultMode,
            _SdkHelp(
                _help.SOURCE_MODE_HELP
                + "; scope/literals: exact literal occurrences in selected members"
            ),
        ] = source_contract.default_response_mode,
        limit: Annotated[
            _SourceInteger, _SdkBounds(MCP_MAX_LIMIT), _SdkHelp(_help.SOURCE_LIMIT_HELP)
        ] = 50,
        context_lines: Annotated[
            _ContextRadius | dict[str, object],
            _SdkHelp(
                "literal radius 0/1; member lines with radius 1; anchors mode maps paths to line lists with radius 1"
            ),
        ] = 0,
        presentation: _Presentation = "none",
        *,
        byte_range: Annotated[
            dict[str, object] | None,
            _SdkHelp(
                "zero-based inclusive start_byte and exclusive end_byte; range mode only"
            ),
        ] = None,
        max_bytes: Annotated[
            _SourceInteger,
            _SdkBounds(MCP_MAX_SOURCE_BYTES),
            _SdkHelp(_help.SOURCE_BYTES_HELP),
        ] = 1_048_576,
        balance_paths: Annotated[
            bool,
            _StrictSdkBoolean,
            _SdkHelp(
                "literals mode: prefer witnesses across paths under a truncated result cap"
            ),
        ] = False,
    ) -> CallToolResult:
        result = _call_surface(
            source_contract,
            tool_error,
            surface.source_observation,
            paths,
            literal=literal if isinstance(literal, str) else None,
            literals=literal if isinstance(literal, list) else None,
            result_mode=result_mode,
            response_mode=result_mode,
            limit=limit,
            context_lines=context_lines,
            byte_range=byte_range,
            max_bytes=max_bytes,
            balance_paths=balance_paths,
            presentation=presentation,
        )
        return _compact_json_tool_result(result)

    _register_json_mirror_tool(server, source_contract, annotations, source_observation)

    binding_contract = tool_contract("repository_evidence")

    def repository_evidence(
        request: dict[str, Any],
        result_mode: _RepositoryEvidenceResultMode = binding_contract.default_response_mode,
        presentation: _Presentation = "none",
    ) -> CallToolResult:
        result = _call_surface(
            binding_contract,
            tool_error,
            surface.repository_evidence,
            request,
            result_mode=result_mode,
            response_mode=result_mode,
            presentation=presentation,
        )
        return _compact_json_tool_result(result)

    _register_json_mirror_tool(
        server, binding_contract, annotations, repository_evidence
    )

    findings_contract = tool_contract("repository_findings")

    def repository_findings(
        paths: Annotated[
            list[str] | None,
            _SdkHelp("workspace-relative " + _help.FINDINGS_SCOPE_HELP),
        ] = None,
        presentation: _Presentation = "none",
    ) -> CallToolResult:
        result = _call_surface(
            findings_contract,
            tool_error,
            surface.repository_findings,
            paths,
            presentation=presentation,
        )
        return _compact_json_tool_result(result)

    _register_json_mirror_tool(
        server, findings_contract, annotations, repository_findings
    )

    locality_contract = tool_contract("structural_locality")

    def structural_locality(  # noqa: PLR0913 - preserve producer selectors and optional display
        target: Annotated[str, _SdkHelp(_help.TARGET_HELP)],
        max_depth: _MaxDepth = 2,
        ref_limit: Annotated[
            int, _SdkBounds(1024), _SdkHelp(_help.REF_LIMIT_HELP)
        ] = DEFAULT_REF_LIMIT,
        presentation: _Presentation = "none",
        result_mode: Annotated[
            Literal[
                "default",
                "relationships",
                "dependents",
                "dependents-context",
                "dependents-witnesses",
                "member",
                "member-brief",
                "source-tests",
            ],
            _SdkHelp(_help.LOCALITY_MODE_HELP),
        ] = "default",
        supplied_observations: _SuppliedObservations = None,
        view: Annotated[
            Literal["normal", "calls", "witnesses"],
            _SdkHelp(
                "calls forces default mode and narrows text to direct calls; witnesses selects dependents-witnesses and readable grouped source lines. Native structured result remains."
            ),
        ] = "normal",
    ) -> CallToolResult:
        from .evidence_inspection import call_view

        result = _call_surface(
            locality_contract,
            tool_error,
            surface.structural_locality,
            target,
            max_depth=max_depth,
            ref_limit=ref_limit,
            result_mode=result_mode,
            supplied_observations=supplied_observations,
            response_mode=result_mode,
            presentation=presentation,
            view=view,
        )
        if view == "witnesses":
            from mcp.types import CallToolResult, TextContent

            from .caller_witness_text import caller_witness_text

            return CallToolResult(
                content=[TextContent(type="text", text=caller_witness_text(result))],
                structured_content=result,
            )
        return _compact_json_tool_result(
            result, display=call_view(result) if view == "calls" else None
        )

    _register_json_mirror_tool(
        server, locality_contract, annotations, structural_locality
    )


def _register_navigation_profile_tool(
    server: MCPServer,
    surface: HashmarksMcpSurface,
    annotations: ToolAnnotations,
    tool_error: type[Exception],
) -> None:
    contract = tool_contract("navigation_profile")

    def navigation_profile(  # noqa: PLR0913 - mirror independent public query bounds
        targets: Annotated[list[str] | None, _SdkHelp(_help.NAV_TARGETS_HELP)] = None,
        path: Annotated[str | None, _SdkHelp(_help.NAV_PATH_HELP)] = None,
        limit: Annotated[_SourceInteger | None, _SdkHelp(_help.NAV_LIMIT_HELP)] = None,
        callers: Annotated[
            bool, _StrictSdkBoolean, _SdkHelp(_help.NAV_CALLERS_HELP)
        ] = False,
        overlap: Annotated[
            bool, _StrictSdkBoolean, _SdkHelp(_help.NAV_OVERLAP_HELP)
        ] = False,
        overlap_cursor: Annotated[str | None, _SdkHelp(_help.NAV_CURSOR_HELP)] = None,
        overlap_file_limit: Annotated[
            _SourceInteger | None, _SdkHelp(_help.NAV_FILE_LIMIT_HELP)
        ] = None,
        overlap_preview: Annotated[str | None, _SdkHelp(_help.NAV_PREVIEW_HELP)] = None,
        result_mode: Annotated[
            Literal["default", "diagnostics", "caller-brief"],
            _SdkHelp(_help.NAV_MODE_HELP),
        ] = "default",
        presentation: _Presentation = "none",
    ) -> CallToolResult:
        result = _call_surface(
            contract,
            tool_error,
            surface.navigation_profile,
            targets,
            callers=callers,
            overlap=overlap,
            overlap_cursor=overlap_cursor,
            overlap_file_limit=overlap_file_limit,
            overlap_preview=overlap_preview,
            result_mode=result_mode,
            response_mode=result_mode,
            path=path,
            limit=limit,
            presentation=presentation,
        )
        return _compact_json_tool_result(result)

    _register_json_mirror_tool(server, contract, annotations, navigation_profile)


def _register_evidence_comparison_tool(
    server: MCPServer,
    surface: HashmarksMcpSurface,
    annotations: ToolAnnotations,
    tool_error: type[Exception],
) -> None:
    """Expose native two-endpoint comparisons with no history or execution state."""
    contract = tool_contract("evidence_comparison")

    def evidence_comparison(  # noqa: PLR0913 - explicit diagnostic qualification inputs
        before: Annotated[dict[str, Any], _SdkHelp(_help.BEFORE_PACKET_HELP)],
        after: Annotated[dict[str, Any], _SdkHelp(_help.AFTER_PACKET_HELP)],
        result_mode: _EvidenceComparisonResultMode = contract.default_response_mode,
        changed_paths: Annotated[
            list[str] | None, _SdkHelp(_help.CHANGED_PATHS_HELP)
        ] = None,
        change_set_complete: bool = False,
        relationship_evidence: dict[str, Any] | None = None,
        before_source: dict[str, Any] | None = None,
        after_source: dict[str, Any] | None = None,
        presentation: _Presentation = "none",
    ) -> CallToolResult:
        result = _call_surface(
            contract,
            tool_error,
            surface.evidence_comparison,
            before,
            after,
            result_mode=result_mode,
            response_mode=result_mode,
            changed_paths=changed_paths,
            change_set_complete=change_set_complete,
            relationship_evidence=relationship_evidence,
            before_source=before_source,
            after_source=after_source,
            presentation=presentation,
        )
        return _compact_json_tool_result(result)

    _register_json_mirror_tool(server, contract, annotations, evidence_comparison)


def _register_tests_tool(
    server: MCPServer,
    surface: HashmarksMcpSurface,
    annotations: ToolAnnotations,
    tool_error: type[Exception],
) -> None:
    contract = tool_contract("tests")

    def tests(
        query: Annotated[
            str, _SdkTextBounds(MCP_MAX_QUERY_CHARS), _SdkHelp(_help.FIND_QUERY_HELP)
        ],
        max_depth: Annotated[
            _SourceInteger,
            _SdkBounds(MCP_TEST_NAVIGATION_MAX_DEPTH),
            _SdkHelp(_help.MAX_DEPTH_HELP),
        ] = MCP_TEST_NAVIGATION_MAX_DEPTH,
        limit: Annotated[
            Annotated[_SourceInteger, _SdkBounds(MCP_TEST_NAVIGATION_MAX_LIMIT)] | None,
            _SdkHelp(MCP_TEST_NAVIGATION_LIMIT_HELP),
        ] = None,
        result_mode: _TestNavigationResultMode = contract.default_response_mode,
        presentation: _Presentation = "none",
    ) -> CallToolResult:
        result = _call_surface(
            contract,
            tool_error,
            surface.tests,
            query,
            max_depth=max_depth,
            limit=limit,
            result_mode=result_mode,
            response_mode=result_mode,
            presentation=presentation,
        )
        return _compact_json_tool_result(result)

    _register_json_mirror_tool(server, contract, annotations, tests)


def _apply_tool_projection(server: MCPServer, selected_tools: tuple[str, ...]) -> None:
    selected = set(selected_tools)
    for name in MCP_TOOL_NAMES:
        if name not in selected:
            server.remove_tool(name)


def build_server(
    workspace: str | Path = ".",
    *,
    state_dir: str | Path | None = None,
    tool_names: tuple[str, ...] | list[str] | None = None,
    query_surfaces: tuple[str, ...] | list[str] | None = None,
) -> MCPServer:
    _server_type, ToolAnnotations, ToolError = _sdk()
    from .mcp_sdk_server import McpServerBinding, create_sdk_server

    selected_tools, selected_query_surfaces = _projection_selection(
        tool_names,
        query_surfaces,
    )
    surface = HashmarksMcpSurface(
        str(workspace), state_dir=None if state_dir is None else str(state_dir)
    )
    server = create_sdk_server(
        MCP_SERVER_NAME,
        description=MCP_SERVER_DESCRIPTION,
        instructions=_projection_instructions(
            selected_tools,
            None if query_surfaces is None else selected_query_surfaces,
        ),
        version=__version__,
        binding=McpServerBinding(
            surface, selected_tools, selected_query_surfaces, query_surfaces is not None
        ),
    )
    annotations = ToolAnnotations(
        read_only_hint=MCP_READ_ONLY_ANNOTATIONS["readOnlyHint"],
        destructive_hint=MCP_READ_ONLY_ANNOTATIONS["destructiveHint"],
        idempotent_hint=MCP_READ_ONLY_ANNOTATIONS["idempotentHint"],
        open_world_hint=MCP_READ_ONLY_ANNOTATIONS["openWorldHint"],
    )

    repository_context_contract = tool_contract("repository_context")

    def repository_context(
        max_areas: Annotated[int, _SdkHelp("maximum orientation area rows")] = 12,
        presentation: _Presentation = "none",
        result_mode: Annotated[
            Literal["default", "toc"],
            _SdkHelp("toc returns only authored documentation locators"),
        ] = "default",
        toc_query: Annotated[
            str | list[str] | None,
            _SdkHelp(
                "optional documentation topic or up to three topics in one request; empty text lists bounded authored headings and links"
            ),
        ] = None,
    ) -> CallToolResult:
        result = _call_surface(
            repository_context_contract,
            ToolError,
            surface.repository_context,
            max_areas=max_areas,
            presentation=presentation,
            toc_query=toc_query,
            result_mode=result_mode,
            response_mode=result_mode,
        )
        return _compact_json_tool_result(result)

    _register_json_mirror_tool(
        server, repository_context_contract, annotations, repository_context
    )

    find_contract = tool_contract("find")

    def find(
        query: Annotated[str, _SdkHelp(_help.FIND_QUERY_HELP)],
        limit: _ResultLimit = FIND_DEFAULT_OPTIONS.limit,
        presentation: _Presentation = "none",
        result_mode: Annotated[
            Literal["default", "member-brief", "source-tests"],
            _SdkHelp(
                "source-tests focuses source and test evidence; member-brief adds direct coding relationships"
            ),
        ] = "default",
    ) -> CallToolResult:
        result = _call_surface(
            find_contract,
            ToolError,
            surface.find,
            query,
            limit=limit,
            presentation=presentation,
            result_mode=result_mode,
            response_mode=result_mode,
        )
        return _compact_json_tool_result(result)

    _register_json_mirror_tool(server, find_contract, annotations, find)

    _register_task_evidence_tool(server, surface, annotations, ToolError)

    change_impact_contract = tool_contract("change_impact")

    def change_impact(
        task: _TaskQuestion,
        changed_paths: _ChangedPaths,
        max_depth: _MaxDepth = CHANGE_IMPACT_DEFAULT_REQUEST.options.max_depth,
        changed_line_spans: Annotated[
            list[dict[str, object]] | None, _SdkHelp(_help.CHANGED_LINES_HELP)
        ] = None,
        presentation: _Presentation = "none",
    ) -> CallToolResult:
        result = _call_surface(
            change_impact_contract,
            ToolError,
            surface.change_impact,
            task,
            changed_paths,
            max_depth=max_depth,
            changed_line_spans=changed_line_spans,
            presentation=presentation,
        )
        return _compact_json_tool_result(result)

    _register_json_mirror_tool(
        server, change_impact_contract, annotations, change_impact
    )

    correlate_evidence_contract = tool_contract("correlate_evidence")

    def correlate_evidence(
        bundles: Annotated[
            list[dict[str, Any]], _SdkHelp(_help.CORRELATION_BUNDLES_HELP)
        ],
        path_mappings: Annotated[
            list[dict[str, Any]] | None, _SdkHelp(_help.PATH_MAPPINGS_HELP)
        ] = None,
        previous_correlation: Annotated[
            dict[str, Any] | None, _SdkHelp(_help.PREVIOUS_CORRELATION_HELP)
        ] = None,
        include_relationships: Annotated[
            bool, _SdkHelp(_help.RELATIONSHIPS_HELP)
        ] = True,
        relationship_limit_per_path: Annotated[
            int, _SdkHelp(_help.RELATIONSHIP_LIMIT_HELP)
        ] = 100,
        presentation: _Presentation = "none",
    ) -> CallToolResult:
        result = _call_surface(
            correlate_evidence_contract,
            ToolError,
            surface.correlate_evidence,
            bundles,
            path_mappings=path_mappings,
            previous_correlation=previous_correlation,
            include_relationships=include_relationships,
            relationship_limit_per_path=relationship_limit_per_path,
            presentation=presentation,
        )
        return _compact_json_tool_result(result)

    _register_json_mirror_tool(
        server, correlate_evidence_contract, annotations, correlate_evidence
    )

    dependency_codemap_contract = tool_contract("dependency_codemap")

    def dependency_codemap(
        snapshot: Annotated[
            dict[str, object], _SdkHelp(_help.DEPENDENCY_SNAPSHOT_HELP)
        ],
        queries: Annotated[
            list[dict[str, object]] | None, _SdkHelp(_help.DEPENDENCY_QUERIES_HELP)
        ] = None,
        previous_observation: Annotated[
            dict[str, object] | None, _SdkHelp(_help.PREVIOUS_OBSERVATION_HELP)
        ] = None,
        result_mode: Annotated[
            _DependencyCodemapResultMode, _SdkHelp(_help.DEPENDENCY_MODE_HELP)
        ] = (dependency_codemap_contract.default_response_mode),
        presentation: _Presentation = "none",
    ) -> CallToolResult:
        result = _call_surface(
            dependency_codemap_contract,
            ToolError,
            surface.dependency_codemap,
            snapshot,
            queries,
            previous_observation=previous_observation,
            result_mode=result_mode,
            response_mode=result_mode,
            presentation=presentation,
        )
        return _compact_json_tool_result(result)

    _register_json_mirror_tool(
        server, dependency_codemap_contract, annotations, dependency_codemap
    )

    _register_repository_declarations_tool(server, surface, annotations, ToolError)

    _register_post_change_tool(server, surface, annotations, ToolError)

    _register_agent_evidence_tools(
        server,
        surface,
        annotations,
        ToolError,
        query_surfaces=selected_query_surfaces,
    )
    _register_navigation_profile_tool(server, surface, annotations, ToolError)
    _register_evidence_comparison_tool(server, surface, annotations, ToolError)

    if "tests" in selected_tools:
        _register_tests_tool(server, surface, annotations, ToolError)

    _apply_tool_projection(server, selected_tools)

    return server


def run_stdio(
    workspace: str | Path = ".",
    *,
    state_dir: str | Path | None = None,
    tool_names: tuple[str, ...] | list[str] | None = None,
    query_surfaces: tuple[str, ...] | list[str] | None = None,
) -> None:
    server = build_server(
        workspace,
        state_dir=state_dir,
        tool_names=tool_names,
        query_surfaces=query_surfaces,
    )
    try:
        server.run(transport="stdio")
    finally:
        surface = getattr(server, "_hashmarks_surface", None)
        if surface is not None:
            surface.close()
