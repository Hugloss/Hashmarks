from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from functools import wraps
from typing import TypeVar, cast

OPERATION_CONTRACT_SCHEMA = "hashmarks.operation-contract.v1"

# The same selectors have different defaults on the two transports.
TASK_MODE_HELP = (
    "initial omits source bodies and bounds retrieval. "
    "default returns the full v5 packet with bounded source."
)
TASK_BUDGET_HELP = (
    "maximum estimated tokens of source evidence, excluding the rest of the response"
)
TASK_LIMIT_HELP = "maximum candidate rows returned. Omitted candidates may still exist"
TASK_ROLE_HELP = "maximum candidates per evidence role (edit, verify, contract)"
TASK_QUERY_HELP = "behavior or repository question to observe, not a command to execute"
FIND_QUERY_HELP = "known path or symbol name, or indexed search terms"
TARGET_HELP = "exact repository-relative path::qualname"
CHANGED_PATHS_HELP = "repository-relative changed paths supplied by the caller"
MAX_DEPTH_HELP = "maximum relationship hops to follow"
REF_LIMIT_HELP = "maximum indexed reference candidates per symbol"
TEST_NAVIGATION_DEFAULT_LIMIT = 12
TEST_NAVIGATION_MODE_HELP = (
    "navigation orders a bounded test-path view; default returns the exact full "
    "v1 test and affected-file lists"
)
TEST_NAVIGATION_LIMIT_HELP = (
    "maximum displayed test-path witnesses (navigation mode only); "
    "use the observed test count to request every ordered witness"
)

PRESENTATION_HELP = (
    "add a structured, compact or text evidence projection; changes readability "
    "only and can increase total bytes"
)
SUPPLIED_OBSERVATIONS_HELP = (
    "captured LSP observations used to qualify, never replace, repository evidence"
)
LOCALITY_MODE_HELP = (
    "default includes bounded calls and references; relationships selects explicit "
    "semantic relationship claims; dependents returns bounded incoming calls, name mentions and related tests; dependents-context adds selected caller and name-match source lines; dependents-witnesses groups bounded source lines by caller/reference kind; "
    "member returns exact bounded source, direct calls and test-path witnesses without callee traversal; "
    "member-brief retains source and positive coding locators; source-tests omits call graphs for source/test focus"
)
NAV_TARGETS_HELP = "exact symbol targets instead of automatic selection"
NAV_PATH_HELP = "scope automatic selection to a file or directory"
NAV_LIMIT_HELP = "maximum automatic selections (default 5, up to 16)"
NAV_CALLERS_HELP = (
    "include bounded exact caller locations per target in JSON. "
    "Use structural locality in dependents mode for possible name mentions."
)
NAV_OVERLAP_HELP = (
    "also compare names, Python bodies and default settings across scoped files"
)
NAV_CURSOR_HELP = "join cursor_prefix and next_cursor or next_sites_cursor from the same overlap query"
NAV_FILE_LIMIT_HELP = "maximum files compared by overlap (default 256, up to 4096; source byte bound unchanged)"
NAV_PREVIEW_HELP = "wide returns up to 32 groups per overlap family and 8 sites per group (default 8/4); repeat on continuations"
NAV_MODE_HELP = "return a profile, include measured costs, or show only incoming caller evidence for explicit targets (caller-brief)"
SOURCE_BYTES_HELP = (
    "maximum admitted source bytes; range, ecmascript or bindings mode only"
)
SOURCE_LIMIT_HELP = "maximum source facts returned; omitted facts are not absence"
SOURCE_MODE_HELP = (
    "member: one source member observation; range: exact byte range; "
    "ecmascript: syntax facts; bindings: qualified source-local bindings; anchors: explicit physical lines across members"
)
FINDINGS_SCOPE_HELP = "path to inspect (default analyzer-nominated paths)"
CHANGED_LINES_HELP = (
    "explicit 1-based inclusive source lines for reported changed paths"
)
PREVIOUS_V5_HELP = "full default-mode task evidence v5 packet with no presentation"
PREVIOUS_OBSERVATION_HELP = "prior observation packet supplied by the caller"
CORRELATION_BUNDLES_HELP = "producer-normalized evidence bundles, not raw logs"
PATH_MAPPINGS_HELP = "caller-supplied producer-to-repository path mappings"
PREVIOUS_CORRELATION_HELP = "prior qualified correlation supplied by the caller"
RELATIONSHIPS_HELP = "include available qualified relationship evidence"
RELATIONSHIP_LIMIT_HELP = "maximum relationship rows per path"
DEPENDENCY_SNAPSHOT_HELP = "caller-supplied dependency evidence snapshot"
DEPENDENCY_QUERIES_HELP = "bounded factual queries available only in observation mode"
DEPENDENCY_MODE_HELP = "observation returns dependency evidence; explain states its authority; compare uses a prior observation"
DECLARATION_SELECTION_HELP = "selected registered source providers; discovery mode only"
QUERY_SURFACE_HELP = "one advertised bounded repository-intelligence facet"
QUERY_PROFILE_HELP = "evidence density profile, not a new source of repository facts"
MEMBER_PATH_HELP = "exact repository-relative member for verification explanation"
PREVIOUS_SNAPSHOT_HELP = "caller-supplied prior snapshot for delta; no server history"
BEFORE_PACKET_HELP = "earlier comparison evidence packet"
AFTER_PACKET_HELP = "later comparison evidence packet"

