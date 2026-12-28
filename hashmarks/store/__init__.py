"""Persistence facade: the only public import surface for storage.

Private modules own the SQLite map store, query mixin, artifact store and
decode reuse. Outside production code imports from this facade, never from
the private modules.
"""

from __future__ import annotations

from ._artifacts import ArtifactStore
from ._decode_reuse import ArtifactReads
from ._map_store import (
    RepositoryIndexEconomics,
    WorkspaceMapStore,
    WorkspaceStateMismatchError,
)
from ._queries import MAX_REFERENCE_QUERY_ROWS, FileReuseRow, configure_symbol_indexes

__all__ = [
    "ArtifactReads",
    "ArtifactStore",
    "FileReuseRow",
    "MAX_REFERENCE_QUERY_ROWS",
    "RepositoryIndexEconomics",
    "WorkspaceMapStore",
    "WorkspaceStateMismatchError",
    "configure_symbol_indexes",
]
