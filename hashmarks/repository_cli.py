from __future__ import annotations

import codecs
import json
import logging
import sys
from pathlib import Path
from typing import TYPE_CHECKING, TypedDict, TypeVar, cast

from hashmarks._command_output import log_command_output

from . import operation_contract as _help
from .codemap.change_impact import (
    CHANGE_IMPACT_DEFAULT_REQUEST,
    ChangeImpactOptions,
)
from .codemap.context_defaults import REPOSITORY_CONTEXT_DEFAULTS
from .codemap.evidence_packet import TASK_EVIDENCE_DEFAULT_OPTIONS
from .codemap.find_engine import FIND_DEFAULT_OPTIONS
from .codemap.source_languages import SOURCE_LANGUAGES
from .codemap.source_line_correspondence import validated_source_lines
from .codemap.verification_defaults import VERIFICATION_RELEVANCE_DEFAULTS
from .errors import RepositoryCliError
from .evidence_presentation import FORMATS
from .evidence_presentation_response import presentation_response
from .evidence_presentation_text import encode_record
from .operation_contract import (
    operation_default_mode,
    validate_operation_response,
)
from .repository_retry import (
    is_transient_repository_race,
    retry_transient_repository_race,
)
from .repository_test_navigation_cli import (
    add_test_navigation_cli,
    test_navigation_response,
)

logger = logging.getLogger(__name__)

if TYPE_CHECKING:
    from argparse import ArgumentParser, Namespace, _SubParsersAction
    from collections.abc import Callable

    from .codemap import CodeMap
    from .codemap.model import SyncResult


def _print(
    value: object, *, compact: bool = False, printable_unicode: bool = False
) -> None:
    utf8 = (
        printable_unicode
        and codecs.lookup(sys.stdout.encoding or "ascii").name == "utf-8"
    )
    rendered = json.dumps(
        value,
        indent=None if compact else 2,
        separators=(",", ":") if compact else None,
        sort_keys=True,
        ensure_ascii=not utf8,
    )
    if utf8 and (not rendered.isascii() or "\x7f" in rendered):
        # JSON has already escaped newlines inside strings. Keep formatting
        # newlines, and escape any other nonprintable characters individually.
        escapes = {
            ord(char): json.dumps(char)[1:-1]
            for char in set(rendered)
            if char != "\n" and not char.isprintable()
        }
        if escapes:
            rendered = rendered.translate(escapes)
    log_command_output(logger, rendered)


def _python_member(path: object) -> bool:
    return (
        isinstance(path, str)
        and SOURCE_LANGUAGES.get(Path(path).suffix.lower()) == "python"
    )


def _python_source_output(operation: str, packet: dict[str, object]) -> bool:
    if operation not in {"outline", "source"}:
        return False
    if _python_member(packet.get("path")):
        return True
    if operation != "source" or packet.get("ambiguous") is not True:
        return False
    matches = packet.get("matches")
    return (
        isinstance(matches, list)
        and bool(matches)
        and all(
            isinstance(match, dict) and _python_member(match.get("path"))
            for match in matches
        )
    )


def _print_operation(
    operation: str,
    value: object,
    *,
    mode: str | None = None,
    presentation: str = "none",
    compact: bool = False,
) -> None:
    # presentation_response owns the single native validation; it fails
    # before any output, so `value` is a validated dict below.
    output = presentation_response(
        operation, value, format=presentation, result_mode=mode
    )
    _print(
        output,
        compact=compact or presentation in {"compact", "text"},
        printable_unicode=(operation == "context" and compact)
        or _python_source_output(operation, cast("dict[str, object]", value)),
    )


_T = TypeVar("_T")
_REPOSITORY_USER_ERRORS = (KeyError, PermissionError, ValueError, FileNotFoundError)


def _call_codemap(
    args: Namespace,
    operation: Callable[[CodeMap], _T],
    *,
    extra_errors: tuple[type[BaseException], ...] = (),
) -> _T:
    """Run one CodeMap request and translate expected failures at the CLI boundary."""

    try:
        with _codemap(args) as codemap:
            return retry_transient_repository_race(lambda: operation(codemap))
    except _REPOSITORY_USER_ERRORS + extra_errors as exc:
        raise RepositoryCliError(str(exc)) from exc
    except RuntimeError as exc:
        if not is_transient_repository_race(exc):
            raise
        raise RepositoryCliError(str(exc)) from exc


def _read_json_object(path: str | Path, *, option: str) -> dict[str, object]:
    try:
        value = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise RepositoryCliError(f"cannot read {option} JSON: {exc}") from exc
    if not isinstance(value, dict):
        raise RepositoryCliError(f"{option} must contain one JSON object")
    return value


def _codemap(args: Namespace) -> CodeMap:
    # Lazy import is a performance firewall: identity/daemon commands do not
    # import parsing or agent-context code.
    from .codemap import CodeMap

    return CodeMap(args.workspace, state_dir=args.state_dir)


def _read_observation_request(
    args: Namespace, fields: frozenset[str]
) -> dict[str, object]:
    request = _read_json_object(args.input_json, option="--input-json")
    unexpected = sorted(set(request) - fields)
    if unexpected:
        raise RepositoryCliError(f"unknown observation input fields: {unexpected}")
    return request


def _request_mapping(value: object, name: str) -> dict[str, object]:
    if not isinstance(value, dict):
        raise RepositoryCliError(f"{name} must be a JSON object")
    return value


def _request_previous(value: object, name: str) -> dict[str, object] | None:
    return None if value is None else _request_mapping(value, name)


def _request_text(value: object, name: str) -> str:
    if not isinstance(value, str):
        raise RepositoryCliError(f"{name} must be a string")
    return value


def _request_optional_text(value: object, name: str) -> str | None:
    return None if value is None else _request_text(value, name)


def _request_paths(value: object) -> list[str]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise RepositoryCliError("changed_paths must be a JSON array")
    return [_request_text(path, "changed_paths member") for path in value]


def _request_queries(value: object) -> list[dict[str, object]]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise RepositoryCliError("queries must be a JSON array")
    return [_request_mapping(row, "query") for row in value]


def _request_mappings(value: object, name: str) -> list[dict[str, object]]:
    if not isinstance(value, list):
        raise RepositoryCliError(f"{name} must be a JSON array")
    return [_request_mapping(row, f"{name} member") for row in value]


class _CorrelationOptions(TypedDict, total=False):
    path_mappings: list[dict[str, object]] | None
    relationship_limit_per_path: int
    include_relationships: bool
    previous_correlation: dict[str, object] | None