CLI_PRESENTATION_HELP = PRESENTATION_HELP + ". Projection is alongside native JSON."
CLI_TASK_MODE_HELP = (
    f"{TASK_MODE_HELP} CLI uses default unless specified. "
    "For readable initial evidence use --presentation text. "
    "Save the default packet with --presentation none for post-change."
)
CLI_SUPPLIED_OBSERVATIONS_HELP = "JSON file of " + SUPPLIED_OBSERVATIONS_HELP
CLI_LOCALITY_EXAMPLES = (
    "Preview callers across files. Dynamic calls can be missing.\n"
    "  hashmarks structural-locality prices.py::total --result-mode dependents\n"
    "Use --result-mode dependents-witnesses --plain for grouped source witnesses.\n"
    "Expand omitted caller rows within the same reference limit.\n"
    "  hashmarks structural-locality prices.py::total --max-depth 0"
)

TASK_SHORTER_REQUEST = (
    "For readable bounded evidence use CLI --result-mode initial --presentation text "
    "or MCP result_mode=initial. "
    "MCP view=first_look shortens text only. For detail request default again. "
    "A new observation can differ."
)


@dataclass(frozen=True, slots=True)
class OperationContract:
    operation: str
    modes: tuple[tuple[str, str], ...]
    description: str = ""
    json_request_help: str = ""

    def __post_init__(self) -> None:
        if not self.operation.strip():
            raise ValueError("operation must not be empty")
        if not self.modes:
            raise ValueError(f"operation contract has no modes: {self.operation}")
        names = [mode for mode, _schema in self.modes]
        schemas = [schema for _mode, schema in self.modes]
        if len(set(names)) != len(names):
            raise ValueError(f"duplicate operation mode: {self.operation}")
        if any(not mode.strip() for mode in names):
            raise ValueError(f"operation mode must not be empty: {self.operation}")
        if any(not schema.strip() for schema in schemas):
            raise ValueError(f"operation schema must not be empty: {self.operation}")

    @property
    def default_mode(self) -> str:
        return self.modes[0][0]

    @property
    def default_schema(self) -> str:
        return self.modes[0][1]

    def schema_for_mode(self, mode: str | None = None) -> str:
        selected = self.default_mode if mode is None else mode
        for candidate, schema in self.modes:
            if candidate == selected:
                return schema
        raise ValueError(
            f"unknown Hashmarks operation mode for {self.operation}: {selected}"
        )

    def mode_map(self) -> dict[str, str]:
        return dict(self.modes)


