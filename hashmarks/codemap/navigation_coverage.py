"""Scoped index coverage for navigation, independent of bounded target rows."""

from __future__ import annotations

from typing import TYPE_CHECKING, cast

from .parsers import GO_PARSER, NODE_PARSER, PYTHON_PARSER, RUST_PARSER, parser_id
from .providers import TreeSitterRangeProvider

if TYPE_CHECKING:
    from .structural_locality import RepositoryStructure


def _language_coverage(row: dict, *, canonical_provider: bool) -> dict[str, object]:
    """Describe existing parser ownership without treating ranges as call proof."""
    parser = parser_id(str(row["language"]))
    if not canonical_provider:
        declarations = "configured-provider-index"
    elif parser == PYTHON_PARSER:
        declarations = "python-ast"
    elif parser == NODE_PARSER:
        declarations = "native-syntax"
    elif parser in {GO_PARSER, RUST_PARSER}:
        declarations = "advisory-outline-with-optional-native-ranges"
    else:
        declarations = "path-only-with-optional-native-ranges"
    return {
        **row,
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
    if selected_count:
        state = "targets-observed"
    elif count:
        state = "no-eligible-callables-observed"
    else:
        state = "no-source-visible-indexed-files-observed"
    return {
        "scope": "target-files" if targets else "scoped-files",
        "basis": "source-visible-indexed-files",
        "selection_state": state,
        "indexed_files": count,
        "languages": languages,
        "negative_evidence_admissible": False,
    }
