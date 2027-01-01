from __future__ import annotations

import json
from dataclasses import dataclass
from threading import RLock
from typing import TYPE_CHECKING, Any, Literal, TypeVar, overload

from hashmarks.codemap.diagnostic_observation import diagnostic_observation_delta

from . import repository_retry
from .codemap import ChangeImpactOptions, CodeMap
from .codemap.change_impact import CHANGE_IMPACT_DEFAULT_REQUEST
from .codemap.diagnostic_endpoint import DIAGNOSTIC_ENDPOINT_MAX_BYTES
from .codemap.evidence_correlation import (
    CORRELATION_PACKET_MAX_BYTES,
    CORRELATION_REQUEST_MAX_BYTES,
)
from .codemap.evidence_packet import TASK_EVIDENCE_DEFAULT_OPTIONS
from .codemap.find_engine import FIND_DEFAULT_OPTIONS
from .codemap.navigation_profile import MAX_NAVIGATION_TARGETS
from .codemap.repository_declaration_contract import (
    MAX_PACKET_BYTES,
    MAX_REQUEST_BYTES,
)
from .codemap.repository_declaration_provider import MAX_DISCOVERY_PACKET_BYTES
from .codemap.repository_declaration_selection import source_declaration_providers
from .codemap.repository_intelligence_query import RepositoryIntelligenceQueryOptions
from .codemap.repository_source import SourceSymbolNotFound
from .codemap.scoped_source_anchors import validated_scoped_anchors
from .codemap.source_range_receipt import validate_source_range
from .codemap.structural_locality_model import DEFAULT_REF_LIMIT
from .codemap.task_evidence_initial import initial_response
from .codemap.task_evidence_types import (
    InitialTaskEvidenceEnvelope,
    PreviousTaskEvidence,
    TaskEvidencePacket,
    TaskPostChangeDelta,
)
from .file_store import UnstableFileError
from .mcp_contract import (
    MCP_ERROR_REASONS,
    MCP_ERROR_RECOVERY_AUTHORITY,
    MCP_ERROR_SCHEMA,
    MCP_MAX_QUERY_CHARS,
    MCP_TEST_NAVIGATION_MAX_DEPTH,
    MCP_TEST_NAVIGATION_MAX_LIMIT,
)
from .operation_contract import (
    TEST_NAVIGATION_DEFAULT_LIMIT,
    operation_default_mode,
    operation_modes,
    operation_schema,
)
from .paths import normalize_relative_path
from .repository_retry import retry_transient_repository_race

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

_MAX_QUERY_CHARS = MCP_MAX_QUERY_CHARS
_MAX_TASK_CHARS = 16_384
_UNAVAILABLE_LOCALITY_TARGET = (
    "Target unavailable. Check the workspace and visible path::qualname with find."
)
_MAX_CHANGED_PATHS = 256
MCP_MAX_LIMIT = 50
MCP_MAX_PER_ROLE = 8
MCP_MAX_CONTEXT_LINES = 1
MCP_MAX_SOURCE_BYTES = 8_388_608
MCP_MAX_TOKEN_BUDGET = 8_192
_MAX_PREVIOUS_EVIDENCE_BYTES = 262_144
_MAX_TASK_BASELINES = 4
_MAX_DEPENDENCY_CODEMAP_BYTES = 1_048_576
_MAX_DEPENDENCY_QUERIES = 32

_T = TypeVar("_T")


@dataclass(frozen=True)
class TaskEvidenceRetention:
    """The observed packet identity and actual same-server retention outcome."""

    identity: str
    retained_identity: str | None


class McpSurfaceError(ValueError):
    """Caller-visible Hashmarks MCP failure with one stable reason code."""

    def __init__(self, message: str, *, reason: str = "invalid-request") -> None:
        if reason not in MCP_ERROR_REASONS:
            raise RuntimeError(f"unknown Hashmarks MCP error reason: {reason}")
        super().__init__(message)
        self.reason = reason

    def as_dict(self) -> dict[str, str]:
        return {
            "schema": MCP_ERROR_SCHEMA,
            "reason": self.reason,
            "message": str(self),
            "recovery_authority": MCP_ERROR_RECOVERY_AUTHORITY,
        }

    def transport_message(self) -> str:
        return json.dumps(
            self.as_dict(),
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
        )


def _value_error_reason(message: str) -> str:
    lowered = message.lower()
    if "repository-mismatch" in lowered or "repository binding mismatch" in lowered:
        return "stale-or-foreign-evidence"
    if "codemap-generation-mismatch" in lowered:
        return "stale-or-foreign-evidence"
    if "unsupported " in lowered:
        return "unsupported-semantic"
    if "continuity mismatch" in lowered:
        return "continuity-mismatch"
    if "mismatch" in lowered and (
        lowered.startswith("previous ") or lowered.startswith("before ")
    ):
        return "continuity-mismatch"
    return "invalid-request"


def _surface_value_error(exc: ValueError) -> McpSurfaceError:
    message = str(exc)
    return McpSurfaceError(message, reason=_value_error_reason(message))


def _bounded_text(
    value: str,
    *,
    name: str,
    maximum: int,
    allow_empty: bool = False,
    strip: bool = True,
) -> str:
    if not isinstance(value, str):
        raise McpSurfaceError(f"{name} must be a string")
    text = value.strip() if strip else value
    if not text and not allow_empty:
        raise McpSurfaceError(f"{name} must not be empty")
    if len(text) > maximum:
        raise McpSurfaceError(f"{name} exceeds {maximum} characters")
    return text


def _test_navigation_query(query: str) -> str:
    # The query may be a literal filename, including meaningful spaces.
    value = _bounded_text(query, name="query", maximum=_MAX_QUERY_CHARS, strip=False)
    if not value.strip():
        raise McpSurfaceError("query must not be blank")
    return value