def _correlation_options(request: dict[str, object]) -> _CorrelationOptions:
    options: _CorrelationOptions = {}
    if "path_mappings" in request:
        value = request["path_mappings"]
        options["path_mappings"] = (
            None if value is None else _request_mappings(value, "path_mappings")
        )
    if "relationship_limit_per_path" in request:
        limit = request["relationship_limit_per_path"]
        if type(limit) is not int:
            raise RepositoryCliError("relationship_limit_per_path must be an integer")
        options["relationship_limit_per_path"] = limit
    if "include_relationships" in request:
        include = request["include_relationships"]
        if not isinstance(include, bool):
            raise RepositoryCliError("include_relationships must be a boolean")
        options["include_relationships"] = include
    if "previous_correlation" in request:
        options["previous_correlation"] = _request_previous(
            request["previous_correlation"], "previous_correlation"
        )
    return options


def _correlate_evidence_code(args: Namespace) -> int:
    request = _read_observation_request(
        args,
        frozenset({"bundles", *_CorrelationOptions.__annotations__}),
    )
    bundles = _request_mappings(request.get("bundles"), "bundles")
    options = _correlation_options(request)
    value = _call_codemap(
        args, lambda codemap: codemap.correlation.observe(bundles, **options)
    )
    _print_operation("correlate_evidence", value, presentation=args.presentation)
    return 0


def _dependency_codemap_code(args: Namespace) -> int:
    request = _read_observation_request(
        args, frozenset({"snapshot", "queries", "previous_observation", "result_mode"})
    )
    mode = _request_text(
        request.get("result_mode", operation_default_mode("dependency_codemap")),
        "result_mode",
    )
    snapshot = _request_mapping(request.get("snapshot"), "snapshot")
    queries = _request_queries(request.get("queries"))
    previous = _request_previous(
        request.get("previous_observation"), "previous_observation"
    )
    value = _call_codemap(
        args,
        lambda codemap: codemap.dependencies.codemap(
            snapshot, queries, previous_observation=previous, result_mode=mode
        ),
    )
    _print_operation(
        "dependency_codemap", value, mode=mode, presentation=args.presentation
    )
    return 0


def _repository_intelligence_query_code(args: Namespace) -> int:
    from .codemap.repository_intelligence_query import (
        REPOSITORY_INTELLIGENCE_QUERY_DEFAULT_OPTIONS,
        RepositoryIntelligenceQueryOptions,
    )

    request = _read_observation_request(
        args,
        frozenset(
            {
                "surface_name",
                "task",
                "changed_paths",
                "profile",
                "member_path",
                "previous_snapshot",
            }
        ),
    )
    surface = _request_text(request.get("surface_name"), "surface_name")
    task = _request_text(request.get("task"), "task")
    paths = _request_paths(request.get("changed_paths"))
    options = RepositoryIntelligenceQueryOptions(
        profile=_request_text(
            request.get(
                "profile", REPOSITORY_INTELLIGENCE_QUERY_DEFAULT_OPTIONS.profile
            ),
            "profile",
        ),
        member_path=_request_optional_text(request.get("member_path"), "member_path"),
        previous_snapshot=_request_previous(
            request.get("previous_snapshot"), "previous_snapshot"
        ),
        presentation=args.presentation,
    )
    value = _call_codemap(
        args,
        lambda codemap: codemap.views.query(surface, task, paths, options=options),
    )
    # The canonical query owns its presentation envelope, unlike other operations.
    native = validate_operation_response("repository_intelligence_query", value)
    _print(native, compact=args.presentation in {"compact", "text"})
    return 0


def _declaration_source_selection(args: Namespace) -> dict[str, object]:
    path_options = (
        args.python_backend_path,
        args.python_interface_json,
        args.make_path,
        args.shell_path,
        args.python_uv_manifest_path,
    )
    selected = any(value is not None for value in path_options)
    if args.source_selection_json is not None:
        if selected or args.include_class_fields:
            raise RepositoryCliError(
                "--source-selection-json cannot be combined with source selection flags"
            )
        return _read_json_object(
            args.source_selection_json, option="--source-selection-json"
        )
    if not selected:
        raise RepositoryCliError(
            "select --python-backend-path, --python-interface-json, --make-path, "
            "--shell-path, --python-uv-manifest-path or --source-selection-json"
        )
    return {
        "python_backend_paths": args.python_backend_path,
        "include_class_fields": args.include_class_fields,
        "python_interface": (
            _read_json_object(
                args.python_interface_json, option="--python-interface-json"
            )
            if args.python_interface_json is not None
            else None
        ),
        "make_shell": (
            {"make_paths": args.make_path or [], "shell_paths": args.shell_path or []}
            if args.make_path is not None or args.shell_path is not None
            else None
        ),
        "python_uv_manifest_paths": args.python_uv_manifest_path,
    }


def _repository_declarations_code(args: Namespace) -> int:
    from .codemap.repository_declaration_selection import source_declaration_providers

    selection = _declaration_source_selection(args)
    previous = (
        _read_json_object(args.previous_observation, option="--previous-observation")
        if args.previous_observation
        else None
    )
    value = _call_codemap(
        args,
        lambda codemap: codemap.declarations.operation(
            [],
            providers=source_declaration_providers("discovery", selection),
            previous_observation=previous,
            result_mode="discovery",
        ),
    )
    _print_operation(
        "repository_declarations",
        value,
        mode="discovery",
        presentation=args.presentation,
    )
    return 0


def _map_sync(args: Namespace) -> int:
    result = _call_codemap(args, lambda codemap: codemap.index.sync(args.path or None))
    _print(result.as_dict())
    return 0


def _map_findings(args: Namespace) -> int:
    value = _call_codemap(
        args, lambda codemap: codemap.ownership.findings(args.path or None)
    )
    _print_operation("repository_findings", value)
    return 0


def _map_import_ownership(args: Namespace) -> int:
    value = _call_codemap(
        args, lambda codemap: codemap.ownership.import_findings(args.path or None)
    )
    _print_operation("import_ownership", value)
    return 0


def _map_concurrency_risk(args: Namespace) -> int:
    value = _call_codemap(
        args, lambda codemap: codemap.ownership.concurrency_findings(args.path or None)
    )
    _print_operation("concurrency_risk", value)
    return 0


def _map_verification_ownership(args: Namespace) -> int:
    value = _call_codemap(
        args,
        lambda codemap: codemap.tasks.verification_ownership_graph(
            args.task, limit=args.limit, candidate_limit=args.candidate_limit
        ),
    )
    _print_operation("verification_ownership", value)
    return 0


