"""Scoped index coverage for navigation, independent of bounded target rows."""

from __future__ import annotations

from collections import Counter
from typing import TYPE_CHECKING, cast

from .model import EvidenceVisibility
from .parsers import (
    GO_PARSER,
    JAVA_PARSER,
    NODE_PARSER,
    PYTHON_PARSER,
    RUST_PARSER,
    SQL_PARSER,
    parser_id,
)
from .providers import TreeSitterRangeProvider

if TYPE_CHECKING:
    from .structural_locality import RepositoryStructure


def target_capability(structure: RepositoryStructure, path: str) -> tuple[str, str]:
    """Keep availability per target even in mixed or explicitly selected scopes."""
    row = structure.reads.file_row(path)
    if not row:
        return "unknown", "unknown"
    language = str(row["language"])
    if row["parse_error"] is not None:
        return language, "unavailable"
    if type(structure.index.range_provider) is not TreeSitterRangeProvider:
        return language, "unknown"
    return language, "bounded-static" if language == "python" else "unavailable"


def _excluded(row: dict) -> dict[str, int]:
    # Parser messages can contain source fragments. Expose only fixed reasons.
    bounded = row.pop("node_bound_files")
    failed = row.pop("syntax_failed_files")
    changed = row.pop("provider_changed_files")
    counts = {
        "no-indexed-declarations": row.pop("no_declaration_files"),
        "native-syntax-unavailable": row["syntax_unavailable_files"],
        "native-syntax-node-bound": bounded,
        "native-syntax-parse-failed": failed,
        "native-syntax-provider-changed": changed,
        "parse-failed": row["parse_error_files"] - bounded - failed - changed,
    }
    return {reason: n for reason, n in counts.items() if n}


def _language_coverage(row: dict, *, canonical_provider: bool) -> dict[str, object]:
    """Describe existing parser ownership without treating ranges as call proof."""
    parser = parser_id(str(row["language"]))
    if not canonical_provider:
        declarations = "configured-provider-index"
    elif parser == PYTHON_PARSER:
        declarations = "python-ast"
    elif parser == NODE_PARSER:
        declarations = "native-syntax"
    elif parser in {GO_PARSER, RUST_PARSER, JAVA_PARSER, SQL_PARSER}:
        declarations = "advisory-outline-with-optional-native-ranges"
    else:
        declarations = "path-only-with-optional-native-ranges"
    exclusions = _excluded(row)
    return {
        **row,
        **({"excluded": exclusions} if exclusions else {}),
        "declaration_basis": declarations,
        # Advisory/polyglot range enrichment and arbitrary provider artifacts
        # do not persist syntax qualification. A null error alone is no proof.
        "syntax_qualified_files": (
            row["files_without_parse_error"]
            if canonical_provider and parser in {PYTHON_PARSER, NODE_PARSER}
            else None
        ),
        "builtin_call_extraction": (
            "python-ast" if parser == PYTHON_PARSER else "not-emitted"
        ),
        "call_evidence_basis": "indexed-call-edges",
        "reference_basis": "bounded-indexed-edge-name-candidates",
        "verification_basis": "bounded-reverse-file-relationships-and-indexed-callers",
        "relationship_completeness": "not-established",
    }


def navigation_coverage(
    structure: RepositoryStructure,
    prefix: str,
    targets: tuple[str, ...],
    *,
    selected_count: int,
) -> dict[str, object]:
    """Project existing indexed facts within the caller's current read scope.

    No path enumeration, provider probing, parsing, or independent freshness
    decision occurs here. The navigation profile owns the surrounding sync and
    generation-bound read. Outline/denied evidence contributes no counts.
    """
    paths = tuple(sorted({target.split("::", 1)[0] for target in targets}))
    # Custom enrichers may replace parser artifacts, including parse_error.
    # Their presence does not attest native syntax, even for a known language.
    canonical_provider = type(structure.index.range_provider) is TreeSitterRangeProvider
    languages = [
        _language_coverage(row, canonical_provider=canonical_provider)
        for row in structure.store.navigation_scope_counts(prefix, paths=paths)
    ]
    count = sum(cast("int", row["indexed_files"]) for row in languages)
    excluded: Counter[str] = Counter()
    for language in languages:
        excluded.update(cast("dict[str, int]", language.get("excluded", {})))
    if selected_count:
        state = "targets-observed"
    elif count:
        state = "no-eligible-callables-observed"
    elif (
        prefix
        and structure.files.decide(prefix).evidence_visibility
        is EvidenceVisibility.DENY
    ):
        state = "policy-denied"
    else:
        state = "no-source-visible-indexed-files-observed"
    nested, nested_bound_hit = structure.files.nested_checkout_count()
    return {
        "scope": "target-files" if targets else "scoped-files",
        "basis": "source-visible-indexed-files",
        "selection_state": state,
        "indexed_files": count,
        "admitted_files": count - excluded.total(),
        "excluded_files": dict(excluded),
        # Nested checkouts stop discovery, so indexed files can be a
        # subset of the visible tree. Counted by directory name only;
        # their contents are never enumerated or disclosed.
        "nested_checkout_count": nested,
        "nested_checkout_bound_hit": nested_bound_hit,
        # The provider fact explains every ``native-syntax-unavailable``
        # count: an unavailable provider is an environment fact, not a
        # property of the files that were indexed without native syntax.
        "native_syntax_provider": structure.index.range_provider.status().as_dict(),
        "languages": languages,
        "negative_evidence_admissible": False,
    }