def _bounded_int(value: object, *, name: str, minimum: int, maximum: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise McpSurfaceError(f"{name} must be an integer")
    if value < minimum or value > maximum:
        raise McpSurfaceError(f"{name} must be between {minimum} and {maximum}")
    return value


def _source_result_limit(limit: int, result_mode: str) -> int:
    limit = _bounded_int(limit, name="limit", minimum=1, maximum=MCP_MAX_LIMIT)
    if result_mode in {"range", "anchors"} and limit != 50:
        raise McpSurfaceError(f"{result_mode} mode requires the default limit of 50")
    return limit


def _validate_source_literal(value: str) -> None:
    """Validate the exact source spelling, including any surrounding whitespace."""
    _bounded_text(value, name="literal", maximum=256, strip=False)
    if "\n" in value or "\r" in value:
        raise McpSurfaceError("literal must be an exact single-line string")


def _source_context_request(
    context_lines: int | dict[str, object],
    *,
    literal: str | None,
    result_mode: str,
) -> tuple[int, list[int], int]:
    """Validate exact line-context selection before CodeMap sync or source reads."""
    if not isinstance(context_lines, dict):
        radius = _bounded_int(
            context_lines,
            name="context_lines",
            minimum=0,
            maximum=MCP_MAX_CONTEXT_LINES,
        )
        if literal is None and radius:
            raise McpSurfaceError("context_lines requires a literal")
        return radius, [], 0
    if set(context_lines) != {"lines", "radius"}:
        raise McpSurfaceError("context_lines object requires exactly lines and radius")
    if result_mode != "member" or literal is not None:
        raise McpSurfaceError("line context requires member mode without a literal")
    if type(context_lines["radius"]) is not int or context_lines["radius"] != 1:
        raise McpSurfaceError("line context radius must be 1")
    requested = context_lines["lines"]
    if (
        not isinstance(requested, list)
        or not 1 <= len(requested) <= 8
        or any(type(line) is not int or line < 1 for line in requested)
        or len(set(requested)) != len(requested)
    ):
        raise McpSurfaceError("line context requires 1 to 8 distinct positive lines")
    return 0, sorted(requested), 1


def _source_anchor_request(
    paths: list[str], context: object, literal: str | None
) -> dict[str, list[int]]:
    if literal is not None:
        raise McpSurfaceError("anchors mode forbids literal")
    if (
        not isinstance(context, dict)
        or set(context) != {"anchors", "radius"}
        or type(context["radius"]) is not int
        or context["radius"] != 1
    ):
        raise McpSurfaceError(
            "anchors mode requires context_lines with anchors and radius 1"
        )
    try:
        selected = validated_scoped_anchors(context["anchors"])
        normalized = [normalize_relative_path(path, allow_root=False) for path in paths]
        if len(normalized) != len(selected) or set(normalized) != set(selected):
            raise ValueError(
                "anchor paths must match the explicit requested member set"
            )
    except ValueError as exc:
        raise _surface_value_error(exc) from exc
    return selected


def _baseline_bytes(value: object) -> bytes:
    return json.dumps(
        value,
        separators=(",", ":"),
        ensure_ascii=False,
        sort_keys=True,
        allow_nan=False,
    ).encode("utf-8")


def _previous_evidence(value: Mapping[str, object]) -> dict[str, object]:
    if not isinstance(value, dict):
        raise McpSurfaceError("previous_evidence must be an object")
    try:
        encoded = _baseline_bytes(value)
    except (TypeError, ValueError) as exc:
        raise McpSurfaceError(
            "previous_evidence must contain JSON-compatible values"
        ) from exc
    if len(encoded) > _MAX_PREVIOUS_EVIDENCE_BYTES:
        raise McpSurfaceError(
            f"previous_evidence exceeds {_MAX_PREVIOUS_EVIDENCE_BYTES} encoded bytes"
        )
    return dict(value)


def _comparison_bounds(packet: PreviousTaskEvidence) -> tuple[int, int]:
    retrieval = packet.get("retrieval")
    bounds = retrieval.get("bounds") if isinstance(retrieval, dict) else None
    if not isinstance(bounds, dict):
        return (
            TASK_EVIDENCE_DEFAULT_OPTIONS.limit,
            TASK_EVIDENCE_DEFAULT_OPTIONS.per_role,
        )
    return (
        _bounded_int(
            bounds.get("limit"), name="limit", minimum=1, maximum=MCP_MAX_LIMIT
        ),
        _bounded_int(
            bounds.get("per_role"), name="per_role", minimum=1, maximum=MCP_MAX_PER_ROLE
        ),
    )


def _bounded_json(value: _T, *, name: str, maximum: int, expected_type: type) -> _T:
    if not isinstance(value, expected_type):
        kind = "an object" if expected_type is dict else "a list"
        raise McpSurfaceError(f"{name} must be {kind}")
    try:
        encoded = json.dumps(value, separators=(",", ":"), ensure_ascii=False).encode(
            "utf-8"
        )
    except (TypeError, ValueError) as exc:
        raise McpSurfaceError(f"{name} must contain JSON-compatible values") from exc
    if len(encoded) > maximum:
        raise McpSurfaceError(f"{name} exceeds {maximum} encoded bytes")
    return value


def _diagnostic_source_options(
    result_mode: str,
    before_source: dict[str, Any] | None,
    after_source: dict[str, Any] | None,
) -> dict[str, Any]:
    if before_source is None and after_source is None:
        return {}
    if result_mode != "diagnostics":
        raise McpSurfaceError("source observations require diagnostics mode")
    if before_source is None or after_source is None:
        raise McpSurfaceError(
            "source correspondence requires both endpoint observations"
        )
    return {
        name: _bounded_json(
            value, name=name, maximum=DIAGNOSTIC_ENDPOINT_MAX_BYTES, expected_type=dict
        )
        for name, value in (
            ("before_source", before_source),
            ("after_source", after_source),
        )
    }


def _dependency_codemap_request(
    snapshot: dict[str, Any],
    queries: list[dict[str, Any]] | None,
    previous_observation: dict[str, Any] | None,
    result_mode: str,
) -> tuple[dict[str, Any], list[dict[str, Any]], dict[str, Any] | None, str]:
    raw_snapshot = _bounded_json(
        snapshot,
        name="snapshot",
        maximum=_MAX_DEPENDENCY_CODEMAP_BYTES,
        expected_type=dict,
    )
    raw_queries = [] if queries is None else queries
    if not isinstance(raw_queries, list):
        raise McpSurfaceError("queries must be a list")
    if len(raw_queries) > _MAX_DEPENDENCY_QUERIES:
        raise McpSurfaceError(f"queries exceeds {_MAX_DEPENDENCY_QUERIES} entries")
    bounded_queries = _bounded_json(
        raw_queries,
        name="queries",
        maximum=_MAX_DEPENDENCY_CODEMAP_BYTES,
        expected_type=list,
    )
    previous = (
        None
        if previous_observation is None
        else _bounded_json(
            previous_observation,
            name="previous_observation",
            maximum=_MAX_DEPENDENCY_CODEMAP_BYTES,
            expected_type=dict,
        )
    )
    mode = _bounded_text(result_mode, name="result_mode", maximum=32)
    return raw_snapshot, bounded_queries, previous, mode


def _changed_paths(values: list[str]) -> list[str]:
    if not isinstance(values, list) or not values:
        raise McpSurfaceError(
            "changed_paths must contain at least one repository-relative path"
        )
    if len(values) > _MAX_CHANGED_PATHS:
        raise McpSurfaceError(f"changed_paths exceeds {_MAX_CHANGED_PATHS} entries")
    paths = [
        _bounded_text(value, name="changed path", maximum=4_096, strip=False)
        for value in values
    ]
    if any(path.isspace() for path in paths):
        raise McpSurfaceError("changed path must not be empty")
    return paths


class HashmarksMcpSurface:
    """Small read-only MCP projection over one workspace-bound CodeMap.

    The gate serializes repository refresh and evidence reads so MCP consumers
    never observe the CodeMap's transient BUILDING generation. It does not add
    another freshness authority: CodeMap remains the owner of reconciliation.
    """

    def __init__(self, workspace: str = ".", *, state_dir: str | None = None) -> None:
        self._map = CodeMap(workspace, state_dir=state_dir)
        self._gate = RLock()
        # Disposable comparison inputs only. Never serve a current read from here.
        self._baselines: dict[str, tuple[bytes, bytes | None]] = {}

    def close(self) -> None:
        with self._gate:
            self._baselines.clear()
            self._map.close()

    def _read(self, operation: Callable[[], _T]) -> _T:
        with self._gate:
            try:
                return retry_transient_repository_race(operation)
            except (RuntimeError, UnstableFileError) as exc:
                if repository_retry.is_transient_repository_race(exc):
                    raise McpSurfaceError(
                        "repository state did not stabilize within the bounded MCP read window",
                        reason="transient-race-exhausted",
                    ) from exc
                raise

    def repository_context(
        self,
        *,
        max_areas: int = 12,
        result_mode: str = "default",
        toc_query: str | list[str] | None = None,
    ) -> dict[str, object]:
        if result_mode not in ("default", "toc"):
            raise McpSurfaceError(
                "repository_context result_mode must be default or toc"
            )
        if result_mode == "default" and toc_query is not None:
            raise McpSurfaceError("toc_query requires result_mode=toc")
        if result_mode == "toc" and toc_query is None:
            toc_query = ""
        max_areas = _bounded_int(max_areas, name="max_areas", minimum=1, maximum=32)
        if toc_query is not None:
            from .codemap.documentation_toc import toc_topics

            try:
                toc_topics(toc_query)
            except ValueError as exc:
                raise McpSurfaceError(str(exc)) from exc
        return self._read(
            lambda: self._map.context.orient(max_areas=max_areas, toc_query=toc_query)
        )

    def find(
        self,
        query: str,
        *,
        limit: int = FIND_DEFAULT_OPTIONS.limit,
        result_mode: str = "default",
    ) -> dict[str, object]:
        query = _bounded_text(query, name="query", maximum=_MAX_QUERY_CHARS)
        limit = _bounded_int(limit, name="limit", minimum=1, maximum=MCP_MAX_LIMIT)
        if result_mode not in operation_modes("find"):
            raise McpSurfaceError("unsupported find result_mode")
        if result_mode != "default":
            return self._read(
                lambda: self._map.context.find_member_brief(
                    query, limit=limit, result_mode=result_mode
                )
            )
        return self._read(lambda: self._map.search.packet(query, limit=limit))

    def tests(
        self,
        query: str,
        *,
        max_depth: int = MCP_TEST_NAVIGATION_MAX_DEPTH,
        limit: int | None = None,
        result_mode: str = "default",
    ) -> dict[str, object]:
        """Expose the existing test navigation/legacy producers, never selection."""
        query = _test_navigation_query(query)
        max_depth = _bounded_int(
            max_depth,
            name="max_depth",
            minimum=1,
            maximum=MCP_TEST_NAVIGATION_MAX_DEPTH,
        )
        if not isinstance(result_mode, str) or result_mode not in operation_modes(
            "tests"
        ):
            raise McpSurfaceError("unsupported tests result_mode")
        if result_mode == "default" and limit is not None:
            raise McpSurfaceError("limit requires navigation result mode")
        if limit is not None:
            limit = _bounded_int(
                limit, name="limit", minimum=1, maximum=MCP_TEST_NAVIGATION_MAX_LIMIT
            )

        def observe() -> dict[str, object]:
            try:
                if result_mode == "default":
                    return self._map.relationships.tests(query, max_depth=max_depth)
                return self._map.relationships.test_navigation(
                    query,
                    max_depth=max_depth,
                    limit=TEST_NAVIGATION_DEFAULT_LIMIT if limit is None else limit,
                )
            except ValueError as exc:
                raise _surface_value_error(exc) from exc
            except (KeyError, FileNotFoundError, PermissionError) as exc:
                raise McpSurfaceError(str(exc)) from exc

        return self._read(observe)

    @overload
    def task_evidence(
        self,
        task: str,
        *,
        limit: int = TASK_EVIDENCE_DEFAULT_OPTIONS.limit,
        per_role: int = TASK_EVIDENCE_DEFAULT_OPTIONS.per_role,
        token_budget: int = TASK_EVIDENCE_DEFAULT_OPTIONS.token_budget,
        supplied_observations: list[dict[str, Any]] | None = None,
        result_mode: Literal["default"] = "default",
    ) -> TaskEvidencePacket: ...

    @overload
    def task_evidence(
        self,
        task: str,
        *,
        limit: int = TASK_EVIDENCE_DEFAULT_OPTIONS.limit,
        per_role: int = TASK_EVIDENCE_DEFAULT_OPTIONS.per_role,
        token_budget: int = TASK_EVIDENCE_DEFAULT_OPTIONS.token_budget,
        supplied_observations: list[dict[str, Any]] | None = None,
        result_mode: Literal["initial"],
    ) -> InitialTaskEvidenceEnvelope: ...

    @overload
    def task_evidence(
        self,
        task: str,
        *,
        limit: int = TASK_EVIDENCE_DEFAULT_OPTIONS.limit,
        per_role: int = TASK_EVIDENCE_DEFAULT_OPTIONS.per_role,
        token_budget: int = TASK_EVIDENCE_DEFAULT_OPTIONS.token_budget,
        supplied_observations: list[dict[str, Any]] | None = None,
        result_mode: str,
    ) -> TaskEvidencePacket | InitialTaskEvidenceEnvelope: ...

    def task_evidence(
        self,
        task: str,
        *,
        limit: int = TASK_EVIDENCE_DEFAULT_OPTIONS.limit,
        per_role: int = TASK_EVIDENCE_DEFAULT_OPTIONS.per_role,
        token_budget: int = TASK_EVIDENCE_DEFAULT_OPTIONS.token_budget,
        supplied_observations: list[dict[str, Any]] | None = None,
        result_mode: str = "default",
    ) -> TaskEvidencePacket | InitialTaskEvidenceEnvelope:
        native, _ = self.task_evidence_observation(
            task,
            limit=limit,
            per_role=per_role,
            token_budget=token_budget,
            supplied_observations=supplied_observations,
            result_mode=result_mode,
        )
        return native

    def task_evidence_observation(
        self,
        task: str,
        *,
        limit: int = TASK_EVIDENCE_DEFAULT_OPTIONS.limit,
        per_role: int = TASK_EVIDENCE_DEFAULT_OPTIONS.per_role,
        token_budget: int = TASK_EVIDENCE_DEFAULT_OPTIONS.token_budget,
        supplied_observations: list[dict[str, Any]] | None = None,
        result_mode: str = "default",
    ) -> tuple[TaskEvidencePacket | InitialTaskEvidenceEnvelope, TaskEvidenceRetention]:
        if not isinstance(result_mode, str) or result_mode not in operation_modes(
            "task_evidence"
        ):
            raise McpSurfaceError("unsupported task evidence result_mode")
        task = _bounded_text(task, name="task", maximum=_MAX_TASK_CHARS)
        limit = _bounded_int(limit, name="limit", minimum=1, maximum=MCP_MAX_LIMIT)
        per_role = _bounded_int(
            per_role, name="per_role", minimum=1, maximum=MCP_MAX_PER_ROLE
        )
        token_budget = _bounded_int(
            token_budget, name="token_budget", minimum=1, maximum=MCP_MAX_TOKEN_BUDGET
        )

        def observe() -> tuple[
            TaskEvidencePacket | InitialTaskEvidenceEnvelope, TaskEvidenceRetention
        ]:
            full = self._map.tasks.evidence(
                task,
                limit=limit,
                per_role=per_role,
                token_budget=token_budget,
                supplied_observations=supplied_observations,
            )
            initial = initial_response(full) if result_mode == "initial" else None
            retained = self._retain_baseline(full, initial)
            return (initial if initial is not None else full), TaskEvidenceRetention(
                full["evidence_packet_identity"], retained
            )

        return self._read(observe)

    def _retain_baseline(
        self,
        full: TaskEvidencePacket,
        initial: InitialTaskEvidenceEnvelope | None = None,
    ) -> str | None:
        """Retain immutable comparison bytes under the surface's existing read gate."""
        encoded = _baseline_bytes(full)
        if len(encoded) > _MAX_PREVIOUS_EVIDENCE_BYTES:
            return None
        identity = full["evidence_packet_identity"]
        previous = self._baselines.pop(identity, (b"", None))
        wire = _baseline_bytes(initial) if initial is not None else previous[1]
        if wire and len(wire) > _MAX_PREVIOUS_EVIDENCE_BYTES:
            wire = None
        self._baselines[identity] = (encoded, wire)
        if len(self._baselines) > _MAX_TASK_BASELINES:
            del self._baselines[next(iter(self._baselines))]
        return identity

    def _comparison_packet(self, value: PreviousTaskEvidence) -> PreviousTaskEvidence:
        """Resolve only a previously emitted reference. Core validates v5 continuity."""
        initial = value.get("schema") == operation_schema("task_evidence", "initial")
        if not initial and set(value) != {"source_evidence_identity"}:
            return value
        key = value.get("source_evidence_identity")
        retained = self._baselines.get(key) if isinstance(key, str) else None
        if retained is None or (initial and _baseline_bytes(value) != retained[1]):
            raise McpSurfaceError(
                "previous task baseline unavailable or mismatched on this server. "
                "Supply the original pre-change result_mode=default v5 packet.",
                reason="stale-or-foreign-evidence",
            )
        return json.loads(retained[0])

    def change_impact(
        self,
        task: str,
        changed_paths: list[str],
        *,
        max_depth: int = CHANGE_IMPACT_DEFAULT_REQUEST.options.max_depth,
        changed_line_spans: list[dict[str, object]] | None = None,
    ) -> dict[str, object]:
        task = _bounded_text(task, name="task", maximum=_MAX_TASK_CHARS)
        paths = _changed_paths(changed_paths)
        max_depth = _bounded_int(max_depth, name="max_depth", minimum=1, maximum=12)
        defaults = CHANGE_IMPACT_DEFAULT_REQUEST
        options = defaults.options
        return self._read(
            lambda: self._map.changes.task_impact(
                task,
                paths,
                limit=defaults.limit,
                per_role=defaults.per_role,
                options=ChangeImpactOptions(
                    impact_limit_per_surface=options.impact_limit_per_surface,
                    max_depth=max_depth,
                    project_impact_limit=options.project_impact_limit,
                    project_impact_encoding="compact",
                    changed_line_spans=changed_line_spans,
                ),
            )
        )

    def correlate_evidence(
        self,
        bundles: list[dict[str, Any]],
        *,
        path_mappings: list[dict[str, Any]] | None = None,
        previous_correlation: dict[str, Any] | None = None,
        include_relationships: bool = True,
        relationship_limit_per_path: int = 100,
    ) -> dict[str, object]:
        bundles = _bounded_json(
            bundles,
            name="bundles",
            maximum=CORRELATION_REQUEST_MAX_BYTES,
            expected_type=list,
        )
        mappings = (
            None
            if path_mappings is None
            else _bounded_json(
                path_mappings,
                name="path_mappings",
                maximum=CORRELATION_REQUEST_MAX_BYTES,
                expected_type=list,
            )
        )
        previous = (
            None
            if previous_correlation is None
            else _bounded_json(
                previous_correlation,
                name="previous_correlation",
                maximum=CORRELATION_PACKET_MAX_BYTES,
                expected_type=dict,
            )
        )
        if not isinstance(include_relationships, bool):
            raise McpSurfaceError("include_relationships must be a boolean")
        relationship_limit_per_path = _bounded_int(
            relationship_limit_per_path,
            name="relationship_limit_per_path",
            minimum=1,
            maximum=1000,
        )

        def correlate() -> dict[str, object]:
            try:
                return self._map.correlation.observe(
                    bundles,
                    path_mappings=mappings,
                    previous_correlation=previous,
                    include_relationships=include_relationships,
                    relationship_limit_per_path=relationship_limit_per_path,
                )
            except ValueError as exc:
                raise _surface_value_error(exc) from exc

        return self._read(correlate)

    def dependency_codemap(
        self,
        snapshot: dict[str, Any],
        queries: list[dict[str, Any]] | None = None,
        *,
        previous_observation: dict[str, Any] | None = None,
        result_mode: str = operation_default_mode("dependency_codemap"),
    ) -> dict[str, object]:
        """Project one core-owned dependency operation without changing semantics."""
        raw_snapshot, bounded_queries, previous, mode = _dependency_codemap_request(
            snapshot,
            queries,
            previous_observation,
            result_mode,
        )

        def project() -> dict[str, object]:
            try:
                return self._map.dependencies.codemap(
                    raw_snapshot,
                    bounded_queries,
                    previous_observation=previous,
                    result_mode=mode,
                )
            except ValueError as exc:
                raise _surface_value_error(exc) from exc

        return self._read(project)

    def repository_declarations(
        self,
        groups: list[dict[str, Any]],
        *,
        previous_observation: dict[str, Any] | None = None,
        result_mode: str = operation_default_mode("repository_declarations"),
        source_selection: dict[str, object] | None = None,
    ) -> dict[str, object]:
        """Project one core-owned declaration operation without changing semantics."""
        bounded_groups = _bounded_json(
            groups,
            name="groups",
            maximum=MAX_REQUEST_BYTES,
            expected_type=list,
        )
        mode = _bounded_text(result_mode, name="result_mode", maximum=32)
        selection = _bounded_json(
            {} if source_selection is None else source_selection,
            name="source_selection",
            maximum=MAX_REQUEST_BYTES,
            expected_type=dict,
        )
        try:
            providers = source_declaration_providers(mode, selection)
        except ValueError as exc:
            raise _surface_value_error(exc) from exc
        previous = (
            None
            if previous_observation is None
            else _bounded_json(
                previous_observation,
                name="previous_observation",
                maximum=(
                    MAX_DISCOVERY_PACKET_BYTES
                    if mode == "discovery"
                    else MAX_PACKET_BYTES
                ),
                expected_type=dict,
            )
        )

        def project() -> dict[str, object]:
            try:
                return self._map.declarations.operation(
                    bounded_groups,
                    previous_observation=previous,
                    result_mode=mode,
                    **({"providers": providers} if mode == "discovery" else {}),
                )
            except ValueError as exc:
                raise _surface_value_error(exc) from exc

        return self._read(project)

    def repository_intelligence_query(  # noqa: PLR0913 - explicit MCP query dimensions
        self,
        surface: str,
        task: str,
        changed_paths: list[str] | None = None,
        *,
        profile: str = "compact",
        presentation: str = "compact",
        member_path: str | None = None,
        previous_snapshot: dict[str, Any] | None = None,
    ) -> dict[str, object]:
        surface = _bounded_text(surface, name="surface", maximum=48)
        task = _bounded_text(task, name="task", maximum=_MAX_TASK_CHARS)
        paths = _changed_paths(changed_paths) if changed_paths else []
        if previous_snapshot is not None:
            previous_snapshot = _bounded_json(
                previous_snapshot,
                name="previous_snapshot",
                maximum=1_048_576,
                expected_type=dict,
            )
        if member_path is not None:
            member_path = _bounded_text(
                member_path, name="member_path", maximum=2_048, strip=False
            )
            if member_path.isspace():
                raise McpSurfaceError("member_path must not be empty")
        profile = _bounded_text(profile, name="profile", maximum=16)
        presentation = _bounded_text(presentation, name="presentation", maximum=16)

        def project() -> dict[str, object]:
            try:
                return self._map.views.query(
                    surface,
                    task,
                    paths,
                    options=RepositoryIntelligenceQueryOptions(
                        member_path=member_path,
                        profile=profile,
                        previous_snapshot=previous_snapshot,
                        presentation=presentation,
                    ),
                )
            except ValueError as exc:
                raise _surface_value_error(exc) from exc

        return self._read(project)

    @staticmethod
    def _validate_source_literals(literals: list[str] | None) -> None:
        if not isinstance(literals, list) or not 1 <= len(literals) <= 8:
            raise McpSurfaceError(
                "literals must contain 1 to 8 exact single-line strings"
            )
        for value in literals:
            _validate_source_literal(value)
        if len(set(literals)) != len(literals):
            raise McpSurfaceError("literals must be distinct")

    @staticmethod
    def _validate_source_mode(
        result_mode: str,
        literal: str | None,
        literals: list[str] | None,
        path_count: int,
    ) -> None:
        if result_mode not in operation_modes("source_observation"):
            raise McpSurfaceError(
                "result_mode must be one of: "
                + ", ".join(operation_modes("source_observation"))
            )
        if result_mode in {"range", "ecmascript", "bindings"}:
            return
        if result_mode == "literals":
            if literal is not None:
                raise McpSurfaceError("literals mode forbids literal")
            HashmarksMcpSurface._validate_source_literals(literals)
            return
        if literals is not None:
            raise McpSurfaceError("literals requires literals result_mode")
        if result_mode == "member" and path_count != 1:
            raise McpSurfaceError("member mode requires exactly one path")
        if result_mode == "scope" and literal is None:
            raise McpSurfaceError("scope mode requires a literal")

    @staticmethod
    def _validate_source_request(
        paths: list[str],
        literal: str | None,
        result_mode: str,
        literals: list[str] | None = None,
    ) -> None:
        if not isinstance(paths, list) or not 1 <= len(paths) <= 32:
            raise McpSurfaceError(
                "paths must contain between 1 and 32 explicit members"
            )
        if not all(isinstance(path, str) and path for path in paths):
            raise McpSurfaceError("paths must contain nonblank strings")
        HashmarksMcpSurface._validate_source_mode(
            result_mode, literal, literals, len(paths)
        )
        if literal is not None:
            _validate_source_literal(literal)
        if result_mode in {"range", "ecmascript", "bindings"} and (
            len(paths) != 1 or literal is not None or literals is not None
        ):
            raise McpSurfaceError(
                f"{result_mode} mode requires exactly one path and no literals"
            )

    @staticmethod
    def _validate_source_balance(balance_paths: bool, result_mode: str) -> None:
        if type(balance_paths) is not bool:
            raise McpSurfaceError("balance_paths must be a boolean")
        if balance_paths and result_mode != "literals":
            raise McpSurfaceError("balance_paths requires literals mode")

    def source_observation(  # noqa: PLR0913 - preserve source selectors plus exact byte bounds
        self,
        paths: list[str],
        *,
        literal: str | None = None,
        literals: list[str] | None = None,
        result_mode: str = operation_default_mode("source_observation"),
        limit: int = 50,
        context_lines: int | dict[str, object] = 0,
        byte_range: dict[str, object] | None = None,
        max_bytes: int = 1_048_576,
        balance_paths: bool = False,
    ) -> dict[str, object]:
        self._validate_source_request(paths, literal, result_mode, literals)
        self._validate_source_balance(balance_paths, result_mode)
        limit = _source_result_limit(limit, result_mode)
        coordinates = self._source_byte_request(result_mode, byte_range, max_bytes)
        if result_mode == "anchors":
            requested = _source_anchor_request(paths, context_lines, literal)
            return self._read(lambda: self._source_scoped_anchors(requested))
        literal_context, requested_lines, anchor_context = _source_context_request(
            context_lines,
            literal=literal
            if literal is not None
            else (literals[0] if literals is not None else None),
            result_mode=result_mode,
        )

        def project() -> dict[str, object]:
            try:
                self._map.index.sync(paths)
                if result_mode == "range":
                    assert coordinates is not None
                    return self._map.source.range_receipt(
                        paths[0],
                        start_byte=coordinates[0],
                        end_byte=coordinates[1],
                        max_bytes=max_bytes,
                    )
                if result_mode in {"ecmascript", "bindings"}:
                    source_facts = {
                        "ecmascript": self._map.source.ecmascript,
                        "bindings": self._map.source.bindings,
                    }[result_mode]
                    return source_facts(paths[0], limit=limit, max_bytes=max_bytes)
                if result_mode == "member":
                    return self._map.source.observe(
                        paths[0],
                        literal=literal,
                        limit=limit,
                        context_lines=literal_context,
                        lines=requested_lines,
                        anchor_context_lines=anchor_context,
                    )
                if result_mode == "literals":
                    assert literals is not None
                    return self._map.source.scoped_literals(
                        paths,
                        literals,
                        limit=limit,
                        context_lines=literal_context,
                        balance_paths=balance_paths,
                    )
                assert literal is not None
                return self._map.source.scoped_occurrences(
                    paths, literal, limit=limit, context_lines=literal_context
                )
            except ValueError as exc:
                raise _surface_value_error(exc) from exc

        return self._read(project)

    def _source_scoped_anchors(
        self, requested: dict[str, list[int]]
    ) -> dict[str, object]:
        try:
            self._map.index.sync(list(requested))
            return self._map.source.scoped_anchors(requested)
        except ValueError as exc:
            raise _surface_value_error(exc) from exc

    @staticmethod
    def _source_byte_request(
        result_mode: str, byte_range: dict[str, object] | None, max_bytes: int
    ) -> tuple[int, int] | None:
        _bounded_int(
            max_bytes, name="max_bytes", minimum=1, maximum=MCP_MAX_SOURCE_BYTES
        )
        if result_mode != "range":
            if byte_range is not None:
                raise McpSurfaceError("byte_range requires range mode")
            if result_mode not in {"ecmascript", "bindings"} and max_bytes != 1_048_576:
                raise McpSurfaceError(
                    "max_bytes requires range, ecmascript or bindings mode"
                )
            return None
        if not isinstance(byte_range, dict) or set(byte_range) != {
            "start_byte",
            "end_byte",
        }:
            raise McpSurfaceError("byte_range requires exactly start_byte and end_byte")
        start, end = byte_range["start_byte"], byte_range["end_byte"]
        if type(start) is not int or type(end) is not int:
            raise McpSurfaceError("source range coordinates must be integers")
        try:
            validate_source_range(start, end, max_bytes)
        except ValueError as exc:
            raise _surface_value_error(exc) from exc
        return start, end

    def _repository_binding_observation(
        self, request: dict[str, Any]
    ) -> dict[str, object]:
        fields = {"bindings", "dependency_paths", "include_relationships"}
        if set(request) - fields:
            raise ValueError("unsupported evidence observation request fields")
        bindings = request.get("bindings")
        if not isinstance(bindings, list):
            raise ValueError("bindings must be a list")
        return self._map.bindings.observe(
            bindings,
            dependency_paths=request.get("dependency_paths"),
            include_relationships=request.get("include_relationships", True),
        )

    def _repository_binding_coverage(
        self, request: dict[str, Any]
    ) -> dict[str, object]:
        fields = {"bindings_packet", "changed_paths", "change_set_complete"}
        if set(request) - fields:
            raise ValueError("unsupported evidence coverage request fields")
        packet = request.get("bindings_packet")
        if not isinstance(packet, dict):
            raise ValueError("bindings_packet must be an object")
        return self._map.bindings.coverage(
            packet,
            changed_paths=request.get("changed_paths"),
            change_set_complete=request.get("change_set_complete"),
        )

    def repository_evidence(
        self,
        request: dict[str, Any],
        *,
        result_mode: str = operation_default_mode("repository_evidence"),
    ) -> dict[str, object]:
        request = _bounded_json(
            request, name="request", maximum=1_048_576, expected_type=dict
        )
        if result_mode not in operation_modes("repository_evidence"):
            raise McpSurfaceError(
                "result_mode must be one of: "
                + ", ".join(operation_modes("repository_evidence"))
            )

        def project() -> dict[str, object]:
            try:
                self._map.index.sync()
                producers = {
                    "observation": self._repository_binding_observation,
                    "coverage": self._repository_binding_coverage,
                    "membership": self._map.verification.observe_membership,
                }
                return producers[result_mode](request)
            except ValueError as exc:
                raise _surface_value_error(exc) from exc

        return self._read(project)

    def repository_findings(self, paths: list[str] | None = None) -> dict[str, object]:
        bounded = _changed_paths(paths) if paths else None

        def project() -> dict[str, object]:
            self._map.index.sync()
            return self._map.ownership.findings(bounded)

        return self._read(project)

    def _compare_native_evidence(
        self,
        before: dict[str, Any],
        after: dict[str, Any],
        *,
        result_mode: str,
        changed_paths: list[str],
        diagnostic_options: dict[str, Any],
    ) -> dict[str, object]:
        if result_mode == "structural":
            from .codemap.structural_locality_delta import structural_locality_delta

            return structural_locality_delta(before, after)
        if result_mode == "relationships":
            from .codemap.semantic_relationship_delta import semantic_relationship_delta

            return semantic_relationship_delta(before, after)
        if result_mode == "bindings":
            self._map.index.sync()
            return self._map.bindings.delta(before, after)
        return diagnostic_observation_delta(
            before, after, changed_paths=changed_paths, **diagnostic_options
        )

    def evidence_comparison(  # noqa: PLR0913 - explicit diagnostic qualification inputs
        self,
        before: dict[str, Any],
        after: dict[str, Any],
        *,
        result_mode: str = operation_default_mode("evidence_comparison"),
        changed_paths: list[str] | None = None,
        change_set_complete: bool = False,
        relationship_evidence: dict[str, Any] | None = None,
        before_source: dict[str, Any] | None = None,
        after_source: dict[str, Any] | None = None,
    ) -> dict[str, object]:
        """Transport two explicit packets to their existing native comparison owner."""
        if result_mode not in (
            "structural",
            "bindings",
            "diagnostics",
            "relationships",
        ):
            raise McpSurfaceError(
                "result_mode must be one of: structural, bindings, diagnostics, relationships"
            )
        before = _bounded_json(
            before,
            name="before",
            maximum=DIAGNOSTIC_ENDPOINT_MAX_BYTES,
            expected_type=dict,
        )
        after = _bounded_json(
            after,
            name="after",
            maximum=DIAGNOSTIC_ENDPOINT_MAX_BYTES,
            expected_type=dict,
        )
        source_options = _diagnostic_source_options(
            result_mode, before_source, after_source
        )
        if result_mode != "diagnostics" and changed_paths:
            raise McpSurfaceError("changed_paths is only valid for diagnostics mode")
        if type(change_set_complete) is not bool:
            raise McpSurfaceError("change_set_complete must be a boolean")
        if result_mode != "diagnostics" and (
            change_set_complete or relationship_evidence is not None
        ):
            raise McpSurfaceError(
                "diagnostic qualification inputs are only valid for diagnostics mode"
            )
        if relationship_evidence is not None:
            from .codemap.evidence_correlation import CORRELATION_PACKET_MAX_BYTES

            relationship_evidence = _bounded_json(
                relationship_evidence,
                name="relationship_evidence",
                maximum=CORRELATION_PACKET_MAX_BYTES,
                expected_type=dict,
            )
        paths = _changed_paths(changed_paths) if changed_paths else []

        def project() -> dict[str, object]:
            try:
                return self._compare_native_evidence(
                    before,
                    after,
                    result_mode=result_mode,
                    changed_paths=paths,
                    diagnostic_options={
                        **source_options,
                        "change_set_complete": change_set_complete,
                        "relationship_evidence": relationship_evidence,
                    },
                )
            except ValueError as exc:
                raise _surface_value_error(exc) from exc

        return self._read(project)

    def structural_locality(
        self,
        target: str,
        *,
        max_depth: int = 2,
        ref_limit: int = DEFAULT_REF_LIMIT,
        result_mode: str = "default",
        supplied_observations: list[dict[str, Any]] | None = None,
    ) -> dict[str, object]:
        target = _bounded_text(
            target, name="target", maximum=_MAX_QUERY_CHARS, strip=False
        )
        max_depth = _bounded_int(max_depth, name="max_depth", minimum=0, maximum=6)
        ref_limit = _bounded_int(ref_limit, name="ref_limit", minimum=1, maximum=1024)

        def project() -> dict[str, object]:
            try:
                return self._map.structure.locality(
                    target,
                    max_depth=max_depth,
                    ref_limit_per_symbol=ref_limit,
                    result_mode=result_mode,
                    supplied_observations=supplied_observations,
                )
            except (SourceSymbolNotFound, PermissionError) as exc:
                raise McpSurfaceError(_UNAVAILABLE_LOCALITY_TARGET) from exc
            except ValueError as exc:
                raise _surface_value_error(exc) from exc

        return self._read(project)

    def navigation_profile(  # noqa: PLR0913 - explicit scan and preview bounds
        self,
        targets: list[str] | None = None,
        *,
        path: str | None = None,
        limit: int | None = None,
        callers: bool = False,
        overlap: bool = False,
        overlap_cursor: str | None = None,
        overlap_file_limit: int | None = None,
        overlap_preview: str | None = None,
        result_mode: str = "default",
    ) -> dict[str, object]:
        if targets is not None:
            if (
                not isinstance(targets, list)
                or not 1 <= len(targets) <= MAX_NAVIGATION_TARGETS
            ):
                raise McpSurfaceError(
                    f"targets must be a list of 1 to {MAX_NAVIGATION_TARGETS} symbols"
                )
            targets = [
                _bounded_text(
                    target, name="target", maximum=_MAX_QUERY_CHARS, strip=False
                )
                for target in targets
            ]
        if path is not None:
            path = _bounded_text(path, name="path", maximum=4_096, strip=False)
        if limit is not None:
            limit = _bounded_int(
                limit, name="limit", minimum=1, maximum=MAX_NAVIGATION_TARGETS
            )

        def project() -> dict[str, object]:
            try:
                return self._map.structure.navigation_profile(
                    targets,
                    path=path,
                    limit=limit,
                    callers=callers,
                    overlap=overlap,
                    overlap_cursor=overlap_cursor,
                    overlap_file_limit=overlap_file_limit,
                    overlap_preview=overlap_preview,
                    result_mode=result_mode,
                )
            except (KeyError, FileNotFoundError, PermissionError) as exc:
                raise McpSurfaceError(_UNAVAILABLE_LOCALITY_TARGET) from exc
            except ValueError as exc:
                raise _surface_value_error(exc) from exc

        return self._read(project)

    def post_change(
        self,
        task: str,
        changed_paths: list[str],
        previous_evidence: Mapping[str, object],
        *,
        token_budget: int = TASK_EVIDENCE_DEFAULT_OPTIONS.token_budget,
    ) -> TaskPostChangeDelta:
        delta, _ = self.post_change_observation(
            task,
            changed_paths,
            previous_evidence,
            token_budget=token_budget,
            retain_current=False,
        )
        return delta

    def post_change_observation(
        self,
        task: str,
        changed_paths: list[str],
        previous_evidence: Mapping[str, object],
        *,
        token_budget: int = TASK_EVIDENCE_DEFAULT_OPTIONS.token_budget,
        retain_current: bool = True,
    ) -> tuple[TaskPostChangeDelta, str | None]:
        """Return a same-session reference only when this observation was retained."""
        delta, receipt = self.post_change_retained_observation(
            task,
            changed_paths,
            previous_evidence,
            token_budget=token_budget,
            retain_current=retain_current,
        )
        return delta, receipt.retained_identity if receipt is not None else None

    def post_change_retained_observation(
        self,
        task: str,
        changed_paths: list[str],
        previous_evidence: Mapping[str, object],
        *,
        token_budget: int = TASK_EVIDENCE_DEFAULT_OPTIONS.token_budget,
        retain_current: bool = True,
    ) -> tuple[TaskPostChangeDelta, TaskEvidenceRetention | None]:
        """Expose exact after-packet identity, distinct from successful retention."""
        task = _bounded_text(task, name="task", maximum=_MAX_TASK_CHARS)
        paths = _changed_paths(changed_paths)
        previous = _previous_evidence(previous_evidence)
        token_budget = _bounded_int(
            token_budget, name="token_budget", minimum=1, maximum=MCP_MAX_TOKEN_BUDGET
        )

        def project() -> tuple[TaskPostChangeDelta, TaskEvidenceRetention | None]:
            baseline = self._comparison_packet(previous)
            limit, per_role = _comparison_bounds(baseline)
            try:
                if retain_current:
                    delta, current = self._map.changes.task_delta_observation(
                        task,
                        paths,
                        previous_evidence=baseline,
                        limit=limit,
                        per_role=per_role,
                        token_budget=token_budget,
                    )
                    return delta, TaskEvidenceRetention(
                        current["evidence_packet_identity"],
                        self._retain_baseline(current),
                    )
                return self._map.changes.task_delta(
                    task,
                    paths,
                    previous_evidence=baseline,
                    limit=limit,
                    per_role=per_role,
                    token_budget=token_budget,
                ), None
            except ValueError as exc:
                raise _surface_value_error(exc) from exc

        return self._read(project)