def _map_repository_ownership(args: Namespace) -> int:
    value = _call_codemap(
        args, lambda codemap: codemap.ownership.repository_graph(args.path or None)
    )
    _print_operation("repository_ownership", value)
    return 0


def _map_cache_ownership(args: Namespace) -> int:
    value = _call_codemap(
        args, lambda codemap: codemap.ownership.cache_findings(args.path or None)
    )
    _print_operation("cache_ownership", value)
    return 0


def _map_cache_invalidation_ownership(args: Namespace) -> int:
    value = _call_codemap(
        args,
        lambda codemap: codemap.ownership.cache_invalidation_graph(args.path or None),
    )
    _print_operation("cache_invalidation_ownership", value)
    return 0


def _map_clean(args: Namespace) -> int:
    value = _call_codemap(
        args,
        lambda codemap: codemap.index.clean(shared_artifacts=args.shared_artifacts),
    )
    _print(value)
    return 0


def _map_watch(args: Namespace) -> int:
    def on_update(result: SyncResult, paths: list[str]) -> None:
        _print(
            {
                "event": "codemap_update",
                "paths": list(paths),
                "result": result.as_dict(),
            }
        )
        sys.stdout.flush()

    with _codemap(args) as codemap:
        codemap.index.watch_forever(debounce_seconds=args.debounce, on_update=on_update)
    return 0


def _map_status(args: Namespace) -> int:
    value = _call_codemap(args, lambda codemap: codemap.views.status())
    _print(value)
    return 0


def _map_enrich(args: Namespace) -> int:
    value = _call_codemap(
        args, lambda codemap: codemap.native.enrich_projects(args.provider or None)
    )
    _print(value)
    return 0


def _map_projects(args: Namespace) -> int:
    value = _call_codemap(args, lambda codemap: codemap.relationships.projects())
    _print_operation("projects", value)
    return 0


def _map_import_scip(args: Namespace) -> int:
    provenance = (
        _read_json_object(args.provenance, option="--provenance")
        if args.provenance
        else None
    )
    value = _call_codemap(
        args,
        lambda codemap: codemap.native.import_scip(args.path, provenance=provenance),
        extra_errors=(RuntimeError,),
    )
    _print(value)
    return 0


def _map_orient(args: Namespace) -> int:
    value = _call_codemap(args, lambda codemap: codemap.context.orient())
    _print_operation("repository_context", value)
    return 0


def _outline(args: Namespace) -> int:
    value = _call_codemap(args, lambda codemap: codemap.source.outline(args.path))
    _print_operation("outline", value)
    return 0


def _find_code(args: Namespace) -> int:
    value = _call_codemap(
        args,
        lambda codemap: codemap.search.packet(args.query, limit=args.limit),
    )
    _print_operation("find", value)
    return 0


def _grep_code(args: Namespace) -> int:
    value = _call_codemap(
        args,
        lambda codemap: codemap.source.grep(
            args.query, limit=args.limit, context_lines=args.context
        ),
    )
    _print_operation("grep", value)
    return 0


def _structural_code(args: Namespace) -> int:
    value = _call_codemap(
        args,
        lambda codemap: codemap.structure.search(
            args.pattern, language=args.lang, limit=args.limit
        ),
    )
    _print_operation("structural", value)
    return 0


def _symbol_code(args: Namespace) -> int:
    value = _call_codemap(args, lambda codemap: codemap.source.symbol(args.query))
    _print_operation("symbol", value)
    return 0


def _source_code(args: Namespace) -> int:
    value = _call_codemap(
        args, lambda codemap: codemap.source.read(args.query, token_budget=args.budget)
    )
    _print_operation("source", value)
    return 0


def _deps_code(args: Namespace) -> int:
    value = _call_codemap(args, lambda codemap: codemap.relationships.deps(args.query))
    _print(value)
    return 0


def _refs_code(args: Namespace) -> int:
    value = _call_codemap(args, lambda codemap: codemap.relationships.refs(args.query))
    _print(value)
    return 0


def _affected_code(args: Namespace) -> int:
    value = _call_codemap(
        args,
        lambda codemap: codemap.relationships.affected(
            args.query, max_depth=args.max_depth
        ),
    )
    _print_operation("affected", value)
    return 0


def _tests_code(args: Namespace) -> int:
    value = _call_codemap(
        args, lambda cm: test_navigation_response(cm.relationships, args)
    )
    _print_operation("tests", value, mode=args.result_mode)
    return 0


def _navigation_profile_code(args: Namespace) -> int:
    value = _call_codemap(
        args,
        lambda codemap: codemap.structure.navigation_profile(
            args.targets or None,
            path=args.path,
            limit=args.limit,
            overlap=args.overlap,
            overlap_cursor=args.overlap_cursor,
            overlap_file_limit=args.overlap_file_limit,
            overlap_preview=args.overlap_preview,
            result_mode=args.result_mode,
        ),
    )
    if args.table:
        from .navigation_table import navigation_table

        log_command_output(logger, navigation_table(value))
    else:
        _print_operation(
            "navigation_profile",
            value,
            mode=args.result_mode,
            presentation=args.presentation,
            compact=True,
        )
    return 0


def _structural_locality_code(args: Namespace) -> int:
    supplied = _supplied_relationship_observations(args)
    value = _call_codemap(
        args,
        lambda codemap: codemap.structure.locality(
            args.target,
            max_depth=args.max_depth,
            call_limit_per_symbol=args.call_limit,
            ref_limit_per_symbol=args.ref_limit,
            result_mode=args.result_mode,
            supplied_observations=supplied,
        ),
    )
    _print_operation(
        "structural_locality",
        value,
        mode=args.result_mode,
        presentation=args.presentation,
        compact=True,
    )
    return 0


def _structural_locality_delta_code(args: Namespace) -> int:
    from .codemap.structural_locality_delta import structural_locality_delta

    before = _read_json_object(args.before, option="--before")
    after = _read_json_object(args.after, option="--after")
    if args.result_mode == "relationships":
        from .codemap.semantic_relationship_delta import semantic_relationship_delta

        value = semantic_relationship_delta(before, after)
    else:
        value = structural_locality_delta(before, after)
    _print_operation(
        "structural_locality_delta",
        value,
        mode=args.result_mode,
        presentation=args.presentation,
    )
    return 0


def _context_code(args: Namespace) -> int:
    value = _call_codemap(
        args,
        lambda codemap: codemap.context.build(
            args.query,
            token_budget=args.budget,
            limit=args.limit,
            disclosure=args.level,
        ),
    )
    _print_operation("context", value.as_dict(), compact=args.compact)
    return 0