OPERATION_CONTRACTS = (
    OperationContract(
        "evidence_presentation",
        (
            ("projection", "hashmarks.evidence-presentation.v1"),
            ("envelope", "hashmarks.evidence-presentation-envelope.v1"),
        ),
    ),
    OperationContract(
        "repository_context",
        (
            ("default", "hashmarks.repository-capsule.v1"),
            ("toc", "hashmarks.repository-toc.v1"),
        ),
        description=(
            "Use for broad repository orientation only: freshness, languages, areas, topology; "
            "result_mode=toc for authored documentation locators. Not for behavior ownership or which tests are relevant."
        ),
    ),
    OperationContract(
        "find",
        (
            ("default", "hashmarks.find.v2"),
            ("member-brief", "hashmarks.find-member-brief.v1"),
            ("source-tests", "hashmarks.find-source-tests.v1"),
        ),
        description=(
            "Use when you already know an exact path or symbol name, or Python --flag. "
            "source-tests for code/tests; member-brief for calls. If implementation is unknown, find ownership."
        ),
    ),
    OperationContract(
        "task_evidence",
        (
            ("default", "hashmarks.task-evidence.v5"),
            ("initial", "hashmarks.task-evidence-initial.v2"),
        ),
        description=(
            "Use first when behavior is described but implementation path is unknown. "
            "Find owning file/function, source/next-read, relevant tests, freshness."
        ),
    ),
    OperationContract(
        "change_impact",
        (("default", "hashmarks.task-change-impact.v1"),),
        description=(
            "After reported changed paths, show structural and verifier evidence. "
            "Optional changed line spans prove source-bound indexed symbol overlap, "
            "not runtime impact."
        ),
    ),
    OperationContract(
        "correlate_evidence",
        (("default", "hashmarks.evidence-correlation.v2"),),
        description=(
            "Correlate bounded external or derived observations to repository "
            "evidence while preserving ambiguity, provenance, completeness, and "
            "source equivalence."
        ),
        json_request_help=(
            f"JSON file with bundles ({CORRELATION_BUNDLES_HELP}); optional path_mappings "
            f"({PATH_MAPPINGS_HELP}), previous_correlation ({PREVIOUS_CORRELATION_HELP}), "
            f"include_relationships ({RELATIONSHIPS_HELP}), relationship_limit_per_path "
            f"({RELATIONSHIP_LIMIT_HELP})."
        ),
    ),
    OperationContract(
        "dependency_codemap",
        (
            ("observation", "hashmarks.dependency-codemap.v1"),
            ("explain", "hashmarks.dependency-resolution-explain.v1"),
            ("compare", "hashmarks.dependency-resolution-delta.v3"),
        ),
        description=(
            "Project dependency evidence as observation, explanation, or explicit "
            "endpoint comparison without executing a package manager."
        ),
        json_request_help=(
            f"JSON file with snapshot ({DEPENDENCY_SNAPSHOT_HELP}); optional queries "
            f"({DEPENDENCY_QUERIES_HELP}), previous_observation ({PREVIOUS_OBSERVATION_HELP}), "
            f"result_mode ({DEPENDENCY_MODE_HELP})."
        ),
    ),
    OperationContract(
        "dependency_consumers",
        (("default", "hashmarks.dependency-consumers.v1"),),
    ),
    OperationContract(
        "dependency_projection",
        (("default", "hashmarks.dependency-projection.v1"),),
    ),
    OperationContract(
        "dependency_verification",
        (("default", "hashmarks.dependency-verification.v1"),),
    ),
    OperationContract(
        "repository_declarations",
        (
            ("observation", "hashmarks.repository-declarations.v1"),
            ("explain", "hashmarks.repository-declaration-explain.v1"),
            ("discovery", "hashmarks.repository-declaration-discovery.v1"),
        ),
        description=(
            "Observe or explain repository declarations, or discover source syntax "
            "from explicitly selected source paths. Preserve provenance, ambiguity, "
            "coverage, and freshness."
        ),
    ),
    OperationContract(
        "post_change",
        (("default", "hashmarks.task-post-change-delta.v2"),),
        description=(
            "Compare reported edits with pre-edit evidence before another request "
            "advances the retained generation. Observe changed and reusable facts."
        ),
    ),
    OperationContract(
        "source_observation",
        (
            ("member", "hashmarks.source-observation.v1"),
            ("scope", "hashmarks.scoped-source-occurrences.v1"),
            ("literals", "hashmarks.scoped-source-literal-set.v1"),
            ("anchors", "hashmarks.scoped-source-line-anchors.v1"),
            ("range", "hashmarks.source-range-receipt.v1"),
            ("ecmascript", "hashmarks.ecmascript-source-observation.v1"),
            ("bindings", "hashmarks.source-bindings.v1"),
        ),
        description=(
            "Observe bounded facts for selected source paths; runtime targets remain "
            "unknown."
        ),
    ),
    OperationContract(
        "repository_evidence",
        (
            ("observation", "hashmarks.repository-evidence-bindings.v1"),
            ("coverage", "hashmarks.repository-evidence-coverage.v1"),
            ("membership", "hashmarks.verification-membership-observation.v1"),
        ),
        description=(
            "Observe exact bindings, changed-path coverage, or supplied verification "
            "membership. Preserve source revisions, scope, and caller claims; "
            "collection and execution remain external."
        ),
    ),
    OperationContract(
        "source_range_receipt", (("default", "hashmarks.source-range-receipt.v1"),)
    ),
    OperationContract(
        "source_ecmascript",
        (("default", "hashmarks.ecmascript-source-observation.v1"),),
    ),
    OperationContract(
        "source_bindings",
        (("default", "hashmarks.source-bindings.v1"),),
    ),
    OperationContract(
        "verification_membership",
        (("default", "hashmarks.verification-membership-observation.v1"),),
    ),
    OperationContract(
        "verification_nomination",
        (("default", "hashmarks.verification-nomination.v1"),),
    ),
    OperationContract(
        "changed_set_verification",
        (("default", "hashmarks.changed-set-verification.v1"),),
    ),
    OperationContract(
        "verification_nomination_binding",
        (("default", "hashmarks.verification-nomination-binding.v1"),),
    ),
    OperationContract(
        "evidence_comparison",
        (
            ("structural", "hashmarks.structural-locality-delta.v1"),
            ("bindings", "hashmarks.repository-evidence-binding-delta.v1"),
            ("diagnostics", "hashmarks.diagnostic-observation-delta.v1"),
            ("relationships", "hashmarks.semantic-relationship-delta.v1"),
        ),
        description=(
            "Compare structural, binding, diagnostic, or qualified relationship "
            "endpoints. Keep native incomparability and collection uncertainty; never "
            "infer fixes."
        ),
    ),
    OperationContract("projects", (("default", "hashmarks.codemap-projects.v1"),)),
    OperationContract("outline", (("default", "hashmarks.outline.v1"),)),
    OperationContract("grep", (("default", "hashmarks.grep.v1"),)),
    OperationContract(
        "structural",
        (("default", "hashmarks.structural-search.v1"),),
    ),
    OperationContract("symbol", (("default", "hashmarks.symbol.v1"),)),
    OperationContract("source", (("default", "hashmarks.source.v1"),)),
    OperationContract(
        "affected",
        (("default", "hashmarks.codemap-affected.v1"),),
    ),
    OperationContract(
        "tests",
        (
            ("default", "hashmarks.codemap-tests.v1"),
            ("navigation", "hashmarks.codemap-test-navigation.v1"),
        ),
        description="Observe structurally related test paths, not tests to execute.",
    ),
    OperationContract(
        "structural_locality",
        (
            ("default", "hashmarks.structural-locality.v1"),
            ("relationships", "hashmarks.semantic-relationship-observation.v1"),
            ("dependents", "hashmarks.structural-dependents.v1"),
            ("dependents-context", "hashmarks.structural-dependents-context.v1"),
            ("dependents-witnesses", "hashmarks.structural-dependents-witnesses.v1"),
            ("member", "hashmarks.structural-member.v1"),
            ("member-brief", "hashmarks.structural-member-brief.v1"),
            ("source-tests", "hashmarks.structural-source-tests.v1"),
        ),
        description=(
            "Observe static calls, exact callers, unresolved targets, verifier paths "
            "and direct SCIP or supplied LSP relationship claims for one exact "
            "symbol."
        ),
    ),
    OperationContract(
        "navigation_profile",
        (
            ("default", "hashmarks.navigation-profile.v1"),
            ("diagnostics", "hashmarks.navigation-profile-diagnostics.v1"),
            ("caller-brief", "hashmarks.navigation-callers.v1"),
        ),
        description=(
            "Profile exact symbols or longest indexed functions with one-hop "
            "navigation and optional bounded overlap."
        ),
    ),
    OperationContract(
        "structural_locality_delta",
        (
            ("default", "hashmarks.structural-locality-delta.v1"),
            ("relationships", "hashmarks.semantic-relationship-delta.v1"),
        ),
    ),
    OperationContract("context", (("default", "hashmarks.context-pack.v2"),)),
    OperationContract(
        "repository_findings",
        (("default", "hashmarks.repository-findings.v1"),),
        description=(
            "Read repository import, cache-ownership, concurrency and qualified "
            "filesystem check/use findings without starting analysis tools or "
            "choosing repairs."
        ),
    ),
    OperationContract(
        "import_ownership",
        (("default", "hashmarks.import-ownership.v2"),),
    ),
    OperationContract(
        "concurrency_risk",
        (("default", "hashmarks.concurrency-risk.v1"),),
    ),
    OperationContract(
        "verification_ownership",
        (("default", "hashmarks.verification-ownership.v2"),),
    ),
    OperationContract(
        "repository_ownership",
        (("default", "hashmarks.authority-ownership-graph.v3"),),
    ),
    OperationContract(
        "cache_ownership",
        (("default", "hashmarks.cache-ownership.v1"),),
    ),
    OperationContract(
        "cache_invalidation_ownership",
        (("default", "hashmarks.cache-invalidation-ownership.v1"),),
    ),
    OperationContract(
        "task_action_map",
        (("default", "hashmarks.task-action-map.v1"),),
    ),
    OperationContract(
        "verification_relevance",
        (("default", "hashmarks.verification-relevance.v1"),),
    ),
    OperationContract(
        "ownership_relation_graph",
        (("default", "hashmarks.ownership-relation-graph.v1"),),
    ),
    OperationContract(
        "task_decision_packet",
        (("default", "hashmarks.task-decision-packet.v2"),),
    ),
    OperationContract(
        "task_decision_brief",
        (("default", "hashmarks.task-decision-brief.v1"),),
    ),
    OperationContract(
        "task_action_brief",
        (("default", "hashmarks.task-action-brief.v1"),),
    ),
    OperationContract(
        "task_decision_brief_budget_sweep",
        (("default", "hashmarks.task-decision-brief-budget-sweep.v1"),),
    ),
    OperationContract(
        "repository_intelligence_query",
        (("default", "hashmarks.repository-intelligence-query.v1"),),
        description=(
            "Read-only bounded repository-intelligence facets: change description, "
            "profile, snapshot, delta, freshness, verification explanation, "
            "cross-repository and evidence economics."
        ),
        json_request_help=(
            f"JSON file with surface_name ({QUERY_SURFACE_HELP}) and task ({TASK_QUERY_HELP}); "
            f"optional changed_paths ({CHANGED_PATHS_HELP}), profile ({QUERY_PROFILE_HELP}), "
            f"member_path ({MEMBER_PATH_HELP}), previous_snapshot ({PREVIOUS_SNAPSHOT_HELP})."
        ),
    ),
    OperationContract(
        "refresh_after_change_delta",
        (("default", "hashmarks.refresh-delta.v1"),),
    ),
    OperationContract(
        "refresh_after_change_brief",
        (("default", "hashmarks.post-change-refresh-brief.v1"),),
    ),
    OperationContract(
        "refresh_after_change",
        (("default", "hashmarks.post-change-refresh.v1"),),
    ),
)

