"""One exact member's admitted source, direct calls and test-path observations.

This deliberately avoids the broader task retrieval/selection and recursive
locality graph when the caller already knows the exact path::qualname.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import TYPE_CHECKING, cast

from hashmarks.operation_contract import operation_schema
from hashmarks.records import EvidenceVisibility

from .decision_session import DecisionRefreshRequired
from .option_literals import long_option_spellings
from .python_option_occurrences import observe_python_options
from .repository_domains import is_test_path
from .source_member_reuse import source_member_once
from .structural_caller_preview import caller_preview
from .structural_dependents import bounded_possible_references
from .structural_direct_calls import LocalityDirectCalls, observe_direct_calls
from .structural_locality_measurement import LocalityReadReuse
from .structural_locality_model import (
    VERIFICATION_MAX_DEPTH,
    LocalityVerification,
    locality_freshness,
    locality_identity,
)
from .structural_member_decorators import (
    attach_member_decorators,
    member_decorator_context,
)
from .structural_test_witness_context import attach_test_witness_context

if TYPE_CHECKING:
    from .model import SyncResult
    from .structural_locality import RepositoryStructure
    from .structural_locality_model import LocalityNode

_MEMBER_SOURCE_BUDGET = 512
_MEMBER_SOURCE_BYTES = 4096
_MEMBER_CALL_LIMIT = 16
_MEMBER_REF_LIMIT = 32
_MEMBER_CALL_DISPLAY = 8
_MEMBER_RELATION_DISPLAY = 4
_TEST_SOURCE_TOKENS = 384
_TEST_SOURCE_BYTES = 3072
_TEST_MEMBER_BYTES = 262144


def _member_definition(
    structure: RepositoryStructure, node: LocalityNode
) -> dict[str, object]:
    identity = {
        "path": node["path"],
        "qualname": node["qualname"],
        "lines": node["lines"],
        "member_revision": node["file_digest"],
        "symbol_source_identity": node["symbol_source_identity"],
    }
    if (
        structure.source.files.decide(node["path"]).evidence_visibility
        is not EvidenceVisibility.SOURCE
    ):
        return {
            **identity,
            "state": "unavailable",
            "reason": "source-visibility",
            "content_complete": False,
        }
    packet = structure.source.read(
        node["symbol_id"], token_budget=_MEMBER_SOURCE_BUDGET, reuse_member=True
    )
    if (
        packet.get("symbol_id") != node["symbol_id"]
        or packet.get("lines") != node["lines"]
    ):
        raise ValueError(
            "member source observation does not match the exact locality declaration"
        )
    definition = {
        **identity,
        "state": "observed",
        "source_schema": packet["schema"],
        "estimated_tokens": packet["estimated_tokens"],
        "source_budget": packet["budget"],
        "source_byte_limit": _MEMBER_SOURCE_BYTES,
        **{
            key: packet[key]
            for key in ("signature", "signature_preview", "signature_truncated")
            if key in packet
        },
        "content_complete": False,
    }
    attach_member_decorators(
        definition,
        member_decorator_context(
            structure, node["path"], node["qualname"], node["lines"]
        ),
    )
    content = packet.get("content")
    if not isinstance(content, str) or packet["too_large"] is True:
        definition["content_omitted"] = "source-token-bound"
    elif len(content.encode("utf-8")) > _MEMBER_SOURCE_BYTES:
        definition["content_omitted"] = "source-byte-bound"
    else:
        definition.update(content=content, content_complete=True)
    return definition


def _direct_call_row(
    row: Mapping[str, object],
    observations: LocalityDirectCalls,
) -> dict[str, object]:
    candidates = cast("list[str]", row["candidate_symbol_ids"])
    if row["resolved_symbol_id"] is not None:
        resolution = "resolved-indexed-symbol"
    elif row in observations.unresolved:
        resolution = "unresolved"
    else:
        resolution = "external-or-unindexed"
    return {
        "line": row["line"],
        "target_text": row["target_text"],
        "confidence": row["confidence"],
        "resolution": resolution,
        "resolved_symbol_id": row["resolved_symbol_id"],
        "candidate_symbol_ids": candidates[:2],
        "candidate_ids_omitted": max(0, len(candidates) - 2),
        "candidate_search": row["candidate_search"],
        **(
            {"binding_limitation": row["binding_limitation"]}
            if "binding_limitation" in row
            else {}
        ),
    }


def _member_direct_calls(observations: LocalityDirectCalls) -> dict[str, object]:
    rows = sorted(
        observations.edges,
        key=lambda row: (cast("int", row["line"] or 0), str(row["target_text"])),
    )
    shown = [_direct_call_row(row, observations) for row in rows[:_MEMBER_CALL_DISPLAY]]
    return {
        "coverage": "bounded-indexed-direct-static-call-observations",
        "negative_evidence_admissible": False,
        "observed_indexed_call_count": observations.observed_count,
        "resolved_or_qualified_call_rows": len(rows),
        "not_examined_due_to_call_bound": observations.observed_count - len(rows),
        "shown": shown,
        "omitted": len(rows) - len(shown),
    }


def _definition_option_test_mentions(
    structure: RepositoryStructure,
    node: LocalityNode,
    definition: Mapping[str, object],
) -> dict[str, object] | None:
    content = definition.get("content")
    if not isinstance(content, str) or not (anchors := long_option_spellings(content)):
        return None
    observation = observe_python_options(
        structure.source, anchors, task=node["qualname"], limit=4, reuse_member=True
    )
    tests = []
    shown_anchors: set[str] = set()
    rows = cast("list[dict[str, object]]", observation["shown"])
    for row in rows:
        literal = str(row["literal"])
        if row["path_role"] != "test-path" or literal in shown_anchors:
            continue
        tests.append(
            {
                key: row[key]
                for key in (
                    "literal",
                    "path",
                    "line",
                    "column",
                    "enclosing_symbol",
                    "quoted_spelling",
                    "member_revision",
                    "evidence_identity",
                )
            }
        )
        shown_anchors.add(literal)
    return {
        "coverage": "bounded-test-path-spellings-of-admitted-definition-options",
        "anchors": observation["anchors"],
        "source_observation_identity": observation["source_observation_identity"],
        "source_freshness": observation["source_freshness"],
        "observed_all_path_spellings": observation["observed_boundary_matches"],
        "omissions": observation["omissions"],
        "shown_test_mentions": tests,
        "negative_evidence_admissible": False,
        "test_selection_authority": False,
    }


def _test_definition_locator(
    callers: Sequence[Mapping[str, object]],
    mentions: Mapping[str, object] | None,
) -> tuple[Mapping[str, object], str, str] | None:
    for row in callers[:_MEMBER_RELATION_DISPLAY]:
        if isinstance(name := row.get("source"), str) and name:
            return row, name, "exact-static-caller"
    if mentions is not None:
        for row in cast("list[dict[str, object]]", mentions["shown_test_mentions"]):
            if isinstance(name := row.get("enclosing_symbol"), str) and name:
                return row, name, "definition-option-spelling"
    return None


def _member_test_definition(
    structure: RepositoryStructure,
    callers: Sequence[Mapping[str, object]],
    mentions: Mapping[str, object] | None,
) -> dict[str, object] | None:
    """One bounded declaration that contains an already observed test witness."""
    locator = _test_definition_locator(callers, mentions)
    if locator is None:
        return None
    row, name, basis = locator
    path = str(row["path"])
    query = f"{path}::{name}"
    result = {
        "path": path,
        "qualname": name,
        "witness_line": row["line"],
        "basis": basis,
        "content_complete": False,
        "test_selection_authority": False,
        "execution_authority": False,
        "source_token_budget": _TEST_SOURCE_TOKENS,
        "source_byte_limit": _TEST_SOURCE_BYTES,
        "member_byte_limit": _TEST_MEMBER_BYTES,
    }
    member, raw = source_member_once(
        structure.source, path, max_bytes=_TEST_MEMBER_BYTES
    )
    if raw is None or member.get("index_state") != "indexed":
        return {
            **result,
            "content_omitted": "source-unavailable",
            "source_reason": member.get("reason") or "indexed-member-unavailable",
        }
    if "member_revision" in row and row["member_revision"] != member["member_revision"]:
        raise DecisionRefreshRequired(path)
    try:
        packet = structure.source.read(
            query, token_budget=_TEST_SOURCE_TOKENS, reuse_member=True
        )
    except (KeyError, PermissionError, OSError):
        return {**result, "content_omitted": "exact-declaration-unavailable"}
    if packet.get("symbol_id") != query:
        return {**result, "content_omitted": "exact-declaration-unavailable"}
    if basis == "definition-option-spelling" and raw.count(b"\r") != raw.count(b"\r\n"):
        return {**result, "content_omitted": "incompatible-witness-line-basis"}
    observed = _test_definition_content(result, packet, member["member_revision"])
    if observed.get("content_complete") is True or observed.get("content_omitted") in (
        "source-token-bound",
        "source-byte-bound",
    ):
        attach_member_decorators(
            observed,
            member_decorator_context(
                structure, path, name, cast("list[int]", packet["lines"]), raw=raw
            ),
        )
    attach_test_witness_context(raw, member, observed)
    return observed


def _test_definition_content(
    result: dict[str, object], packet: Mapping[str, object], revision: object
) -> dict[str, object]:
    # Physical source occurrence lines can differ for bare-CR Python.
    # Do not claim a containing declaration without compatible coordinates.
    lines = cast("list[int]", packet["lines"])
    line = result["witness_line"]
    if type(line) is not int or not lines[0] <= line <= lines[1]:
        return {**result, "content_omitted": "witness-outside-declaration"}
    result.update(
        member_revision=revision,
        lines=lines,
        estimated_tokens=packet["estimated_tokens"],
    )
    content = packet.get("content")
    if not isinstance(content, str) or packet["too_large"] is True:
        return {**result, "content_omitted": "source-token-bound"}
    if len(content.encode("utf-8")) > _TEST_SOURCE_BYTES:
        return {**result, "content_omitted": "source-byte-bound"}
    return {**result, "content": content, "content_complete": True}


def _member_tests(
    structure: RepositoryStructure, node: LocalityNode, definition: Mapping[str, object]
) -> dict[str, object]:
    # Preserve exact caller evidence separately from broader file import
    # relationships. The latter use the existing ordered navigation producer.
    exact_paths = LocalityVerification.members(
        str(row["path"])
        for row in node["exact_callers"]
        if is_test_path(str(row["path"]))
    )
    test_callers = [
        row for row in node["exact_callers"] if str(row["path"]) in exact_paths
    ]
    navigation = structure.relationships.test_navigation(
        node["path"], max_depth=VERIFICATION_MAX_DEPTH, limit=_MEMBER_RELATION_DISPLAY
    )
    mentions = (
        _definition_option_test_mentions(structure, node, definition)
        if not test_callers
        else None
    )
    test_definition = _member_test_definition(structure, test_callers, mentions)
    return {
        "exact_test_callers": caller_preview(
            test_callers, node["path"], limit=_MEMBER_RELATION_DISPLAY
        ),
        **({"test_definition": test_definition} if test_definition is not None else {}),
        **(
            {"definition_option_test_mentions": mentions}
            if mentions is not None
            else {}
        ),
        "file_import_witnesses": {
            key: navigation[key]
            for key in (
                "schema",
                "generation",
                "identity_generation",
                "stale",
                "roots",
                "root_test_paths",
                "tests",
                "observed_test_count",
                "omitted_test_count",
                "bounds",
                "completeness",
                "negative_evidence_admissible",
            )
            if key in navigation
        },
        "test_selection_authority": False,
    }


def _member_possible_references(
    structure: RepositoryStructure,
    node: LocalityNode,
    ref_bound: int,
    *,
    reexports: Sequence[tuple[str, str]],
) -> dict[str, object] | None:
    if not node["exact_callers"]:
        return bounded_possible_references(
            structure,
            node,
            ref_bound,
            display_limit=2,
            context_mode="match",
            reexports=reexports,
        )
    if (
        node["kind"] == "method"
        and node["path"].endswith(".py")
        and all(row["path"] == node["path"] for row in node["exact_callers"])
    ):
        return (
            bounded_possible_references(
                structure, node, ref_bound, display_limit=2, require_call_sites=True
            )
            or None
        )
    return None


def structural_member(  # noqa: PLR0913 - native locality bounds and explicit display scope
    structure: RepositoryStructure,
    target: str,
    *,
    call_limit: int,
    ref_limit: int,
    candidate_limit: int,
    sync: SyncResult | None,
    include_possible_references: bool,
) -> dict[str, object]:
    """Capture one exact declaration without recursive callee traversal."""
    structure.reads.ready()
    target_row = structure._exact_locality_target(target)
    call_bound = min(call_limit, _MEMBER_CALL_LIMIT)
    ref_bound = min(ref_limit, _MEMBER_REF_LIMIT)
    reexports: list[tuple[str, str]] = []
    node = structure._locality_node(
        target_row,
        navigation_depth=0,
        ref_limit=ref_bound,
        reuse=LocalityReadReuse(
            reexports=reexports if include_possible_references else None
        ),
    )
    definition = _member_definition(structure, node)
    direct = observe_direct_calls(
        structure, target_row, limit=call_bound, candidate_limit=candidate_limit
    )
    tests = _member_tests(structure, node, definition)
    # Bind the receipt to the evidence actually gathered. Source-tests
    # retains option and test witnesses above but never displays mentions.
    mentions = (
        _member_possible_references(structure, node, ref_bound, reexports=reexports)
        if include_possible_references
        else None
    )
    exact_callers = caller_preview(
        node["exact_callers"], node["path"], limit=_MEMBER_RELATION_DISPLAY
    )
    result: dict[str, object] = {
        "schema": operation_schema("structural_locality", "member"),
        "target": node["symbol_id"],
        "target_source_identity": node["symbol_source_identity"],
        "freshness": locality_freshness(
            structure.reads.generation_status_detail(), sync
        ),
        "definition": definition,
        "direct_calls": _member_direct_calls(direct),
        "exact_callers": exact_callers,
        "unresolved_caller_candidates": caller_preview(
            node["unresolved_caller_candidates"],
            node["path"],
            limit=_MEMBER_RELATION_DISPLAY,
        ),
        "caller_reference_bound_complete": node["caller_reference_bound_complete"],
        "caller_reference_incomplete_reasons": node.get(
            "caller_reference_incomplete_reasons", []
        ),
        "related_tests": tests,
        **(
            {
                "possible_references": mentions,
                "reference_basis": "bounded name/import spelling mentions, not calls or runtime binding",
            }
            if mentions is not None
            else {}
        ),
        "bounds": {
            "direct_calls_only": True,
            "call_limit": call_bound,
            "ref_limit": ref_bound,
            "source_tokens": _MEMBER_SOURCE_BUDGET,
            "source_bytes": _MEMBER_SOURCE_BYTES,
            "displayed_direct_calls": _MEMBER_CALL_DISPLAY,
            "displayed_relationships": _MEMBER_RELATION_DISPLAY,
        },
        "coverage": "bounded-exact-member-source-and-direct-static-evidence",
        "negative_evidence_admissible": False,
        "ownership_authority": False,
        "execution_authority": False,
        "full_result_mode": "default",
    }
    return {**result, "evidence_identity": locality_identity(result)}