def _print_plain_task_evidence(value: object) -> None:
    """Display the existing validated initial text, not a portable packet."""
    envelope = presentation_response(
        "task_evidence", value, format="text", result_mode="initial"
    )
    projection = cast("dict[str, object]", envelope["presentation"])
    native = cast("dict[str, object]", envelope["result"])
    text = projection["text"]
    if not isinstance(text, str):
        raise RuntimeError("initial text projection is unavailable")
    footer = (
        f"\nSource schema: {projection['source_schema']}; "
        f"initial evidence identity: {native['evidence_packet_identity']}; "
        f"source evidence identity: {native['source_evidence_identity']}."
        f"\nCoverage: {projection['coverage']}; authority: {projection['authority']}; "
        f"execution effect: {projection['execution_effect']}."
        f"\nProjection disclosure: {encode_record(projection['unprojected_sections'])}."
        "\nNavigation only; not a saved comparison packet. For a portable full v5 "
        "baseline before editing: hashmarks task-evidence TASK --result-mode default "
        "--presentation none > prior.json."
    )
    # Keep intended physical records, escaping other nonprintable characters
    # and characters unavailable in the selected terminal encoding.
    rendered = text + footer
    escapes = {
        ord(char): json.dumps(char)[1:-1]
        for char in set(rendered)
        if char != "\n" and not char.isprintable()
    }
    encoding = sys.stdout.encoding or "utf-8"
    safe = (
        rendered.translate(escapes)
        .encode(encoding, errors="backslashreplace")
        .decode(encoding)
    )
    log_command_output(logger, safe)


def _task_evidence_code(args: Namespace) -> int:
    if args.plain and args.result_mode == "default":
        raise RepositoryCliError(
            "--plain requires initial evidence; omit --result-mode or use initial"
        )
    mode = args.result_mode or ("initial" if args.plain else "default")
    supplied = _supplied_relationship_observations(args)
    value = _call_codemap(
        args,
        lambda codemap: codemap.tasks.evidence(
            args.task,
            token_budget=args.budget,
            limit=args.limit,
            per_role=args.per_role,
            supplied_observations=supplied,
            result_mode=mode,
        ),
    )
    if args.plain:
        _print_plain_task_evidence(value)
    else:
        _print_operation(
            "task_evidence", value, presentation=args.presentation, mode=mode
        )
    return 0


def _supplied_relationship_observations(
    args: Namespace,
) -> list[dict[str, object]] | None:
    if not args.supplied_observations:
        return None
    value = _read_json_object(
        args.supplied_observations, option="--supplied-observations"
    )
    if set(value) != {"observations"} or not isinstance(value["observations"], list):
        raise ValueError(
            "--supplied-observations requires an object containing observations"
        )
    return value["observations"]


def _verification_relevance_code(args: Namespace) -> int:
    value = _call_codemap(
        args,
        lambda codemap: codemap.tasks.verification_relevance(
            args.task, limit=args.limit, candidate_limit=args.candidate_limit
        ),
    )
    _print_operation("verification_relevance", value)
    return 0


def _changed_line_span_args(values: list[str] | None) -> list[dict[str, object]] | None:
    if values is None:
        return None
    rows: list[dict[str, object]] = []
    for value in values:
        parts = value.rsplit(":", 2)
        if len(parts) != 3:
            raise ValueError("--changed-line-span requires PATH:START:END")
        path, start, end = parts
        if not start.isdecimal() or not end.isdecimal():
            raise ValueError("--changed-line-span requires positive integer bounds")
        rows.append({"path": path, "start_line": int(start), "end_line": int(end)})
    return rows


def _change_impact_code(args: Namespace) -> int:
    value = _call_codemap(
        args,
        lambda codemap: codemap.changes.task_impact(
            args.task,
            args.changed,
            limit=args.limit,
            per_role=args.per_role,
            options=ChangeImpactOptions(
                impact_limit_per_surface=args.impact_limit,
                max_depth=args.max_depth,
                project_impact_limit=args.project_impact_limit,
                project_impact_encoding=args.project_impact_encoding,
                changed_line_spans=_changed_line_span_args(args.changed_line_span),
            ),
        ),
    )
    _print_operation("change_impact", value, presentation=args.presentation)
    return 0


def _post_change_code(args: Namespace) -> int:
    previous = _read_json_object(args.previous_evidence, option="--previous-evidence")
    value = _call_codemap(
        args,
        lambda codemap: codemap.changes.task_delta(
            args.task,
            args.changed,
            previous_evidence=previous,
            token_budget=args.budget,
            limit=args.limit,
            per_role=args.per_role,
        ),
    )
    _print_operation("post_change", value, presentation=args.presentation)
    return 0


def _source_observation_code(args: Namespace) -> int:
    requested = validated_source_lines(args.line or ())
    mode = args.result_mode
    options = _source_observation_options(args)

    def observe(codemap: CodeMap) -> object:
        codemap.index.sync([args.path])
        if mode == "range":
            return codemap.source.range_receipt(
                args.path,
                start_byte=args.start_byte,
                end_byte=args.end_byte,
                **options,
            )
        if mode == "ecmascript":
            return codemap.source.ecmascript(args.path, **options)
        if mode == "bindings":
            return codemap.source.bindings(args.path, **options)
        return codemap.source.observe(
            args.path,
            lines=requested,
            anchor_context_lines=1 if requested else 0,
        )

    value = _call_codemap(args, observe)
    _print_operation(
        "source_observation", value, mode=mode, presentation=args.presentation
    )
    return 0


def _source_observation_options(args: Namespace) -> dict[str, int]:
    if args.result_mode != "member" and args.line:
        raise RepositoryCliError("--line requires member mode")
    if args.result_mode == "range":
        if args.start_byte is None or args.end_byte is None:
            raise RepositoryCliError("range mode requires --start-byte and --end-byte")
    elif args.start_byte is not None or args.end_byte is not None:
        raise RepositoryCliError("byte coordinates require range mode")
    if args.limit is not None and args.result_mode not in {"ecmascript", "bindings"}:
        raise RepositoryCliError("--limit requires ecmascript or bindings mode")
    if args.max_bytes is not None and args.result_mode == "member":
        raise RepositoryCliError(
            "--max-bytes requires range, ecmascript or bindings mode"
        )
    return {
        name: value
        for name, value in (("max_bytes", args.max_bytes), ("limit", args.limit))
        if value is not None
    }


def _verification_membership_code(args: Namespace) -> int:
    report = _read_json_object(args.input_json, option="--input-json")

    def observe(codemap: CodeMap) -> dict[str, object]:
        codemap.index.sync()
        return codemap.verification.observe_membership(report)

    value = _call_codemap(args, observe)
    _print_operation("verification_membership", value, presentation=args.presentation)
    return 0