_OPERATION_BY_NAME = {contract.operation: contract for contract in OPERATION_CONTRACTS}


def operation_contract(operation: str) -> OperationContract:
    try:
        return _OPERATION_BY_NAME[operation]
    except KeyError as exc:
        raise ValueError(f"unknown Hashmarks operation: {operation}") from exc


def registered_operations() -> tuple[str, ...]:
    return tuple(_OPERATION_BY_NAME)


def require_registered_operation(operation: str) -> OperationContract:
    return operation_contract(operation)


def operation_description(operation: str) -> str:
    """Shared question answered by an advertised operation, independent of transport."""
    return operation_contract(operation).description


def operation_schema(operation: str, mode: str | None = None) -> str:
    return operation_contract(operation).schema_for_mode(mode)


def operation_modes(operation: str) -> dict[str, str]:
    return operation_contract(operation).mode_map()


def operation_default_mode(operation: str) -> str:
    return operation_contract(operation).default_mode


def require_operation_mode(operation: str, mode: str | None = None) -> str:
    selected = operation_default_mode(operation) if mode is None else mode
    allowed = operation_modes(operation)
    if selected not in allowed:
        raise ValueError(f"result_mode must be one of: {', '.join(allowed)}")
    return selected


def validate_operation_response(
    operation: str,
    value: object,
    *,
    mode: str | None = None,
) -> dict[str, object]:
    contract = require_registered_operation(operation)
    if not isinstance(value, dict):
        raise RuntimeError(
            f"Hashmarks operation {operation} returned a non-object response"
        )
    expected = contract.schema_for_mode(mode)
    actual = value.get("schema")
    if actual != expected:
        raise RuntimeError(
            "Hashmarks operation response schema drift: "
            f"operation={operation} mode={mode or contract.default_mode} "
            f"expected={expected} got={actual!r}"
        )
    return value


