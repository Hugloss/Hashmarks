"""Qualified absence over definitions and imports in one indexed scope.

An absence claim is only qualified when the scope is proven complete for
the fact being denied: every source-visible file in scope is indexed and
parsed. A parse-failed file could hide the definition or import, so any
parse failure makes the result ``unknown`` rather than absent. Presence
is always reported from the same generation-bound read.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .structural_locality import RepositoryStructure


def absence_query(
    structure: RepositoryStructure, prefix: str, *, kind: str, value: str
) -> dict[str, object]:
    """Report whether ``value`` is present in the indexed scope at ``prefix``.

    ``kind`` is ``"definition"`` (an exact Python symbol name) or
    ``"import"`` (an exact imported module in Python files). The index is
    synchronized first, so the count and the completeness check come from
    the same generation. Qualification requires every Python file in scope
    to have parsed; other languages do not affect the claim.
    """
    if kind not in {"definition", "import"}:
        raise ValueError("absence kind must be 'definition' or 'import'")
    if not value or not value.strip():
        raise ValueError("absence value must be non-empty")
    structure.index.sync()
    state = structure.store.absence_scope_state(prefix)
    count = (
        structure.store.absence_definition_count(prefix, value)
        if kind == "definition"
        else structure.store.absence_import_count(prefix, value)
    )
    qualified = state["files"] > 0 and state["parse_error_files"] == 0
    if count > 0:
        return {
            "kind": kind,
            "value": value,
            "prefix": prefix,
            "present": True,
            "count": count,
            "qualified": qualified,
            "negative_evidence_admissible": False,
        }
    return {
        "kind": kind,
        "value": value,
        "prefix": prefix,
        "present": False,
        "count": 0,
        "qualified": qualified,
        "negative_evidence_admissible": qualified,
    }