def _add_evidence_presentation_cli(parser: ArgumentParser) -> None:
    parser.add_argument(
        "--presentation",
        choices=FORMATS,
        default="none",
        help=_help.CLI_PRESENTATION_HELP,
    )


def _add_source_observation_cli(
    sub: _SubParsersAction[ArgumentParser], *, add_common_arguments: Callable[..., None]
) -> None:
    source = sub.add_parser(
        "source-observation",
        help="observe one member, byte range, ECMAScript syntax, or source bindings",
        description=_help.operation_description("source_observation"),
    )
    add_common_arguments(source, inherited=True)
    _add_evidence_presentation_cli(source)
    source.add_argument("path", help="one explicit repository-relative member")
    source.add_argument(
        "--result-mode",
        choices=("member", "range", "ecmascript", "bindings"),
        default="member",
        help=_help.SOURCE_MODE_HELP,
    )
    source.add_argument(
        "--start-byte", type=int, help="zero-based inclusive byte start"
    )
    source.add_argument("--end-byte", type=int, help="zero-based exclusive byte end")
    source.add_argument("--max-bytes", type=int, help=_help.SOURCE_BYTES_HELP)
    source.add_argument(
        "--limit",
        type=int,
        help=_help.SOURCE_LIMIT_HELP + "; ecmascript and bindings modes only",
    )
    source.add_argument(
        "--line", type=int, action="append", help="1-based source line; repeatable"
    )
    source.set_defaults(func=_source_observation_code, automatic_update_check=True)


def _add_map_cli(
    sub: _SubParsersAction[ArgumentParser], *, add_common_arguments: Callable[..., None]
) -> None:
    map_cmd = sub.add_parser("map", help="derived repository CodeMap")
    add_common_arguments(map_cmd, inherited=True)
    map_sub = map_cmd.add_subparsers(dest="map_command", required=True)
    map_sync = map_sub.add_parser(
        "sync", help="index repository structure; use --path for incremental updates"
    )
    add_common_arguments(map_sync, inherited=True)
    map_sync.add_argument(
        "--path", action="append", help="changed path to reindex; repeatable"
    )
    map_sync.set_defaults(func=_map_sync, automatic_update_check=True)
    map_status = map_sub.add_parser("status", help="show CodeMap generation/staleness")
    add_common_arguments(map_status, inherited=True)
    map_status.set_defaults(func=_map_status, automatic_update_check=True)
    _add_map_ownership_cli(map_sub, add_common_arguments=add_common_arguments)
    _add_map_enrichment_cli(map_sub, add_common_arguments=add_common_arguments)


def _add_map_ownership_cli(
    map_sub: _SubParsersAction[ArgumentParser],
    *,
    add_common_arguments: Callable[..., None],
) -> None:
    for name, description, scope, handler in (
        (
            "findings",
            "project static repository findings",
            _help.FINDINGS_SCOPE_HELP,
            _map_findings,
        ),
        (
            "import-ownership",
            "report Python loaders that bypass normal module/cache ownership",
            "Python path to inspect (default CodeMap candidates)",
            _map_import_ownership,
        ),
        (
            "cache-ownership",
            "report process-local Python cache owners and invalidation evidence",
            "Python path to inspect (default CodeMap candidates)",
            _map_cache_ownership,
        ),
        (
            "cache-invalidation-ownership",
            "resolve static Python cache invalidators to exact repository cache owners",
            "Python invalidator path (default all indexed Python)",
            _map_cache_invalidation_ownership,
        ),
        (
            "authority-ownership",
            "compose repository owner/reader/cache/import authority evidence",
            "path scope",
            _map_repository_ownership,
        ),
        (
            "concurrency-risk",
            "nominate static read-modify-write concurrency risks",
            "Python path",
            _map_concurrency_risk,
        ),
    ):
        command = map_sub.add_parser(
            name,
            help=description,
            description=_help.operation_description("repository_findings")
            if name == "findings"
            else None,
        )
        add_common_arguments(command, inherited=True)
        command.add_argument(
            "--path", action="append", help=f"workspace-relative {scope}, repeatable"
        )
        command.set_defaults(func=handler, automatic_update_check=True)
    map_verification_ownership = map_sub.add_parser(
        "verification-ownership", help="map task-local verification evidence owners"
    )
    add_common_arguments(map_verification_ownership, inherited=True)
    map_verification_ownership.add_argument("task")
    map_verification_ownership.add_argument(
        "--limit",
        type=int,
        default=VERIFICATION_RELEVANCE_DEFAULTS.limit,
        help=_help.TASK_LIMIT_HELP,
    )
    map_verification_ownership.add_argument(
        "--candidate-limit",
        type=int,
        default=VERIFICATION_RELEVANCE_DEFAULTS.candidate_limit,
        help="maximum candidate surfaces ranked before the limit",
    )
    map_verification_ownership.set_defaults(
        func=_map_verification_ownership, automatic_update_check=True
    )


def _add_map_enrichment_cli(
    map_sub: _SubParsersAction[ArgumentParser],
    *,
    add_common_arguments: Callable[..., None],
) -> None:
    map_enrich = map_sub.add_parser(
        "enrich", help="collect slower/native package graph evidence explicitly"
    )
    add_common_arguments(map_enrich, inherited=True)
    map_enrich.add_argument(
        "--provider",
        action="append",
        choices=(
            "nx-project-graph",
            "pants-target-graph",
            "npm-package-graph",
            "maven-pom-graph",
            "gradle-project-graph",
            "go-list",
            "cargo-metadata",
            "declared-project-links",
            "typescript-resolver",
            "pyright-typeserver",
            "vitest-vite",
        ),
        help="native/manifest evidence provider to run; repeatable",
    )
    map_enrich.set_defaults(func=_map_enrich, automatic_update_check=True)
    map_projects = map_sub.add_parser(
        "projects", help="show retained native/manifest package graph"
    )
    add_common_arguments(map_projects, inherited=True)
    map_projects.set_defaults(func=_map_projects, automatic_update_check=True)
    map_scip = map_sub.add_parser(
        "import-scip",
        help="import an existing SCIP index/JSON as native code-intelligence evidence",
    )
    add_common_arguments(map_scip, inherited=True)
    map_scip.add_argument("path")
    map_scip.add_argument(
        "--provenance",
        help="JSON file containing producer-owned source, capability and collection claims",
    )
    map_scip.set_defaults(func=_map_import_scip, automatic_update_check=True)
    map_clean = map_sub.add_parser("clean", help="clear workspace CodeMap state")
    add_common_arguments(map_clean, inherited=True)
    map_clean.add_argument(
        "--shared-artifacts",
        action="store_true",
        help="also purge content-addressed worktree-shared parse artifacts",
    )
    map_clean.set_defaults(func=_map_clean, automatic_update_check=True)
    map_watch = map_sub.add_parser(
        "watch", help="maintain CodeMap from filesystem changes in a separate process"
    )
    add_common_arguments(map_watch, inherited=True)
    map_watch.add_argument(
        "--debounce",
        type=float,
        default=0.05,
        help="seconds to coalesce filesystem notifications (default 0.05)",
    )
    map_watch.set_defaults(func=_map_watch, automatic_update_check=True)


