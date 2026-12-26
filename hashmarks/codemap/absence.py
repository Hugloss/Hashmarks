"""Exact Python index facts for one synchronized, source-visible scope."""

from __future__ import annotations

from typing import TYPE_CHECKING

from hashmarks.paths import normalize_relative_path

from .providers import TreeSitterRangeProvider

if TYPE_CHECKING:
    from .structural_locality import RepositoryStructure


def absence_query(
    structure: RepositoryStructure, prefix: str, *, kind: str, value: str
) -> dict[str, object]:
    """Count indexed symbol names or import edge targets, never runtime bindings."""
    if kind not in ("definition", "import"):
        raise ValueError("absence kind must be 'definition' or 'import'")
    if not isinstance(value, str) or not value.strip() or "\x00" in value:
        raise ValueError("absence value must be non-empty text without NUL")
    if not isinstance(prefix, str):
        raise ValueError("absence prefix must be a repository-relative path")
    scope = normalize_relative_path(prefix)
    publication = structure.index.sync(include_base_snapshot=False)
    with structure.reads.session(expected_generation=publication.generation):
        freshness = structure.reads.freshness_fields()
        files, errors, count = structure.store.python_occurrence_counts(
            scope, kind=kind, value=value
        )
        # A custom provider may replace both symbols and parse errors. A
        # generation with skipped inputs can retain old index rows.
        reliable = (
            type(structure.index.range_provider) is TreeSitterRangeProvider
            and publication.build_state == "COMPLETE"
            and not publication.skipped
            and freshness["stale"] is not True
        )
        # A negative applies only to the complete set of indexed records in
        # this publication. Observer freshness for the live tree stays separate.
        qualified = (
            reliable
            and structure.index.has_discovery_baseline()
            and not publication.warnings
            and files > 0
            and not errors
        )
        present = bool(count) if qualified or (reliable and count) else None
        return {
            "kind": kind,
            "value": value,
            "prefix": scope or ".",
            "scope": "source-visible-indexed-python",
            "basis": "symbol-name" if kind == "definition" else "import-edge-target",
            "repository_identity": "sha256:" + publication.workspace_fingerprint,
            "freshness": {**freshness, "basis": "explicit-sync"},
            "indexed_files": files,
            "parse_error_files": errors,
            "present": present,
            "count": count if present is not None else None,
            "qualified": qualified,
            "negative_evidence_admissible": present is False,
        }
