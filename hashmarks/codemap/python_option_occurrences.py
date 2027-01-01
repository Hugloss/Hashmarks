"""Bounded current-source witnesses for explicitly spelled Python CLI options.

The existing lexical index narrows candidates; the existing scoped literal
observer qualifies actual source bytes. No parser invocation, runtime option
binding, ownership, absence or test sufficiency is inferred by this projection.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Sequence
from typing import TYPE_CHECKING, Any, cast

from hashmarks.records import EvidenceVisibility

from .option_literals import option_boundary, validate_option_witnesses
from .providers import source_grammar
from .query_primitives import _TASK_STOPWORDS, _query_terms
from .repository_domains import RepositoryDomain, classify_repository_path

if TYPE_CHECKING:
    from .repository_source import RepositorySource

_INDEX_ROWS = 256
_SOURCE_PATHS = 12
_TEST_PATHS = 8
_MAX_PATHS = 32
_SOURCE_MATCHES = 128
_MAX_WITNESSES = 8
_MAX_ANCHORS = 2


def _test_path(path: str) -> bool:
    return RepositoryDomain.TEST in classify_repository_path(path)


def _paths_for_anchor(
    source: RepositorySource,
    anchor: str,
    context_terms: Sequence[str],
    omissions: set[str],
    witness_limit: int,
) -> list[str]:
    rows = source.store.lexical_candidates(
        [anchor.lower()], limit=_INDEX_ROWS + 1, source_only=True
    )
    if len(rows) > _INDEX_ROWS:
        omissions.add("indexed-option-line-limit")
    paths = list(
        dict.fromkeys(
            str(row["path"])
            for row in rows[:_INDEX_ROWS]
            if source_grammar(str(row["path"])) == "python"
            and source.files.decide(str(row["path"])).evidence_visibility
            is EvidenceVisibility.SOURCE
        )
    )
    counts = Counter(str(row["path"]) for row in rows[:_INDEX_ROWS])
    paths.sort(key=lambda path: (-counts[path], path))
    if context_terms and paths:
        ranked = source.reads.lexical_file_candidates(
            context_terms, limit=len(paths), paths=paths
        )
        paths = list(dict.fromkeys([*(str(row["path"]) for row in ranked), *paths]))
    production = [path for path in paths if not _test_path(path)]
    tests = [path for path in paths if _test_path(path)]
    # Retain exact-option-rich test paths before broad prose coincidences.
    tests.sort(key=lambda path: -counts[path])
    source_limit = min(_SOURCE_PATHS, max(4, witness_limit * 2))
    test_limit = min(_TEST_PATHS, max(3, witness_limit))
    if len(production) > source_limit or len(tests) > test_limit:
        omissions.add("indexed-option-path-limit")
    return production[:source_limit] + tests[:test_limit]


def _excerpt_match(row: Mapping[str, Any]) -> tuple[Mapping[str, Any], int] | None:
    for excerpt in row.get("context_excerpt", []):
        if excerpt["role"] == "match":
            return excerpt, int(row["column"]) - int(excerpt["start_column"])
    return None


def _exact_boundary_match(row: Mapping[str, Any]) -> tuple[bool, bool]:
    """The underlying observer reports substrings; prove the option boundary."""
    matched = _excerpt_match(row)
    if matched is None:
        return False, False
    excerpt, start = matched
    literal = row["literal"]
    text = excerpt["text"]
    end = start + len(literal)
    if start < 0 or end > len(text) or text[start:end] != literal:
        return False, False
    if (start == 0 and excerpt["truncated_left"]) or (
        end == len(text) and excerpt["truncated_right"]
    ):
        return False, False
    left = text[start - 1] if start else ""
    right = text[end] if end < len(text) else ""
    if (left and not option_boundary(left)) or (right and not option_boundary(right)):
        return False, False
    quoted = (
        left in ("'", '"')
        and left == right
        and row["occurrence_kind"] == "string-literal"
    )
    return True, quoted


def _witness_row(row: Mapping[str, Any], *, quoted: bool) -> dict[str, object]:
    line = row["line"]
    # Preserve the source observer's exact context records. The following
    # line is unnecessary for a first locator; disclose that it was omitted.
    excerpts = [item for item in row["context_excerpt"] if item["line"] <= line]
    return {
        "path": row["path"],
        "line": line,
        "column": row["column"],
        "column_unit": row["column_unit"],
        "literal": row["literal"],
        "enclosing_symbol": row["enclosing_symbol"],
        "symbol_basis": row["symbol_basis"],
        "member_revision": row["member_revision"],
        "evidence_identity": row["evidence_identity"],
        "occurrence_kind": row["occurrence_kind"],
        "quoted_spelling": quoted,
        **(
            {"option_call_context": row["option_call_context"]}
            if "option_call_context" in row
            else {}
        ),
        "path_role": "test-path" if _test_path(row["path"]) else "non-test-path",
        "context_excerpt": excerpts,
        "context_rows_omitted": len(row["context_excerpt"]) - len(excerpts),
    }


def _near_option_call(row: Mapping[str, Any]) -> bool:
    # Ordering a locator is not a declaration claim. These are only literal
    # call-name spellings in the actual observed neighboring source lines.
    return any(
        name in item["text"]
        for item in row["context_excerpt"]
        for name in ("add_argument(", ".option(", ".argument(", "Option(")
    )


def _ordered_witnesses(
    rows: Sequence[dict[str, object]],
    anchors: Sequence[str],
    paths: Sequence[str],
    context_terms: Sequence[str],
) -> list[dict[str, object]]:
    ranks = {path: rank for rank, path in enumerate(paths)}
    exact_test_counts = Counter(
        (str(row["literal"]), str(row["path"]))
        for row in rows
        if row["path_role"] == "test-path" and row["quoted_spelling"]
    )
    context = set(context_terms)
    ranked = sorted(
        rows,
        key=lambda row: (
            row["path_role"] == "non-test-path" and "option_call_context" not in row,
            not row["quoted_spelling"],
            not _near_option_call(row),
            -exact_test_counts[(str(row["literal"]), str(row["path"]))],
            -len(
                context.intersection(_query_terms(str(row["enclosing_symbol"] or "")))
            ),
            ranks.get(str(row["path"]), len(ranks)),
            int(cast("int", row["line"])),
            int(cast("int", row["column"])),
        ),
    )
    # Balance explicitly requested anchors and source/test path roles. This
    # is only bounded positive disclosure; no test relation is inferred.
    groups = [
        [row for row in ranked if row["literal"] == anchor and row["path_role"] == role]
        for role in ("non-test-path", "test-path")
        for anchor in anchors
    ]
    ordered = []
    for index in range(max((len(group) for group in groups), default=0)):
        for group in groups:
            if index < len(group):
                ordered.append(group[index])
    return ordered


def _source_witnesses(packet: Mapping[str, Any]) -> list[dict[str, object]]:
    rows = []
    for row in packet["occurrences"]:
        exact, quoted = _exact_boundary_match(row)
        if exact:
            rows.append(_witness_row(row, quoted=quoted))
    return rows


def observe_python_options(
    source: RepositorySource,
    anchors: Sequence[str],
    *,
    task: str = "",
    limit: int = _MAX_WITNESSES,
    reuse_member: bool = False,
) -> dict[str, object]:
    """Retrieve actual long-option spelling witnesses from existing source authority."""
    selected = tuple(dict.fromkeys(anchors))[:_MAX_ANCHORS]
    omissions = {"bounded-index-candidate-paths"}
    if len(set(anchors)) > len(selected):
        omissions.add("option-anchor-limit")
    terms = [term for term in _query_terms(task) if term not in _TASK_STOPWORDS][:16]
    paths = list(
        dict.fromkeys(
            path
            for anchor in selected
            for path in _paths_for_anchor(source, anchor, terms, omissions, limit)
        )
    )
    if len(paths) > _MAX_PATHS:
        omissions.add("combined-option-path-limit")
    paths = paths[:_MAX_PATHS]
    packet = (
        source.scoped_literals(
            paths,
            selected,
            limit=_SOURCE_MATCHES,
            max_total_bytes=1_048_576,
            max_member_bytes=262144,
            context_lines=1,
            python_option_call_context=True,
            reuse_member=reuse_member,
        )
        if paths
        else None
    )
    rows = _source_witnesses(packet) if packet is not None else []
    if packet is not None:
        if packet["source_coverage"] != "complete":
            omissions.add("source-observation-incomplete")
        if packet["observed_match_count"] != len(
            cast("list[object]", packet["occurrences"])
        ):
            omissions.add("source-occurrence-limit")
    ordered = _ordered_witnesses(rows, selected, paths, terms)
    shown = ordered[: max(0, min(limit, _MAX_WITNESSES))]
    return {
        "coverage": "bounded-python-option-occurrences",
        "ownership_authority": False,
        "negative_evidence_admissible": False,
        "anchors": list(selected),
        "candidate_paths_selected": len(paths),
        "source_freshness": packet["freshness"] if packet is not None else "unknown",
        "source_observation_identity": packet["observation_identity"]
        if packet is not None
        else None,
        "observed_boundary_matches": len(ordered),
        "omitted_observed_matches": len(ordered) - len(shown),
        "omissions": sorted(omissions),
        "shown": shown,
    }


def _find_witness_row(row: dict[str, object], index: int) -> dict[str, object]:
    result = {
        **row,
        "kind": "option-occurrence",
        "name": row["literal"],
        "qualname": row["enclosing_symbol"],
        "lines": [row["line"], row["line"]],
        "evidence_visibility": "source",
    }
    # Alternate locators do not need repeated surrounding source in the
    # first answer. Keep exact identities and disclose the omitted excerpts.
    if index >= 2:
        result["context_rows_omitted"] = int(
            cast("int", row["context_rows_omitted"])
        ) + len(cast("list[object]", row["context_excerpt"]))
        result["context_excerpt"] = []
    return result


def option_find_packet(
    source: RepositorySource, query: str, anchors: Sequence[str], *, limit: int
) -> dict[str, object]:
    """A positive source-spelling find response, not an identifier uniqueness proof."""
    from hashmarks.freshness import CONTINUITY_EVIDENCE_NEEDED, freshness_state
    from hashmarks.operation_contract import (
        operation_schema,
        validate_operation_response,
    )

    source.reads.ready()
    if type(limit) is not int or limit < 1:
        raise ValueError("limit must be >= 1")
    group = observe_python_options(source, anchors, limit=limit)
    validate_option_witnesses(group)
    rows = cast("list[dict[str, object]]", group.pop("shown"))
    generation, identity_generation, stale = source.reads.generation_status()
    freshness = freshness_state(stale)
    result = {
        "schema": operation_schema("find"),
        "query": query,
        "query_intent": "option-literal",
        "results": [_find_witness_row(row, index) for index, row in enumerate(rows)],
        "generation": generation,
        "identity_generation": identity_generation,
        "freshness": freshness,
        "scope": group["coverage"],
        "completeness": "incomplete",
        "observed_exact_match_count": group["observed_boundary_matches"],
        "truncated": group["omitted_observed_matches"] != 0
        or len(cast("list[str]", group["omissions"])) > 1,
        "negative_evidence": "not-admissible",
        "uniqueness_evidence": "not-admissible",
        "omissions": group["omissions"],
        "admissibility_reasons": [
            "bounded-source-option-observation",
            f"repository-freshness-{freshness}",
        ],
        "option_observation": group,
    }
    if stale is None:
        result["freshness_evidence_needed"] = CONTINUITY_EVIDENCE_NEEDED
    return validate_operation_response("find", result)