def _add_navigation_cli(
    sub: _SubParsersAction[ArgumentParser], *, add_common_arguments: Callable[..., None]
) -> None:
    orient = sub.add_parser(
        "orient",
        help="compact repository capsule",
        description=_help.operation_description("repository_context")
        + " For ownership questions use task-evidence.",
    )
    add_common_arguments(orient, inherited=True)
    orient.set_defaults(func=_map_orient, automatic_update_check=True)

    outline = sub.add_parser(
        "outline", help="show structure/signatures without full implementation bodies"
    )
    add_common_arguments(outline, inherited=True)
    outline.add_argument("path")
    outline.set_defaults(func=_outline, automatic_update_check=True)

    find_code = sub.add_parser(
        "find",
        help="search the maintained path/symbol index",
        description=_help.operation_description("find")
        + " For that, use task-evidence first.",
        epilog="example:\n  hashmarks find git_base_identity",
    )
    add_common_arguments(find_code, inherited=True)
    find_code.add_argument("query", help=_help.FIND_QUERY_HELP)
    find_code.add_argument(
        "--limit",
        type=int,
        default=FIND_DEFAULT_OPTIONS.limit,
        help=_help.TASK_LIMIT_HELP,
    )
    find_code.set_defaults(func=_find_code, automatic_update_check=True)

    grep_code = sub.add_parser(
        "grep", help="persistent lexical grep narrowed by CodeMap"
    )
    add_common_arguments(grep_code, inherited=True)
    grep_code.add_argument("query")
    grep_code.add_argument("--limit", type=int, default=50, help=_help.TASK_LIMIT_HELP)
    grep_code.add_argument(
        "--context", type=int, default=0, help="source context lines around each match"
    )
    grep_code.set_defaults(func=_grep_code, automatic_update_check=True)


def _add_graph_cli(
    sub: _SubParsersAction[ArgumentParser], *, add_common_arguments: Callable[..., None]
) -> None:
    structural_code = sub.add_parser(
        "structural", help="optional syntax-aware search via local ast-grep"
    )
    add_common_arguments(structural_code, inherited=True)
    structural_code.add_argument("pattern")
    structural_code.add_argument("--lang", help="language for the syntax pattern")
    structural_code.add_argument(
        "--limit", type=int, default=100, help=_help.TASK_LIMIT_HELP
    )
    structural_code.set_defaults(func=_structural_code, automatic_update_check=True)

    for name, help_text, handler in (
        ("symbol", "show matching symbol records", _symbol_code),
        ("deps", "show static dependency/call evidence", _deps_code),
        ("refs", "show static references/calls to a symbol name", _refs_code),
    ):
        query_command = sub.add_parser(
            name,
            help=help_text,
            epilog=(
                "For a possible import cycle, inspect each side with hashmarks deps "
                "hashmarks/codemap/git_observation.py. One dependency list cannot prove acyclicity."
                if name == "deps"
                else None
            ),
        )
        add_common_arguments(query_command, inherited=True)
        query_command.add_argument("query")
        query_command.set_defaults(func=handler, automatic_update_check=True)

    source_code = sub.add_parser(
        "source", help="return one exact symbol body under an explicit token budget"
    )
    add_common_arguments(source_code, inherited=True)
    source_code.add_argument("query", help="symbol name or path::qualname")
    source_code.add_argument(
        "--budget", type=int, default=4000, help=_help.TASK_BUDGET_HELP
    )
    source_code.set_defaults(func=_source_code, automatic_update_check=True)

    affected_code = sub.add_parser(
        "affected", help="show reverse file dependents from the CodeMap graph"
    )
    add_common_arguments(affected_code, inherited=True)
    affected_code.add_argument("query")
    affected_code.add_argument(
        "--max-depth", type=int, default=12, help=_help.MAX_DEPTH_HELP
    )
    affected_code.set_defaults(func=_affected_code, automatic_update_check=True)

    add_test_navigation_cli(sub, add_common_arguments, _tests_code)

    _add_structural_locality_cli(sub, add_common_arguments=add_common_arguments)
    _add_navigation_profile_cli(sub, add_common_arguments=add_common_arguments)


def _add_navigation_profile_cli(
    sub: _SubParsersAction[ArgumentParser], *, add_common_arguments: Callable[..., None]
) -> None:
    profile = sub.add_parser(
        "navigation-profile",
        help="measure one-hop navigation around the longest indexed functions or exact symbols",
        description=_help.operation_description("navigation_profile"),
    )
    add_common_arguments(profile, inherited=True)
    profile.add_argument(
        "targets",
        nargs="*",
        metavar="PATH::QUALNAME",
        help=_help.NAV_TARGETS_HELP,
    )
    profile.add_argument("--path", help=_help.NAV_PATH_HELP)
    profile.add_argument("--limit", type=int, help=_help.NAV_LIMIT_HELP)
    profile.add_argument(
        "--overlap",
        action="store_true",
        help=_help.NAV_OVERLAP_HELP,
    )
    profile.add_argument(
        "--overlap-cursor",
        help=_help.NAV_CURSOR_HELP,
    )
    profile.add_argument(
        "--overlap-file-limit",
        type=int,
        help=_help.NAV_FILE_LIMIT_HELP,
    )
    profile.add_argument(
        "--overlap-preview",
        choices=("wide",),
        help=_help.NAV_PREVIEW_HELP,
    )
    mode = profile.add_mutually_exclusive_group()
    mode.add_argument(
        "--diagnostics",
        dest="result_mode",
        action="store_const",
        const="diagnostics",
        help="show sync, navigation phase and source reuse costs alongside the profile",
    )
    mode.add_argument(
        "--result-mode",
        choices=("default", "diagnostics"),
        help=_help.NAV_MODE_HELP,
    )
    profile.set_defaults(result_mode="default")
    display = profile.add_mutually_exclusive_group()
    display.add_argument(
        "--presentation",
        choices=FORMATS,
        default="none",
        help=_help.CLI_PRESENTATION_HELP,
    )
    display.add_argument(
        "--table",
        action="store_true",
        help="show a short human-readable table instead of JSON",
    )
    profile.set_defaults(func=_navigation_profile_code, automatic_update_check=True)