_OperationResponse = TypeVar(
    "_OperationResponse",
    bound=Callable[..., Mapping[str, object]],
)


def operation_response(
    operation: str,
    *,
    mode: str | None = None,
) -> Callable[[_OperationResponse], _OperationResponse]:
    """Bind one public core producer to its canonical operation response proof."""

    require_registered_operation(operation)

    def decorate(function: _OperationResponse) -> _OperationResponse:
        @wraps(function)
        def wrapped(*args: object, **kwargs: object) -> Mapping[str, object]:
            response = function(*args, **kwargs)
            validate_operation_response(operation, response, mode=mode)
            return response

        return cast(_OperationResponse, wrapped)

    return decorate


def operation_contract_manifest() -> dict[str, object]:
    mappings = [
        {
            "operation": contract.operation,
            "modes": contract.mode_map(),
        }
        for contract in OPERATION_CONTRACTS
    ]
    payload: dict[str, object] = {
        "schema": OPERATION_CONTRACT_SCHEMA,
        "mappings": mappings,
    }
    encoded = json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")
    payload["contract_identity"] = (
        "sha256:"
        + hashlib.sha256(
            OPERATION_CONTRACT_SCHEMA.encode("utf-8") + b"\0" + encoded
        ).hexdigest()
    )
    return payload
