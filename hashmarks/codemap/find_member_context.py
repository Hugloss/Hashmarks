"""One bounded member projection after a complete positive exact lookup."""

from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, cast

from hashmarks.operation_contract import operation_schema, validate_operation_response

if TYPE_CHECKING:
    from .model import SyncResult
    from .repository_context import RepositoryContext


def _member_locator(packet: Mapping[str, object]) -> tuple[str | None, str]:
    if packet.get("query_intent") != "identifier":
        return None, "exact-identifier-required"
    if packet.get("completeness") != "complete":
        return None, "bounded-lookup-incomplete"
    if packet.get("observed_exact_match_count") != 1:
        return None, "one-observed-exact-locator-required"
    rows = packet.get("results")
    if not isinstance(rows, list) or len(rows) != 1:
        return None, "one-observed-exact-locator-required"
    row = rows[0]
    path, qualname = row.get("path"), row.get("qualname")
    if (
        not isinstance(path, str)
        or not path.lower().endswith((".py", ".pyi"))
        or not isinstance(qualname, str)
        or row.get("kind") == "native-definition"
        or row.get("evidence_visibility") != "source"
    ):
        return None, "source-visible-indexed-python-declaration-required"
    return f"{path}::{qualname}", "observed-exact-locator"


def _projection(
    lookup: dict[str, object],
    state: str,
    member: dict[str, object] | None,
) -> dict[str, object]:
    qualification: dict[str, object] = {
        "state": state,
        "basis": "native-exact-find-not-global-uniqueness",
        "selection_authority": False,
    }
    packet: dict[str, object] = {
        **lookup,
        "schema": operation_schema("find", "member-brief"),
        "member_lookup": qualification,
        "member_brief": member,
    }
    # Keep Find's exact claims and all alternatives. Only a selected member
    # already carries its own signature, so don't repeat the ranking score and
    # signature in the locator when exact member evidence was obtained.
    definition = member.get("definition") if member is not None else None
    if isinstance(definition, Mapping) and (
        "signature" in definition or "signature_preview" in definition
    ):
        packet["results"] = [
            {
                key: value
                for key, value in row.items()
                if key
                not in {
                    "score",
                    "signature",
                    "signature_preview",
                    "signature_truncated",
                }
            }
            for row in cast("list[dict[str, object]]", lookup["results"])
        ]
        qualification["locator_details_omitted"] = ["score", "signature"]
    return validate_operation_response("find", packet, mode="member-brief")


def _member_projection(
    context: RepositoryContext, query: str, limit: int, sync: SyncResult | None
) -> dict[str, object]:
    lookup = context.search.packet(query, limit=limit)
    target, state = _member_locator(lookup)
    member = None
    if target is not None:
        member = context.structure.locality(
            target, refresh=False, _prepared_sync=sync, result_mode="member-brief"
        )
    return _projection(lookup, state, member)


def find_member_context(
    context: RepositoryContext, query: str, *, limit: int
) -> dict[str, object]:
    """Reuse Find's locator proof and Structure's exact member without new authority."""
    lookup = context.search.packet(query, limit=limit)
    target, state = _member_locator(lookup)
    if target is None:
        return _projection(lookup, state, None)
    if context.reads.depth:
        return _member_projection(context, query, limit, None)
    # A full explicit sync is the same cut used by ordinary structural
    # locality. Re-run Find under the new read scope before observing a member:
    # newly discovered alternatives must prevent speculative selection.
    sync = context.source.index.sync()
    return context.reads.observe(
        lambda _scope: _member_projection(context, query, limit, sync),
        expected_generation=sync.generation,
    )