def _add_structural_locality_cli(
    sub: _SubParsersAction[ArgumentParser], *, add_common_arguments: Callable[..., None]
) -> None:
    locality = sub.add_parser(
        "structural-locality",
        help="project bounded structural locality facts for one exact path::qualname",
        description=_help.operation_description("structural_locality"),
        epilog=(
            "For callers before a move, inspect bounded static links. Dynamic callers can be missing.\n"
            "  hashmarks structural-locality hashmarks/codemap/git_observation.py::git_overlay_paths\n"
            "  hashmarks structural-locality hashmarks/codemap/git_observation.py::git_overlay_paths --ref-limit 32"
        ),
    )
    add_common_arguments(locality, inherited=True)
    _add_evidence_presentation_cli(locality)
    locality.add_argument("target", help=_help.TARGET_HELP)
    locality.add_argument("--max-depth", type=int, default=2, help=_help.MAX_DEPTH_HELP)
    locality.add_argument(
        "--call-limit", type=int, default=64, help="maximum call facts per symbol"
    )
    locality.add_argument(
        "--ref-limit", type=int, default=256, help="maximum reference facts per symbol"
    )
    locality.add_argument(
        "--result-mode",
        choices=("default", "relationships"),
        default="default",
        help=_help.LOCALITY_MODE_HELP,
    )
    locality.add_argument(
        "--supplied-observations", help=_help.CLI_SUPPLIED_OBSERVATIONS_HELP
    )
    locality.set_defaults(func=_structural_locality_code, automatic_update_check=True)

    locality_delta = sub.add_parser(
        "structural-locality-delta",
        help="compare two structural-locality evidence packets without policy",
    )
    add_common_arguments(locality_delta, inherited=True)
    _add_evidence_presentation_cli(locality_delta)
    locality_delta.add_argument(
        "--before",
        required=True,
        help="JSON file of " + _help.BEFORE_PACKET_HELP,
    )
    locality_delta.add_argument(
        "--after", required=True, help="JSON file of " + _help.AFTER_PACKET_HELP
    )
    locality_delta.add_argument(
        "--result-mode",
        choices=("default", "relationships"),
        default="default",
        help="compare structural locality or explicit relationship evidence",
    )
    locality_delta.set_defaults(
        func=_structural_locality_delta_code, automatic_update_check=True
    )


def _add_context_cli(
    sub: _SubParsersAction[ArgumentParser], *, add_common_arguments: Callable[..., None]
) -> None:
    context_code = sub.add_parser(
        "context", help="build a token-budgeted repository context pack"
    )
    add_common_arguments(context_code, inherited=True)
    context_code.add_argument("query")
    context_code.add_argument(
        "--budget",
        type=int,
        default=REPOSITORY_CONTEXT_DEFAULTS.token_budget,
        help=_help.TASK_BUDGET_HELP,
    )
    context_code.add_argument(
        "--limit",
        type=int,
        default=REPOSITORY_CONTEXT_DEFAULTS.limit,
        help=_help.TASK_LIMIT_HELP,
    )
    context_code.add_argument(
        "--level",
        choices=("orient", "outline", "evidence", "source"),
        default=REPOSITORY_CONTEXT_DEFAULTS.disclosure.value,
        help="progressive disclosure level; source preserves the pre-0.10.12 behavior",
    )
    context_code.add_argument(
        "--compact",
        action="store_true",
        help="emit the same context JSON on a single line without indentation",
    )
    context_code.set_defaults(func=_context_code, automatic_update_check=True)


def _add_task_bounds(parser: ArgumentParser) -> None:
    parser.add_argument(
        "--budget",
        type=int,
        default=TASK_EVIDENCE_DEFAULT_OPTIONS.token_budget,
        help=_help.TASK_BUDGET_HELP,
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=TASK_EVIDENCE_DEFAULT_OPTIONS.limit,
        help=_help.TASK_LIMIT_HELP,
    )
    parser.add_argument(
        "--per-role",
        type=int,
        default=TASK_EVIDENCE_DEFAULT_OPTIONS.per_role,
        help=_help.TASK_ROLE_HELP,
    )


def _add_task_evidence_cli(
    sub: _SubParsersAction[ArgumentParser], *, add_common_arguments: Callable[..., None]
) -> None:
    task_evidence = sub.add_parser(
        "task-evidence",
        help="resolve one task into bounded edit/verify/source repository evidence",
        description=_help.operation_description("task_evidence"),
        epilog=(
            "examples:\n"
            "  hashmarks task-evidence 'fix the Git status failure in map sync' --plain\n"
            "  hashmarks task-evidence 'fix the Git status failure in map sync' --result-mode initial --presentation text\n"
            "  hashmarks task-evidence 'rename the index store' --result-mode default --presentation none > prior.json\n"
            "  hashmarks task-evidence 'add a cache entry' --presentation compact"
        ),
    )
    add_common_arguments(task_evidence, inherited=True)
    display = task_evidence.add_mutually_exclusive_group()
    display.add_argument(
        "--presentation",
        choices=FORMATS,
        default="none",
        help=_help.CLI_PRESENTATION_HELP,
    )
    display.add_argument(
        "--plain",
        action="store_true",
        help="read bounded initial evidence directly as text; navigation only, not a saved full v5 packet",
    )
    task_evidence.add_argument("task", help=_help.TASK_QUERY_HELP)
    task_evidence.add_argument(
        "--result-mode",
        choices=("default", "initial"),
        default=None,
        help=_help.CLI_TASK_MODE_HELP,
    )
    task_evidence.add_argument(
        "--supplied-observations", help=_help.CLI_SUPPLIED_OBSERVATIONS_HELP
    )
    _add_task_bounds(task_evidence)
    task_evidence.set_defaults(func=_task_evidence_code, automatic_update_check=True)

    verification_relevance = sub.add_parser(
        "verification-relevance",
        help="rank bounded deterministic verification surfaces for an external consumer",
    )
    add_common_arguments(verification_relevance, inherited=True)
    verification_relevance.add_argument("task")
    verification_relevance.add_argument(
        "--limit",
        type=int,
        default=VERIFICATION_RELEVANCE_DEFAULTS.limit,
        help=_help.TASK_LIMIT_HELP,
    )
    verification_relevance.add_argument(
        "--candidate-limit",
        type=int,
        default=VERIFICATION_RELEVANCE_DEFAULTS.candidate_limit,
        help="maximum candidate surfaces ranked before the limit",
    )
    verification_relevance.set_defaults(
        func=_verification_relevance_code, automatic_update_check=True
    )


def _add_change_cli(
    sub: _SubParsersAction[ArgumentParser], *, add_common_arguments: Callable[..., None]
) -> None:
    change_impact = sub.add_parser(
        "change-impact",
        help="expose bounded changed-code impact and verification relevance",
        description=_help.operation_description("change_impact"),
        epilog=(
            "example:\n"
            "  hashmarks change-impact 'fix overlay reporting' --changed hashmarks/codemap/model.py"
        ),
    )
    add_common_arguments(change_impact, inherited=True)
    _add_evidence_presentation_cli(change_impact)
    change_impact.add_argument("task", help=_help.TASK_QUERY_HELP)
    change_impact.add_argument(
        "--changed",
        action="append",
        required=True,
        help=_help.CHANGED_PATHS_HELP + "; repeatable",
    )
    change_impact.add_argument(
        "--changed-line-span",
        action="append",
        metavar="PATH:START:END",
        help=_help.CHANGED_LINES_HELP + "; repeatable, requires --changed",
    )
    defaults = CHANGE_IMPACT_DEFAULT_REQUEST
    options = defaults.options
    change_impact.add_argument(
        "--limit", type=int, default=defaults.limit, help=_help.TASK_LIMIT_HELP
    )
    change_impact.add_argument(
        "--per-role", type=int, default=defaults.per_role, help=_help.TASK_ROLE_HELP
    )
    change_impact.add_argument(
        "--impact-limit",
        type=int,
        default=options.impact_limit_per_surface,
        help="maximum affected paths per surface",
    )
    change_impact.add_argument(
        "--max-depth", type=int, default=options.max_depth, help=_help.MAX_DEPTH_HELP
    )
    change_impact.add_argument(
        "--project-impact-limit",
        type=int,
        help="independent maximum affected-project provenance rows",
    )
    change_impact.add_argument(
        "--project-impact-encoding",
        choices=("verbose", "compact"),
        default=options.project_impact_encoding,
        help="project provenance transport encoding",
    )
    change_impact.set_defaults(func=_change_impact_code, automatic_update_check=True)

    post_change = sub.add_parser(
        "post-change",
        help="refresh reported changed paths and emit changed/reusable repository evidence",
        description=_help.operation_description("post_change"),
    )
    add_common_arguments(post_change, inherited=True)
    _add_evidence_presentation_cli(post_change)
    post_change.add_argument("task", help=_help.TASK_QUERY_HELP)
    post_change.add_argument(
        "--changed",
        action="append",
        required=True,
        help=_help.CHANGED_PATHS_HELP + "; repeatable",
    )
    post_change.add_argument(
        "--previous-evidence",
        required=True,
        help="saved " + _help.PREVIOUS_V5_HELP,
    )
    _add_task_bounds(post_change)
    post_change.set_defaults(func=_post_change_code, automatic_update_check=True)


def add_repository_cli(
    sub: _SubParsersAction[ArgumentParser], *, add_common_arguments: Callable[..., None]
) -> None:
    """Register repository-intelligence CLI families without owning top-level CLI policy."""
    _add_map_cli(sub, add_common_arguments=add_common_arguments)
    _add_navigation_cli(sub, add_common_arguments=add_common_arguments)
    _add_graph_cli(sub, add_common_arguments=add_common_arguments)
    _add_context_cli(sub, add_common_arguments=add_common_arguments)
    _add_task_evidence_cli(sub, add_common_arguments=add_common_arguments)
    _add_change_cli(sub, add_common_arguments=add_common_arguments)
    _add_source_observation_cli(sub, add_common_arguments=add_common_arguments)
    _add_json_observation_cli(sub, add_common_arguments=add_common_arguments)
    declarations = sub.add_parser(
        "repository-declarations",
        help="observe declarations in explicitly selected repository source files",
        description=_help.operation_description("repository_declarations")
        + " CLI supplies discovery only.",
    )
    add_common_arguments(declarations, inherited=True)
    _add_evidence_presentation_cli(declarations)
    declarations.add_argument(
        "--python-backend-path",
        action="append",
        metavar="PATH",
        help="Python backend source to inspect, repeatable",
    )
    declarations.add_argument(
        "--python-interface-json",
        metavar="FILE",
        help="JSON object selecting interface paths, receiver names and syntax options",
    )
    declarations.add_argument(
        "--include-class-fields",
        action="store_true",
        help="include class field declarations from the selected Python sources",
    )
    declarations.add_argument(
        "--make-path",
        action="append",
        metavar="PATH",
        help="Make file to inspect, repeatable",
    )
    declarations.add_argument(
        "--shell-path",
        action="append",
        metavar="PATH",
        help="shell script to inspect, repeatable",
    )
    declarations.add_argument(
        "--python-uv-manifest-path",
        action="append",
        metavar="PATH",
        help="Python project manifest to inspect, repeatable",
    )
    declarations.add_argument(
        "--source-selection-json",
        metavar="FILE",
        help="JSON object of "
        + _help.DECLARATION_SELECTION_HELP
        + "; replaces selection flags",
    )
    declarations.add_argument(
        "--previous-observation",
        help="JSON file of " + _help.PREVIOUS_OBSERVATION_HELP + " (discovery)",
    )
    declarations.set_defaults(
        func=_repository_declarations_code, automatic_update_check=True
    )


def _add_json_observation_cli(
    sub: _SubParsersAction[ArgumentParser], *, add_common_arguments: Callable[..., None]
) -> None:
    for name, handler, description in (
        (
            "verification-membership",
            _verification_membership_code,
            "bind a supplied verification membership report to repository sources",
        ),
        (
            "correlate-evidence",
            _correlate_evidence_code,
            "correlate caller-supplied evidence with repository sources",
        ),
        (
            "dependency-codemap",
            _dependency_codemap_code,
            "observe caller-supplied dependency evidence",
        ),
        (
            "repository-intelligence-query",
            _repository_intelligence_query_code,
            "observe a bounded repository-intelligence surface",
        ),
    ):
        command = sub.add_parser(
            name,
            help=description,
            description=_help.operation_description(name.replace("-", "_"))
            or description,
        )
        add_common_arguments(command, inherited=True)
        _add_evidence_presentation_cli(command)
        command.add_argument(
            "--input-json",
            required=True,
            metavar="FILE",
            help=_help.operation_contract(name.replace("-", "_")).json_request_help
            or "JSON file containing the operation request",
        )
        command.set_defaults(func=handler, automatic_update_check=True)
