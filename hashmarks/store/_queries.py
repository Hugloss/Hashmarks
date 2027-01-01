from __future__ import annotations

import json
import unicodedata
from collections import OrderedDict
from contextlib import contextmanager
from dataclasses import dataclass, field
from itertools import islice
from typing import TYPE_CHECKING, cast

from hashmarks.sqlite_boundary import sqlite_transaction

from ._symbol_occurrences import (
    owner_candidates,
    plain_probe,
    preload_names,
    read_occurrences,
    symbol_text_bytes,
)

if TYPE_CHECKING:
    import sqlite3
    from collections.abc import Iterable, Iterator, Sequence

    from ._map_store import WorkspaceMapStore


# Bounded semantic readers retain at most 1,024 references and request one
# additional row to distinguish a complete prefix from a truncated universe.
MAX_REFERENCE_QUERY_ROWS = 1025

# Digest, artifact key, visibility, module name and derived-node presence.
FileReuseRow = tuple[str, str, str, str, bool]
_MAX_RECONCILIATION_ROWS = 1024
_MAX_CANDIDATE_SEARCHES = 512
_CandidateKey = tuple[str, str | None, int]


# Independent limits for path groups and snapshot-local candidate probes.
# Signatures can dwarf all other columns.
_MAX_SYMBOL_ROWS = 8192
_MAX_SYMBOL_TEXT_BYTES = 4 * 1024 * 1024


# A different Unicode data version can change str.lower(). Include it in the
# indexed expression so a reader cannot silently use another runtime's keys.
_SYMBOL_LOWER = "hashmarks_lower_" + unicodedata.unidata_version.replace(".", "_")


def configure_symbol_indexes(db: sqlite3.Connection) -> None:
    """Bind symbol queries and indexes to Python's spelling rules."""
    db.create_function(_SYMBOL_LOWER, 1, str.lower, deterministic=True)
    # Match locality_target_parts without maintaining a second Unicode space list.
    db.create_function("hashmarks_strip", 1, str.strip, deterministic=True)
    with sqlite_transaction(db, begin="BEGIN IMMEDIATE"):
        for column in ("name", "qualname"):
            index = f"symbol_{column}_lower_idx"
            definition = f"CREATE INDEX {index} ON symbol({_SYMBOL_LOWER}({column}))"
            row = db.execute(
                "SELECT sql FROM sqlite_master WHERE type='index' AND name=?",
                (index,),
            ).fetchone()
            if row is not None and row[0] == definition:
                continue
            db.execute(f"DROP INDEX IF EXISTS {index}")
            db.execute(definition)


# Keep the coverage count and bounded overlap sample on the same admission
# predicate. A Java type or SQL object can contribute a name without a callable.
_NAVIGATION_DECLARATION = """EXISTS (
    SELECT 1 FROM symbol s WHERE s.path=f.path
    AND (s.kind IN ('function','method','class') OR (f.language IN ('java','sql') AND s.kind != 'binding')))"""


def _navigation_file_scope(
    prefix: str, paths: Sequence[str] = ()
) -> tuple[str, dict[str, str]]:
    """Select source-visible members without scanning unrelated directories."""
    visible = "SELECT path,language,parse_error FROM file_map WHERE evidence_visibility='source'"
    if paths:
        return (
            f"{visible} AND path IN (SELECT value FROM json_each(:paths))",
            {"paths": json.dumps(list(paths))},
        )
    if not prefix:
        return visible, {}
    # These binary ranges are disjoint. Separate probes let SQLite merge
    # their ordered results and stop at the overlap limit.
    return (
        f"{visible} AND path=:root UNION ALL "
        f"{visible} AND path>=:lower AND path<:upper",
        {"root": prefix, "lower": prefix + "/", "upper": prefix + "0"},
    )


@dataclass(slots=True)
class _ReconciliationInputs:
    """Raw inputs for one read-only view, never binding or freshness decisions."""

    files: dict[str, FileReuseRow] = field(default_factory=dict)
    parsed_python: set[str] | None = None
    probes: dict[_CandidateKey, list[dict]] = field(default_factory=dict)
    prefetched: set[_CandidateKey] = field(default_factory=set)
    rows: int = 0
    text_bytes: int = 0

    def accept_preload(
        self, staged: dict[_CandidateKey, list[dict]], count: int, weight: int
    ) -> None:
        """Take ownership of a complete batch checked against the remaining budgets."""
        self.probes.update(staged)
        self.prefetched.update(staged)
        self.rows += count
        self.text_bytes += weight

    def retain_probe(self, key: _CandidateKey, rows: list[dict]) -> bool:
        if (
            len(self.probes) >= _MAX_CANDIDATE_SEARCHES
            or self.rows + len(rows) > _MAX_SYMBOL_ROWS
        ):
            return False
        query, path, _ = key
        size = (
            len(query.encode()) + len((path or "").encode()) + symbol_text_bytes(rows)
        )
        if self.text_bytes + size > _MAX_SYMBOL_TEXT_BYTES:
            return False
        # Keep the entire ordered probe, including any truncation lookahead.
        # SQLite columns are scalars. Never share mutable rows with callers.
        self.probes[key] = [row.copy() for row in rows]
        self.rows += len(rows)
        self.text_bytes += size
        return True


@dataclass(slots=True)
class _DecodedSymbols:
    """Disposable SQLite row decoding for one store and publication."""

    stamp: tuple[int, int, int]
    groups: OrderedDict[str, tuple[list[dict], int]] = field(
        default_factory=OrderedDict
    )
    rows: int = 0
    text_bytes: int = 0

    def get(self, path: str) -> list[dict] | None:
        group = self.groups.get(path)
        if group is None:
            return None
        self.groups.move_to_end(path)
        return group[0]

    def retain(self, path: str, rows: list[dict]) -> None:
        if not rows or len(rows) > _MAX_SYMBOL_ROWS:
            return
        size = symbol_text_bytes(rows)
        if size > _MAX_SYMBOL_TEXT_BYTES:
            return
        self.groups[path] = rows, size
        self.rows += len(rows)
        self.text_bytes += size
        while self.rows > _MAX_SYMBOL_ROWS or self.text_bytes > _MAX_SYMBOL_TEXT_BYTES:
            _, (discarded, weight) = self.groups.popitem(last=False)
            self.rows -= len(discarded)
            self.text_bytes -= weight


class WorkspaceMapQueryMixin:
    _reconciliation_inputs: _ReconciliationInputs | None = None

    @contextmanager
    def reconciliation_snapshot(self, *, track_python: bool = False) -> Iterator[None]:
        """Share bounded index inputs within one read-only SQLite view."""
        if TYPE_CHECKING:
            self = cast("WorkspaceMapStore", self)
        with self.read_snapshot():
            if self._reconciliation_inputs is not None:
                yield
                return
            self._reconciliation_inputs = _ReconciliationInputs(
                parsed_python=set() if track_python else None
            )
            try:
                yield
            finally:
                self._reconciliation_inputs = None

    def preload_reconciliation_rows(self, paths: Iterable[str]) -> None:
        """Batch already selected members. Excess and missing paths use live lookups."""
        if TYPE_CHECKING:
            self = cast("WorkspaceMapStore", self)
        with self._lock:
            inputs = self._reconciliation_inputs
            rows = inputs.files if inputs is not None else None
            if rows is None or len(rows) >= _MAX_RECONCILIATION_ROWS:
                return
            remaining = _MAX_RECONCILIATION_ROWS - len(rows)
            missing = set(islice(paths, _MAX_RECONCILIATION_ROWS)).difference(rows)
            if missing:
                assert inputs is not None
                rows.update(
                    self.file_reuse_rows(
                        sorted(missing)[:remaining], parsed_python=inputs.parsed_python
                    )
                )

    def retained_python_artifact(self, path: str) -> str | None:
        """Only successful visible Python parses in this bounded read snapshot."""
        if TYPE_CHECKING:
            self = cast("WorkspaceMapStore", self)
        with self._lock:
            inputs = self._reconciliation_inputs
            if (
                inputs is None
                or inputs.parsed_python is None
                or path not in inputs.parsed_python
            ):
                return None
            row = inputs.files.get(path)
            return row[1] if row is not None else None

    def retained_reconciliation_digests(self) -> dict[str, str]:
        """Copy only digest hints already present in the bounded read snapshot."""
        if TYPE_CHECKING:
            self = cast("WorkspaceMapStore", self)
        with self._lock:
            inputs = self._reconciliation_inputs
            if inputs is None:
                return {}
            return {path: row[0] for path, row in inputs.files.items()}

    def reconciliation_row(self, path: str) -> sqlite3.Row | FileReuseRow | None:
        """The caller must still check live admission, digest and parser identity."""
        if TYPE_CHECKING:
            self = cast("WorkspaceMapStore", self)
        with self._lock:
            inputs = self._reconciliation_inputs
            rows = inputs.files if inputs is not None else None
            if rows is not None and path in rows:
                self._count_read("reconciliation_reuse")
                return rows[path]
            self._count_read("reconciliation_point_read")
            if rows is None or len(rows) >= _MAX_RECONCILIATION_ROWS:
                return self.file_row(path)
            # Indirect imports can introduce a path after preloading.
            # Retain only a positive projection in this same snapshot.
            assert inputs is not None
            rows.update(
                self.file_reuse_rows((path,), parsed_python=inputs.parsed_python)
            )
            return rows.get(path)

    def _count_file_batch(self, name: str, size: int) -> None:
        """Include one-path batches so diagnostics can expose individual queries."""
        if TYPE_CHECKING:
            self = cast("WorkspaceMapStore", self)
        self._count_read(name)
        if size == 1:
            self._count_read("singleton_file_batches")

    def has_derived_nodes(self, path: str) -> bool:
        if TYPE_CHECKING:
            self = cast("WorkspaceMapStore", self)
        with self._lock:
            row = self._db.execute(
                "SELECT 1 FROM derived_node WHERE path=? LIMIT 1", (path,)
            ).fetchone()
        return row is not None

    def derived_paths(self, paths: Iterable[str]) -> set[str]:
        """Return paths with derived evidence using bounded SQLite batches."""
        if TYPE_CHECKING:
            self = cast("WorkspaceMapStore", self)
        unique = sorted({str(path) for path in paths if path})
        result: set[str] = set()
        with self._lock:
            for start in range(0, len(unique), 500):
                chunk = unique[start : start + 500]
                if not chunk:
                    continue
                placeholders = ",".join("?" for _ in chunk)
                rows = self._db.execute(
                    f"SELECT DISTINCT path FROM derived_node WHERE path IN ({placeholders})",
                    tuple(chunk),
                ).fetchall()
                result.update(str(row[0]) for row in rows)
        return result

    def unindexed_paths(self, paths: Sequence[str]) -> list[str]:
        """Probe candidate names against the file_map primary key only."""
        if TYPE_CHECKING:
            self = cast("WorkspaceMapStore", self)
        if not paths:
            return []
        with self._lock:
            rows = self._db.execute(
                """SELECT value FROM json_each(?) AS candidates
                WHERE NOT EXISTS (SELECT 1 FROM file_map WHERE path=candidates.value)
                ORDER BY value""",
                (json.dumps(paths),),
            )
            return [str(row[0]) for row in rows]

    def file_reuse_rows(
        self, paths: Iterable[str], *, parsed_python: set[str] | None = None
    ) -> dict[str, FileReuseRow]:
        """Load only warm-reuse authority fields in bounded SQLite batches."""
        if TYPE_CHECKING:
            self = cast("WorkspaceMapStore", self)
        unique = sorted({str(path) for path in paths if path})
        result: dict[str, FileReuseRow] = {}
        # Navigation can request the parse outcome for caller reuse. Keep the
        # five reuse conditions and the normal warm sync projection intact.
        parsed = (
            ", f.language='python' AND f.parse_error IS NULL"
            if parsed_python is not None
            else ""
        )
        with self._lock:
            for start in range(0, len(unique), 500):
                chunk = unique[start : start + 500]
                values = ",".join(["(?)"] * len(chunk))
                self._count_file_batch("file_reuse_batches", len(chunk))
                # Drive indexed lookups from the already deduplicated batch.
                # CROSS JOIN keeps the bounded path list in the outer loop.
                cursor = self._db.execute(
                    f"""WITH wanted(path) AS (VALUES {values})
                    SELECT f.path,f.file_digest,f.artifact_key,f.evidence_visibility,f.module_name,
                    EXISTS(SELECT 1 FROM derived_node d WHERE d.path=f.path){parsed}
                    FROM wanted w CROSS JOIN file_map f ON f.path=w.path""",
                    chunk,
                )
                cursor.row_factory = None
                for row in cursor:
                    if parsed_python is not None:
                        path, digest, artifact, visibility, module, derived, ok = row
                        if ok and visibility == "source" and derived:
                            parsed_python.add(path)
                    else:
                        path, digest, artifact, visibility, module, derived = row
                    result[str(path)] = (
                        str(digest),
                        str(artifact),
                        str(visibility),
                        str(module or ""),
                        bool(derived),
                    )
        return result

    def derived_nodes(self, path: str | None = None) -> list[dict]:
        if TYPE_CHECKING:
            self = cast("WorkspaceMapStore", self)
        with self._lock:
            if path is None:
                rows = self._db.execute(
                    "SELECT * FROM derived_node ORDER BY path,kind"
                ).fetchall()
            else:
                rows = self._db.execute(
                    "SELECT * FROM derived_node WHERE path=? ORDER BY kind", (path,)
                ).fetchall()
        result = []
        for row in rows:
            value = dict(row)
            value["dependencies"] = json.loads(value["dependencies"])
            value["input_identities"] = json.loads(value["input_identities"])
            result.append(value)
        return result

    def outline(
        self, path: str, *, signature_token_limit: int | None = None
    ) -> dict | None:
        if TYPE_CHECKING:
            self = cast("WorkspaceMapStore", self)
        if signature_token_limit is None:
            row = self.file_row(path)
        else:
            self._count_read("file_row")
            with self._lock:
                row = self._db.execute(
                    """SELECT f.*, EXISTS (
                         SELECT 1 FROM symbol s WHERE s.path=f.path AND s.signature_tokens>?
                       ) AS has_oversized_signature FROM file_map f WHERE f.path=?""",
                    (signature_token_limit, path),
                ).fetchone()
        if row is None:
            return None
        return dict(row)

    def symbols_for_path(self, path: str) -> list[dict]:
        if TYPE_CHECKING:
            self = cast("WorkspaceMapStore", self)
        self._count_read("symbols_for_path")
        with self._lock:
            rows = self._db.execute(
                "SELECT * FROM symbol WHERE path=? ORDER BY start_line", (path,)
            ).fetchall()
        return [dict(row) for row in rows]

    def source_symbol_ranges(
        self, path: str, revision: str, *, artifact_key: str, require_parsed: bool
    ) -> list[dict]:
        """Read symbol spans from the same publication as the observed member."""
        if TYPE_CHECKING:
            self = cast("WorkspaceMapStore", self)
        with self._lock:
            rows = self._db.execute(
                """SELECT s.name,s.qualname,s.start_line,s.end_line,s.start_byte_column,s.end_byte_column
                FROM symbol s JOIN file_map f ON f.path=s.path
                WHERE s.path=? AND f.file_digest=? AND f.artifact_key=? AND f.evidence_visibility='source'
                  AND (?=0 OR f.parse_error IS NULL)""",
                (path, revision, artifact_key, require_parsed),
            ).fetchall()
        return [dict(row) for row in rows]

    def symbols_containing_line(
        self, path: str, line: int, *, limit: int = 33
    ) -> list[dict]:
        if TYPE_CHECKING:
            self = cast("WorkspaceMapStore", self)
        if line < 1:
            raise ValueError("line must be >= 1")
        if limit < 1:
            raise ValueError("limit must be >= 1")
        limit = min(int(limit), 1024)
        self._count_read("symbols_containing_line")
        with self._lock:
            rows = self._db.execute(
                """SELECT s.*, f.evidence_visibility
                FROM symbol s JOIN file_map f ON f.path=s.path
                WHERE s.path=? AND s.start_line<=? AND s.end_line>=?
                  AND f.evidence_visibility!='deny'
                ORDER BY (s.end_line-s.start_line),s.start_line,s.qualname
                LIMIT ?""",
                (path, line, line, limit),
            ).fetchall()
        return [dict(row) for row in rows]

    def symbols_overlapping_lines(
        self, path: str, start_line: int, end_line: int, *, limit: int = 33
    ) -> list[dict]:
        """Bounded direct symbol-range intersection; no call-graph inference."""
        if TYPE_CHECKING:
            self = cast("WorkspaceMapStore", self)
        if (
            type(start_line) is not int
            or type(end_line) is not int
            or not 1 <= start_line <= end_line
            or type(limit) is not int
            or not 1 <= limit <= 1024
        ):
            raise ValueError("invalid indexed symbol overlap bounds")
        self._count_read("symbols_overlapping_lines")
        with self._lock:
            rows = self._db.execute(
                """SELECT s.*,f.evidence_visibility FROM symbol s
                JOIN file_map f ON f.path=s.path
                WHERE s.path=? AND s.start_line<=? AND s.end_line>=?
                  AND f.evidence_visibility='source'
                ORDER BY (s.end_line-s.start_line),s.start_line,s.qualname LIMIT ?""",
                (path, end_line, start_line, limit),
            ).fetchall()
        return [dict(row) for row in rows]

    def symbol_candidates_at_path(
        self, path: str, query: str, *, limit: int = 33
    ) -> list[dict]:
        if TYPE_CHECKING:
            self = cast("WorkspaceMapStore", self)
        self._count_read("symbol_candidates_at_path")
        return self._visible_symbol_occurrences(
            query, path=path, limit=limit, include_short_name=True
        )

    def visible_symbol_candidates(
        self, query: str, *, limit: int = 33, path: str | None = None
    ) -> list[dict]:
        """Look up visible occurrences, including a repeated Python lexical name."""
        if TYPE_CHECKING:
            self = cast("WorkspaceMapStore", self)
        with self._lock:
            inputs = self._reconciliation_inputs
            if inputs is not None and not plain_probe(query, path, limit):
                inputs = None
            key = query, path, limit
            if inputs is not None:
                probe = inputs.probes.get(key)
                if probe is not None:
                    if key in inputs.prefetched:
                        inputs.prefetched.remove(key)
                        self._count_read("visible_symbol_prefetched")
                    else:
                        self._count_read("visible_symbol_candidate_reuse")
                    return [row.copy() for row in probe]
            self._count_read("visible_symbol_candidates")
            self._count_read(
                "visible_symbol_global" if path is None else "visible_symbol_scoped"
            )
            rows = self._visible_symbol_occurrences(
                query, path=path, limit=limit, include_short_name=path is None
            )
            if inputs is not None and not inputs.retain_probe(key, rows):
                self._count_read("visible_symbol_candidate_bypass")
            return rows

    def preload_visible_names(self, names: Iterable[str], limit: int) -> None:
        if TYPE_CHECKING:
            self = cast("WorkspaceMapStore", self)
        with self._lock:
            inputs = self._reconciliation_inputs
            if inputs is not None:
                preload_names(
                    self,
                    inputs,
                    names,
                    limit,
                    (_MAX_CANDIDATE_SEARCHES, _MAX_SYMBOL_ROWS, _MAX_SYMBOL_TEXT_BYTES),
                )

    def visible_owner_candidates(
        self, path: str, owners: Sequence[str]
    ) -> dict[str, list[dict]]:
        """Look up at most eight top-level owners with independent ambiguity rows."""
        if TYPE_CHECKING:
            self = cast("WorkspaceMapStore", self)
        with self._lock:
            return owner_candidates(self, path, owners)

    def _visible_symbol_occurrences(
        self, query: str, *, path: str | None, limit: int, include_short_name: bool
    ) -> list[dict]:
        if TYPE_CHECKING:
            self = cast("WorkspaceMapStore", self)
        with self._lock:
            return read_occurrences(self, query, path, limit, include_short_name)

    def symbol(self, query: str) -> list[dict]:
        if TYPE_CHECKING:
            self = cast("WorkspaceMapStore", self)
        with self._lock:
            rows = self._db.execute(
                """SELECT s.*, f.evidence_visibility FROM symbol s JOIN file_map f ON f.path=s.path
                WHERE s.qualname=? OR s.name=? ORDER BY CASE WHEN s.qualname=? THEN 0 ELSE 1 END, s.path LIMIT 50""",
                (query, query, query),
            ).fetchall()
        return [dict(row) for row in rows]

    def has_symbol(self, query: str) -> bool:
        """Distinguish an inaccessible indexed name from a missing name."""
        if TYPE_CHECKING:
            self = cast("WorkspaceMapStore", self)
        with self._lock:
            return (
                self._db.execute(
                    "SELECT 1 FROM symbol WHERE qualname=? OR name=? LIMIT 1",
                    (query, query),
                ).fetchone()
                is not None
            )

    def edges_from(self, path: str, source: str | None = None) -> list[dict]:
        if TYPE_CHECKING:
            self = cast("WorkspaceMapStore", self)
        with self._lock:
            if source is None:
                rows = self._db.execute(
                    "SELECT * FROM edge WHERE path=? ORDER BY line", (path,)
                ).fetchall()
            else:
                rows = self._db.execute(
                    "SELECT * FROM edge WHERE path=? AND (source=? OR source LIKE ?) ORDER BY line",
                    (path, source, source + ".%"),
                ).fetchall()
        return [dict(row) for row in rows]

    def refs(
        self, target: str, *, limit: int = 100, visible_only: bool = False
    ) -> list[dict]:
        if TYPE_CHECKING:
            self = cast("WorkspaceMapStore", self)
        if limit < 1:
            raise ValueError("limit must be >= 1")
        limit = min(int(limit), 1024)
        short = target.rsplit(".", 1)[-1]
        visibility = "AND f.evidence_visibility!='deny'" if visible_only else ""
        self._count_read("refs")
        with self._lock:
            rows = self._db.execute(
                f"""SELECT e.*, f.evidence_visibility FROM edge e JOIN file_map f ON f.path=e.path
                WHERE e.target_short=? {visibility} ORDER BY e.path,e.line LIMIT ?""",
                (short, limit),
            ).fetchall()
        return [dict(row) for row in rows]

    def refs_many(
        self,
        targets: Iterable[str],
        *,
        limit_per_target: int = 100,
        preferred_paths: Iterable[str] = (),
    ) -> dict[str, list[dict]]:
        """Read bounded reverse-reference prefixes without scanning every same-name edge.

        High-frequency symbols can have tens of thousands of edges.  A windowed
        multi-target query must rank the complete matching set before applying the
        per-target bound.  Resolve each distinct short identity through the ordered
        covering index instead, so SQLite can stop at ``limit_per_target`` while
        preserving the established deterministic ``path,line`` prefix semantics.
        A preferred path set changes ordering only: its references come first,
        then other paths fill the same row limit. No references are filtered
        out of the global observation scope merely for lacking preference.
        """
        if TYPE_CHECKING:
            self = cast("WorkspaceMapStore", self)
        unique_targets = list(
            dict.fromkeys(str(target) for target in targets if target)
        )
        if not unique_targets:
            return {}
        if limit_per_target < 1:
            raise ValueError("limit_per_target must be >= 1")
        limit_per_target = min(int(limit_per_target), MAX_REFERENCE_QUERY_ROWS)
        target_short = {target: target.rsplit(".", 1)[-1] for target in unique_targets}
        unique_shorts = list(dict.fromkeys(target_short.values()))
        preferred = sorted(set(preferred_paths))
        prioritized = (
            self.refs_many_for_paths(
                unique_shorts, preferred, limit_per_target=limit_per_target
            )
            if preferred
            else {}
        )
        self._count_read("refs_many")
        by_short: dict[str, list[dict]] = {}
        with self._lock:
            for short in unique_shorts:
                head = prioritized.get(short, [])
                remaining = limit_per_target - len(head)
                exclusion = (
                    " AND e.path NOT IN (SELECT value FROM json_each(?))"
                    if preferred
                    else ""
                )
                parameters = (
                    (short, json.dumps(preferred), remaining)
                    if preferred
                    else (short, remaining)
                )
                rows = (
                    self._db.execute(
                        f"""SELECT e.*,f.evidence_visibility
                    FROM edge e JOIN file_map f ON f.path=e.path
                    WHERE e.target_short=?{exclusion}
                    ORDER BY e.path,e.line LIMIT ?""",
                        parameters,
                    ).fetchall()
                    if remaining
                    else []
                )
                by_short[short] = [*head, *(dict(row) for row in rows)]
        return {
            target: [dict(row) for row in by_short[target_short[target]]]
            for target in unique_targets
        }

    def refs_matching_target_suffix(
        self, target_short: str, target_suffix: str, *, limit: int = 1024
    ) -> list[dict]:
        """Return bounded same-name refs whose qualified target ends at a known owner.

        This is a candidate read only.  Callers must still resolve import identity
        against the repository before treating a row as direct evidence.
        """
        if TYPE_CHECKING:
            self = cast("WorkspaceMapStore", self)
        if limit < 1:
            raise ValueError("limit must be >= 1")
        short = str(target_short).strip()
        suffix = str(target_suffix).strip(".")
        if not short or not suffix:
            return []
        limit = min(int(limit), MAX_REFERENCE_QUERY_ROWS)
        self._count_read("refs_matching_target_suffix")
        with self._lock:
            rows = self._db.execute(
                """SELECT e.*,f.evidence_visibility
                FROM edge e JOIN file_map f ON f.path=e.path
                WHERE e.target_short=? AND (e.target=? OR e.target LIKE ?)
                ORDER BY e.path,e.line LIMIT ?""",
                (short, suffix, "%" + suffix, limit),
            ).fetchall()
        return [dict(row) for row in rows]

    def refs_many_for_paths(
        self,
        targets: Iterable[str],
        paths: Iterable[str],
        *,
        limit_per_target: int = 100,
    ) -> dict[str, list[dict]]:
        """Read candidate references inside explicit paths before bounding rows.

        Path membership is caller input, not repository-negative or relationship
        authority. Returned same-name rows still require semantic qualification.
        """
        if TYPE_CHECKING:
            self = cast("WorkspaceMapStore", self)
        unique_targets = list(
            dict.fromkeys(str(target) for target in targets if target)
        )
        selected_paths = sorted(set(str(path) for path in paths if path))
        if limit_per_target < 1 or len(selected_paths) > 4096:
            raise ValueError(
                "scoped references require a positive bound and at most 4096 paths"
            )
        if not unique_targets or not selected_paths:
            return {target: [] for target in unique_targets}
        limit = min(int(limit_per_target), MAX_REFERENCE_QUERY_ROWS)
        shorts = {target: target.rsplit(".", 1)[-1] for target in unique_targets}
        by_short: dict[str, list[dict]] = {}
        self._count_read("refs_many_for_paths")
        with self._lock:
            for short in dict.fromkeys(shorts.values()):
                rows = self._db.execute(
                    """SELECT e.*,f.evidence_visibility
                    FROM edge e JOIN file_map f ON f.path=e.path
                    WHERE e.target_short=? AND e.path IN (SELECT value FROM json_each(?))
                    ORDER BY e.path,e.line LIMIT ?""",
                    (short, json.dumps(selected_paths), limit),
                ).fetchall()
                by_short[short] = [dict(row) for row in rows]
        return {
            target: [dict(row) for row in by_short[shorts[target]]]
            for target in unique_targets
        }

    def edges_from_many(
        self, seeds: Iterable[tuple[str, str]], *, limit_per_seed: int = 100
    ) -> dict[tuple[str, str], list[dict]]:
        """Read bounded path+source edge neighborhoods without N+1 or N×row Python scans."""
        if TYPE_CHECKING:
            self = cast("WorkspaceMapStore", self)
        unique = list(
            dict.fromkeys(
                (str(path), str(source)) for path, source in seeds if path and source
            )
        )
        if not unique:
            return {}
        if limit_per_seed < 1:
            raise ValueError("limit_per_seed must be >= 1")
        limit_per_seed = min(int(limit_per_seed), 1024)
        self._count_read("edges_from_many")
        values_sql = ",".join("(?,?,?)" for _ in unique)
        params: list[object] = []
        for path, source in unique:
            params.extend((path, source, source + ".%"))
        params.append(limit_per_seed)
        with self._lock:
            rows = self._db.execute(
                f"""WITH wanted(seed_path,seed_source,seed_prefix) AS (VALUES {values_sql}),
                matched AS (
                  SELECT wanted.seed_path AS query_path,wanted.seed_source AS query_source,e.*,
                         ROW_NUMBER() OVER (
                           PARTITION BY wanted.seed_path,wanted.seed_source ORDER BY e.line,e.target,e.kind
                         ) AS rn
                  FROM wanted JOIN edge e
                    ON e.path=wanted.seed_path
                   AND (e.source=wanted.seed_source OR e.source LIKE wanted.seed_prefix)
                )
                SELECT * FROM matched WHERE rn<=? ORDER BY query_path,query_source,line""",
                tuple(params),
            ).fetchall()
        result: dict[tuple[str, str], list[dict]] = {seed: [] for seed in unique}
        for raw in rows:
            row = dict(raw)
            key = (str(row.pop("query_path")), str(row.pop("query_source")))
            row.pop("rn", None)
            result[key].append(row)
        return result

    def edges_for_paths_many(
        self, paths: Iterable[str], *, limit_per_path: int = 100
    ) -> dict[str, list[dict]]:
        """Read bounded edge neighborhoods for known paths in one SQL read.

        This is the path-level companion to ``edges_from_many`` for callers that
        already know the file identities but do not need source-qualname filtering.
        """
        if TYPE_CHECKING:
            self = cast("WorkspaceMapStore", self)
        unique = list(dict.fromkeys(str(path) for path in paths if path))
        if not unique:
            return {}
        if limit_per_path < 1:
            raise ValueError("limit_per_path must be >= 1")
        limit_per_path = min(int(limit_per_path), 1024)
        self._count_read("edges_for_paths_many")
        values_sql = ",".join("(?)" for _ in unique)
        params: list[object] = [*unique, limit_per_path]
        with self._lock:
            rows = self._db.execute(
                f"""WITH wanted(seed_path) AS (VALUES {values_sql}),
                matched AS (
                  SELECT wanted.seed_path AS query_path,e.*,
                         ROW_NUMBER() OVER (PARTITION BY wanted.seed_path ORDER BY e.line,e.target,e.kind) AS rn
                  FROM wanted JOIN edge e ON e.path=wanted.seed_path
                )
                SELECT * FROM matched WHERE rn<=? ORDER BY query_path,line,target,kind""",
                tuple(params),
            ).fetchall()
        result: dict[str, list[dict]] = {path: [] for path in unique}
        for raw in rows:
            row = dict(raw)
            path = str(row.pop("query_path"))
            row.pop("rn", None)
            result[path].append(row)
        return result

    def search_candidates(self, query: str, limit: int = 200) -> list[dict]:
        if TYPE_CHECKING:
            self = cast("WorkspaceMapStore", self)
        q = f"%{query.lower()}%"
        with self._lock:
            symbols = self._db.execute(
                """SELECT s.*, f.evidence_visibility FROM symbol s JOIN file_map f ON f.path=s.path
                WHERE lower(s.name) LIKE ? OR lower(s.qualname) LIKE ? OR lower(s.signature) LIKE ? OR lower(s.path) LIKE ?
                ORDER BY s.path,s.start_line,s.qualname
                LIMIT ?""",
                (q, q, q, q, limit),
            ).fetchall()
            files = self._db.execute(
                """SELECT path,language,evidence_visibility,full_tokens,outline FROM file_map
                WHERE lower(path) LIKE ? ORDER BY path LIMIT ?""",
                (q, limit),
            ).fetchall()
        out = [{"row_type": "symbol", **dict(row)} for row in symbols]
        out.extend({"row_type": "file", **dict(row)} for row in files)
        return out

    def exact_symbol_candidates(self, terms: list[str], limit: int = 500) -> list[dict]:
        if TYPE_CHECKING:
            self = cast("WorkspaceMapStore", self)
        unique = sorted({term.lower() for term in terms if term})
        if not unique:
            return []
        self._count_read("exact_symbol_candidates")
        placeholders = ",".join("?" for _ in unique)
        # Probe each expression index directly. IN collapses a row matching
        # both spellings before ordering and limiting the joined evidence.
        with self._lock:
            rows = self._db.execute(
                f"""SELECT s.*, f.evidence_visibility FROM symbol s JOIN file_map f ON f.path=s.path
                WHERE s.rowid IN (
                    SELECT rowid FROM symbol WHERE {_SYMBOL_LOWER}(name) IN ({placeholders})
                    UNION ALL
                    SELECT rowid FROM symbol WHERE {_SYMBOL_LOWER}(qualname) IN ({placeholders})
                )
                ORDER BY s.path,s.start_line LIMIT ?""",
                (*unique, *unique, limit),
            ).fetchall()
        return [{"row_type": "symbol", **dict(row)} for row in rows]

    def lexical_document_frequencies(
        self, tokens: list[str]
    ) -> tuple[int, dict[str, int]]:
        if TYPE_CHECKING:
            self = cast("WorkspaceMapStore", self)
        unique = sorted({token.lower() for token in tokens if token})
        self._count_read("lexical_document_frequencies")
        with self._lock:
            total = int(self._db.execute("SELECT COUNT(*) FROM file_map").fetchone()[0])
            if not unique:
                return total, {}
            placeholders = ",".join("?" for _ in unique)
            rows = self._db.execute(
                f"""SELECT token,COUNT(DISTINCT path) AS documents FROM lexical
                WHERE token IN ({placeholders}) GROUP BY token""",
                tuple(unique),
            ).fetchall()
        return total, {str(row["token"]): int(row["documents"]) for row in rows}

    def lexical_file_candidates(
        self, tokens: list[str], limit: int = 100, *, paths: Iterable[str] | None = None
    ) -> list[dict]:
        if TYPE_CHECKING:
            self = cast("WorkspaceMapStore", self)
        unique = sorted({token.lower() for token in tokens if token})
        if not unique:
            return []
        self._count_read("lexical_file_candidates")
        placeholders = ",".join("?" for _ in unique)
        scope = "" if paths is None else " AND path IN (SELECT value FROM json_each(?))"
        parameters = [*unique]
        if paths is not None:
            parameters.append(json.dumps(sorted(set(paths))))
        with self._lock:
            rows = self._db.execute(
                f"""WITH matched AS (
                    SELECT token,path FROM lexical
                    WHERE token IN ({placeholders}){scope}
                    GROUP BY token,path
                ), ranked AS (
                    SELECT path,COUNT(*) AS matches FROM matched
                    GROUP BY path
                    ORDER BY matches DESC,path
                    LIMIT ?
                )
                SELECT ranked.path,f.language,f.evidence_visibility,f.full_tokens,f.outline,ranked.matches
                FROM ranked JOIN file_map f ON f.path=ranked.path
                ORDER BY ranked.matches DESC,ranked.path""",
                (*parameters, limit),
            ).fetchall()
        return [dict(row) for row in rows]

    def symbols_for_paths(self, paths: list[str], limit: int = 5000) -> list[dict]:
        if TYPE_CHECKING:
            self = cast("WorkspaceMapStore", self)
        unique = sorted({path for path in paths if path})
        if not unique:
            return []
        self._count_read("symbols_for_paths")
        placeholders = ",".join("?" for _ in unique)
        with self._lock:
            rows = self._db.execute(
                f"""SELECT s.*, f.evidence_visibility FROM symbol s JOIN file_map f ON f.path=s.path
                WHERE s.path IN ({placeholders}) ORDER BY s.path,s.start_line LIMIT ?""",
                (*unique, limit),
            ).fetchall()
        return [{"row_type": "symbol", **dict(row)} for row in rows]

    def symbols_for_paths_complete(self, paths: Iterable[str]) -> list[dict]:
        """Return the complete symbol rows for a bounded, already-known path set.

        Decision-session preloading must never publish a globally truncated
        multi-path query as if each path cache were complete.  Callers are
        expected to pass a small candidate path set that has already been
        bounded by repository retrieval/action logic.
        """
        if TYPE_CHECKING:
            self = cast("WorkspaceMapStore", self)
        unique = sorted({str(path) for path in paths if path})
        if not unique:
            return []
        with self._lock:
            # Never reuse, or populate from, an uncommitted transaction.
            if self._db.in_transaction:
                return self._read_symbol_rows(unique)
            with self.read_snapshot():
                return self._published_symbol_rows(unique)

    def _published_symbol_rows(self, paths: list[str]) -> list[dict]:
        """Bind cached and newly decoded paths to the same SQLite snapshot."""
        if TYPE_CHECKING:
            self = cast("WorkspaceMapStore", self)
        # Generation is the repository boundary. Same-connection writes and
        # external commits also invalidate decoding, even without a generation bump.
        stamp = (
            self.generation(),
            self._db.total_changes,
            int(self._db.execute("PRAGMA data_version").fetchone()[0]),
        )
        if self._decoded_symbols is None or self._decoded_symbols.stamp != stamp:
            self._decoded_symbols = _DecodedSymbols(stamp)
        decoded = self._decoded_symbols
        # Hold references to this read's hits before eviction can occur.
        groups: dict[str, list[dict]] = {}
        missing: list[str] = []
        for path in paths:
            cached = decoded.get(path)
            if cached is None:
                missing.append(path)
                groups[path] = []
            else:
                groups[path] = cached
        if missing:
            for row in self._read_symbol_rows(missing):
                groups[row["path"]].append(row)
            for path in missing:
                decoded.retain(path, groups[path])
        return [row.copy() for path in paths for row in groups[path]]

    def _read_symbol_rows(self, paths: list[str]) -> list[dict]:
        if TYPE_CHECKING:
            self = cast("WorkspaceMapStore", self)
        self._count_read("symbols_for_paths_complete")
        placeholders = ",".join("?" for _ in paths)
        cursor = self._db.execute(
            f"""SELECT 'symbol' AS row_type, s.*, f.evidence_visibility FROM symbol s JOIN file_map f ON f.path=s.path
            WHERE s.path IN ({placeholders}) ORDER BY s.path,s.start_line""",
            tuple(paths),
        )
        columns = tuple(field[0] for field in cursor.description)
        cursor.row_factory = None
        return [dict(zip(columns, row, strict=True)) for row in cursor]

    def symbols_for_paths_many(
        self,
        paths: Iterable[str],
        *,
        limit_per_path: int = 64,
    ) -> dict[str, list[dict]]:
        """Read a bounded symbol prefix for each already-known path in one query.

        Unlike ``symbols_for_paths`` this preserves an independent bound per
        path, so a symbol-dense file cannot starve later paths. It is intended
        for callers that previously performed ``symbols_for_path(path)[:N]`` in
        a loop and therefore has exact row-at-a-time replacement semantics.
        """
        if TYPE_CHECKING:
            self = cast("WorkspaceMapStore", self)
        unique = list(dict.fromkeys(str(path) for path in paths if path))
        if not unique:
            return {}
        if limit_per_path < 1:
            raise ValueError("limit_per_path must be >= 1")
        limit_per_path = min(int(limit_per_path), 1024)
        values_sql = ",".join("(?)" for _ in unique)
        self._count_read("symbols_for_paths_many")
        with self._lock:
            rows = self._db.execute(
                f"""WITH wanted(path) AS (VALUES {values_sql}),
                ranked AS (
                  SELECT s.*,ROW_NUMBER() OVER (
                    PARTITION BY s.path ORDER BY s.start_line
                  ) AS rn
                  FROM wanted JOIN symbol s ON s.path=wanted.path
                )
                SELECT * FROM ranked WHERE rn<=? ORDER BY path,start_line""",
                (*unique, limit_per_path),
            ).fetchall()
        result: dict[str, list[dict]] = {path: [] for path in unique}
        for raw in rows:
            row = dict(raw)
            row.pop("rn", None)
            result[str(row["path"])].append(row)
        return result

    def path_candidates(self, terms: list[str], limit: int = 100) -> list[dict]:
        if TYPE_CHECKING:
            self = cast("WorkspaceMapStore", self)
        unique = sorted({term.lower() for term in terms if len(term) >= 2})
        if not unique:
            return []
        clauses = " OR ".join("lower(path) LIKE ?" for _ in unique)
        params = tuple(f"%{term}%" for term in unique)
        with self._lock:
            rows = self._db.execute(
                f"""SELECT path,language,evidence_visibility,full_tokens,outline FROM file_map
                WHERE {clauses} ORDER BY path LIMIT ?""",
                (*params, limit),
            ).fetchall()
        return [{"row_type": "file", **dict(row)} for row in rows]

    def all_symbols(self, limit: int = 100000) -> list[dict]:
        if TYPE_CHECKING:
            self = cast("WorkspaceMapStore", self)
        with self._lock:
            rows = self._db.execute(
                """SELECT s.*, f.evidence_visibility FROM symbol s JOIN file_map f ON f.path=s.path
                ORDER BY s.path,s.start_line LIMIT ?""",
                (limit,),
            ).fetchall()
        return [dict(row) for row in rows]

    def navigation_scope_counts(
        self, prefix: str, *, paths: Sequence[str] = ()
    ) -> list[dict]:
        """Aggregate source-visible index facts without disclosing member paths.

        Unlike target selection, coverage includes recorded parse failures and
        files with no declarations. These counts describe the indexed scope;
        they do not prove filesystem discovery or semantic completeness.
        """
        if TYPE_CHECKING:
            self = cast("WorkspaceMapStore", self)
        self._count_read("navigation_scope_counts")
        scope, params = _navigation_file_scope(prefix, paths)
        # Count each relationship independently in the same SQLite snapshot.
        # The symbol primary key and partial path indexes let each file probe
        # only its own rows, without materializing grouped tables or joining
        # symbols to edges. A file with neither still contributes to coverage.
        with self._lock:
            rows = self._db.execute(
                f"""SELECT f.language,COUNT(*) AS indexed_files,
                     SUM(f.parse_error IS NULL) AS files_without_parse_error,
                     SUM(CASE WHEN f.parse_error IS NULL AND f.language!='python'
                              AND NOT {_NAVIGATION_DECLARATION}
                              THEN 1 ELSE 0 END) AS no_declaration_files,
                     SUM(f.parse_error IS 'native-syntax-node-bound') AS node_bound_files,
                     SUM(f.parse_error IS 'native-syntax-parse-failed') AS syntax_failed_files,
                     SUM(f.parse_error IS 'native-syntax-provider-changed') AS provider_changed_files,
                     SUM(CASE WHEN f.parse_error='native-syntax-unavailable'
                              THEN 1 ELSE 0 END) AS syntax_unavailable_files,
                     SUM(f.parse_error IS NOT NULL
                         AND f.parse_error!='native-syntax-unavailable') AS parse_error_files,
                     SUM((SELECT COUNT(*) FROM symbol s WHERE s.path=f.path)) AS indexed_symbols,
                     SUM((SELECT COUNT(*) FROM symbol s WHERE s.path=f.path
                          AND s.kind IN ('function','method'))) AS indexed_callables,
                     SUM((SELECT COUNT(*) FROM edge e WHERE e.path=f.path
                          AND e.kind='call')) AS indexed_call_edges,
                     SUM((SELECT COUNT(*) FROM edge e WHERE e.path=f.path
                          AND e.kind='import')) AS indexed_import_edges
                   FROM ({scope}) f
                   GROUP BY f.language ORDER BY f.language""",
                params,
            ).fetchall()
        return [dict(row) for row in rows]

    def python_occurrence_counts(
        self, prefix: str, *, kind: str, value: str
    ) -> tuple[int, int, int]:
        """Count scoped Python members, parse errors and exact indexed matches."""
        if TYPE_CHECKING:
            self = cast("WorkspaceMapStore", self)
        scope, params = _navigation_file_scope(prefix)
        matches = {
            "definition": "SELECT COUNT(*) FROM symbol s WHERE s.path=f.path AND s.name=:value",
            "import": "SELECT COUNT(*) FROM edge e WHERE e.path=f.path AND e.kind='import' AND e.target=:value",
        }[kind]
        with self._lock:
            row = self._db.execute(
                f"""SELECT COUNT(*), SUM(f.parse_error IS NOT NULL),
                       SUM(CASE WHEN f.parse_error IS NULL THEN ({matches}) ELSE 0 END)
                    FROM ({scope}) f WHERE f.language='python'""",
                {**params, "value": value},
            ).fetchone()
        return int(row[0]), int(row[1] or 0), int(row[2] or 0)

    def python_test_candidates(self, prefix: str) -> list[str]:
        """Unprojected source-visible Python paths for test role qualification."""
        if TYPE_CHECKING:
            self = cast("WorkspaceMapStore", self)
        scope, params = _navigation_file_scope(prefix)
        with self._lock:
            rows = self._db.execute(
                f"""SELECT path FROM ({scope}) f
                    WHERE f.language='python' AND f.parse_error IS NULL
                      AND (path GLOB 'test_*.py' OR path GLOB '*/test_*.py')
                    ORDER BY path""",
                params,
            ).fetchall()
        return [str(row[0]) for row in rows]

    def navigation_files(self, prefix: str, *, limit: int) -> list[str]:
        """Read a deterministic prefix of visible parsed files for overlap evidence."""
        if TYPE_CHECKING:
            self = cast("WorkspaceMapStore", self)
        scope, params = _navigation_file_scope(prefix)
        with self._lock:
            rows = self._db.execute(
                f"""SELECT path FROM ({scope}) f
                   WHERE f.parse_error IS NULL
                     AND (f.language='python' OR {_NAVIGATION_DECLARATION})
                   ORDER BY path LIMIT :bound""",
                {**params, "bound": limit},
            ).fetchall()
        return [str(row[0]) for row in rows]

    def navigation_targets(
        self, prefix: str, *, limit: int
    ) -> tuple[int, list[tuple[str, str]]]:
        """Count eligible indexed callables and return the largest spans in scope."""
        if TYPE_CHECKING:
            self = cast("WorkspaceMapStore", self)
        if type(limit) is not int or limit < 1:
            raise ValueError("limit must be >= 1")
        # Probe the symbol index for the exact path and its disjoint descendant
        # range. Files without symbols need no lookup, even at repository root.
        paths = "SELECT DISTINCT path FROM symbol"
        scope = (
            f"{paths} WHERE path=:prefix UNION ALL "
            f"{paths} WHERE path>=:lower AND path<:upper"
            if prefix
            else paths
        )
        # CROSS JOIN keeps file qualification outside the per-symbol loop.
        # All eligibility rules still precede both the count and the limit.
        self._count_read("navigation_targets")
        with self._lock:
            rows = self._db.execute(
                f"""SELECT s.path,s.qualname,COUNT(*) OVER () AS eligible
                FROM file_map f CROSS JOIN symbol s ON s.path=f.path
                WHERE f.path IN ({scope})
                  AND f.evidence_visibility='source' AND f.parse_error IS NULL
                  AND f.path!='' AND f.path=hashmarks_strip(f.path)
                  AND instr(f.path,'::')=0 AND instr(f.path,:backslash)=0
                  AND s.kind IN ('function','method')
                  AND s.start_line>=1 AND s.end_line>=s.start_line
                  AND s.qualname!='' AND s.qualname=hashmarks_strip(s.qualname)
                ORDER BY (s.end_line-s.start_line) DESC,s.path,s.start_line,s.qualname
                LIMIT :bound""",
                {
                    "prefix": prefix,
                    "lower": prefix + "/",
                    "upper": prefix + "0",
                    "backslash": "\\",
                    "bound": limit,
                },
            ).fetchall()
        return (int(rows[0]["eligible"]) if rows else 0), [
            (str(row["path"]), str(row["qualname"])) for row in rows
        ]

    def lexical_declaration_candidates(
        self,
        pairs: Sequence[tuple[str, str]],
        terms: Sequence[str],
        *,
        limit: int = 32,
    ) -> list[dict[str, object]]:
        """Observe query-token conjunctions inside source-visible callable spans.

        The closest indexed callable contains the matched line. This is lexical
        containment, not runtime ownership, invocation, or repository absence.
        """
        if TYPE_CHECKING:
            self = cast("WorkspaceMapStore", self)
        if type(limit) is not int or not 1 <= limit <= 32:
            raise ValueError("lexical declaration limit must be between 1 and 32")
        if len(pairs) > 32 or len(terms) > 32 or any(a == b for a, b in pairs):
            raise ValueError("lexical lookup requires bounded distinct token pairs")
        if not pairs or not terms:
            return []
        self._count_read("lexical_declaration_candidates")
        with self._lock:
            rows = self._db.execute(
                """WITH pair_tokens AS (
                    SELECT p.key pair_index,t.value token
                    FROM json_each(?) p,json_each(p.value) t
                ), matches AS (
                    SELECT p.pair_index,l.path,l.line
                    FROM pair_tokens p JOIN lexical l ON l.token=p.token
                    JOIN file_map f ON f.path=l.path
                    WHERE f.evidence_visibility='source'
                    GROUP BY p.pair_index,l.path,l.line
                    HAVING COUNT(DISTINCT l.token)=2
                ), enclosing AS (
                    SELECT m.*,s.qualname,s.start_line,s.end_line,
                        ROW_NUMBER() OVER (
                            PARTITION BY m.pair_index,m.path,m.line
                            ORDER BY s.end_line-s.start_line,s.qualname
                        ) closest
                    FROM matches m JOIN symbol s ON s.path=m.path
                    AND m.line BETWEEN s.start_line AND s.end_line
                    WHERE s.kind IN ('function','method')
                ), alternatives AS (
                    SELECT *,ROW_NUMBER() OVER (
                        PARTITION BY path,qualname,start_line,end_line
                        ORDER BY pair_index,line
                    ) first_site
                    FROM enclosing WHERE closest=1 AND line>start_line
                ), selected AS (
                    SELECT * FROM alternatives WHERE first_site=1
                    ORDER BY pair_index,path,line LIMIT ?
                )
                SELECT s.*,f.file_digest,f.evidence_visibility,
                    a.line match_line,a.pair_index,
                    json_group_array(DISTINCT l.token) matched_terms
                FROM selected a JOIN symbol s ON s.path=a.path
                    AND s.qualname=a.qualname AND s.start_line=a.start_line
                    AND s.end_line=a.end_line
                JOIN file_map f ON f.path=s.path
                JOIN lexical l ON l.path=s.path
                    AND l.line BETWEEN s.start_line AND s.end_line
                WHERE l.token IN (SELECT value FROM json_each(?))
                GROUP BY s.path,s.qualname,s.start_line,s.end_line
                ORDER BY a.pair_index,s.path,a.line""",
                (json.dumps(pairs), limit, json.dumps(tuple(terms))),
            ).fetchall()
        result: list[dict[str, object]] = []
        for row in rows:
            value = dict(row)
            matched: object = json.loads(value["matched_terms"])
            if not isinstance(matched, list) or not all(
                isinstance(term, str) for term in matched
            ):
                raise ValueError("indexed lexical terms must be strings")
            value["matched_terms"] = matched
            result.append(value)
        return result

    def declaration_context_candidates(
        self,
        groups: Sequence[Sequence[str]],
        paths: Sequence[str],
        *,
        limit: int = 32,
    ) -> list[dict[str, object]]:
        """Find bounded callable hints whose declared context adds query terms.

        Substring prefixes are a coarse SQL prefilter only. The retrieval owner
        qualifies identifier parts before using a row; this is not resolution or
        an exhaustive declaration/absence observation.
        """
        if TYPE_CHECKING:
            self = cast("WorkspaceMapStore", self)
        if type(limit) is not int or not 1 <= limit <= 32:
            raise ValueError("declaration context limit must be between 1 and 32")
        if len(groups) > 32 or any(len(group) > 32 for group in groups):
            raise ValueError("declaration context requires bounded query groups")
        if len(paths) > 64:
            raise ValueError("declaration context requires at most 64 paths")
        if not groups or not paths:
            return []
        prefixes = [
            sorted({term.lower()[:5] for term in group if term}) for group in groups
        ]
        self._count_read("declaration_context_candidates")
        with self._lock:
            rows = self._db.execute(
                """WITH query_terms AS (
                    SELECT g.key group_index,t.value token
                    FROM json_each(?) g,json_each(g.value) t
                )
                SELECT s.*,f.evidence_visibility,
                    COUNT(DISTINCT q.group_index) context_matches,
                    COUNT(DISTINCT CASE WHEN instr(lower(s.name),q.token)>0
                        THEN q.group_index END) own_matches
                FROM symbol s JOIN file_map f ON f.path=s.path
                JOIN query_terms q ON instr(
                    lower(s.qualname || ' ' || s.signature),q.token)>0
                WHERE s.path IN (SELECT value FROM json_each(?))
                    AND s.kind IN ('function','method')
                    AND f.evidence_visibility IN ('source','outline')
                GROUP BY s.path,s.qualname,s.start_line,s.end_line
                HAVING context_matches>=2 AND context_matches>own_matches
                ORDER BY own_matches DESC,context_matches DESC,s.path,s.start_line,s.qualname
                LIMIT ?""",
                (json.dumps(prefixes), json.dumps(list(paths)), limit),
            ).fetchall()
        return [dict(row) for row in rows]

    def lexical_candidates(
        self, tokens: list[str], limit: int = 500, *, source_only: bool = False
    ) -> list[dict]:
        if TYPE_CHECKING:
            self = cast("WorkspaceMapStore", self)
        unique = sorted({token.lower() for token in tokens if token})
        if not unique:
            return []
        placeholders = ",".join("?" for _ in unique)
        visibility = "AND f.evidence_visibility='source'" if source_only else ""
        with self._lock:
            rows = self._db.execute(
                f"""SELECT l.path,l.line,f.evidence_visibility,COUNT(DISTINCT l.token) matches
                FROM lexical l JOIN file_map f ON f.path=l.path
                WHERE l.token IN ({placeholders}) {visibility}
                GROUP BY l.path,l.line
                HAVING matches=?
                ORDER BY l.path,l.line
                LIMIT ?""",
                (*unique, len(unique), limit),
            ).fetchall()
        return [dict(row) for row in rows]

    def has_python_import_root(self, root: str) -> bool:
        """Include namespace descendants and hidden files without exposing paths."""
        if TYPE_CHECKING:
            self = cast("WorkspaceMapStore", self)
        self._count_read("has_python_import_root")
        with self._lock:
            row = self._db.execute(
                """SELECT 1 FROM file_map WHERE language='python'
                   AND substr(module_name,1,instr(module_name||'.','.')-1)=?
                   LIMIT 1""",
                (root,),
            ).fetchone()
        return row is not None

    def module_paths(self, module: str) -> list[str]:
        if TYPE_CHECKING:
            self = cast("WorkspaceMapStore", self)
        candidate = module.strip(".")
        self._count_read("module_paths")
        with self._lock:
            rows = self._db.execute(
                "SELECT path FROM file_map WHERE module_name=? ORDER BY path LIMIT 20",
                (candidate,),
            ).fetchall()
        return [str(row[0]) for row in rows]

    def visible_module_paths(self, module: str, *, limit: int = 21) -> list[str]:
        if TYPE_CHECKING:
            self = cast("WorkspaceMapStore", self)
        candidate = module.strip(".")
        if limit < 1:
            raise ValueError("limit must be >= 1")
        limit = min(int(limit), 1024)
        self._count_read("visible_module_paths")
        with self._lock:
            rows = self._db.execute(
                """SELECT path FROM file_map
                WHERE module_name=? AND evidence_visibility!='deny'
                ORDER BY path LIMIT ?""",
                (candidate, limit),
            ).fetchall()
        return [str(row[0]) for row in rows]

    def module_paths_many(self, modules: Iterable[str]) -> dict[str, list[str]]:
        """Resolve many exact module identities in one indexed read.

        Results preserve ``module_paths`` ordering and its per-module 20-path
        bound.  The caller supplies already-known module identities; this is a
        bulk primary-key-style lookup, not broader repository discovery.
        """
        if TYPE_CHECKING:
            self = cast("WorkspaceMapStore", self)
        unique = sorted(
            {str(module).strip(".") for module in modules if str(module).strip(".")}
        )
        if not unique:
            return {}
        self._count_read("module_paths_many")
        with self._lock:
            rows = self._db.execute(
                """SELECT module_name,path FROM file_map
                   WHERE module_name IN (SELECT value FROM json_each(?))
                   ORDER BY module_name,path""",
                (json.dumps(unique),),
            ).fetchall()
        grouped: dict[str, list[str]] = {module: [] for module in unique}
        for row in rows:
            module = str(row[0])
            bucket = grouped.setdefault(module, [])
            if len(bucket) < 20:
                bucket.append(str(row[1]))
        return grouped

    def symbols_named(
        self, name: str, limit: int = 20, *, visible_only: bool = False
    ) -> list[dict]:
        if TYPE_CHECKING:
            self = cast("WorkspaceMapStore", self)
        visibility = "AND f.evidence_visibility!='deny'" if visible_only else ""
        with self._lock:
            rows = self._db.execute(
                f"""SELECT s.*, f.evidence_visibility FROM symbol s JOIN file_map f ON f.path=s.path
                WHERE s.name=? {visibility} ORDER BY s.path,s.start_line LIMIT ?""",
                (name, limit),
            ).fetchall()
        return [dict(row) for row in rows]

    def base_snapshot_files(self) -> dict[str, dict[str, str]]:
        """Read the base projection together, without materializing file outlines."""
        if TYPE_CHECKING:
            self = cast("WorkspaceMapStore", self)
        with self._lock:
            rows = self._db.execute(
                "SELECT path,file_digest,artifact_key,language,evidence_visibility FROM file_map"
            )
            return {
                path: {
                    "file_digest": digest,
                    "artifact_key": key,
                    "language": language,
                    "evidence_visibility": visibility,
                }
                for path, digest, key, language, visibility in rows
            }

    def all_file_rows(self) -> list[dict]:
        if TYPE_CHECKING:
            self = cast("WorkspaceMapStore", self)
        with self._lock:
            rows = self._db.execute(
                "SELECT path,language,module_name,evidence_visibility,file_digest FROM file_map ORDER BY path"
            ).fetchall()
        return [dict(row) for row in rows]

    def repository_instruction_file_rows(self) -> list[dict]:
        """Return only mechanically scoped repository authority surfaces."""
        if TYPE_CHECKING:
            self = cast("WorkspaceMapStore", self)
        with self._lock:
            rows = self._db.execute(
                """SELECT path,language,module_name,evidence_visibility,file_digest FROM file_map
                   WHERE path='AGENTS.md' OR path='AGENTS.override.md'
                      OR path LIKE '%/AGENTS.md' OR path LIKE '%/AGENTS.override.md'
                   ORDER BY path"""
            ).fetchall()
        return [dict(row) for row in rows]

    def has_script_relative_imports(self) -> bool:
        """Whether admitted script edges can extend a Python-only frontier."""
        if TYPE_CHECKING:
            self = cast("WorkspaceMapStore", self)
        self._count_read("has_script_relative_imports")
        with self._lock:
            return (
                self._db.execute(
                    """SELECT 1 FROM edge e JOIN file_map f ON f.path=e.path
                       WHERE e.kind='import' AND e.target>='.' AND e.target<'/'
                         AND f.language IN ('javascript','typescript')
                         AND f.evidence_visibility!='deny'
                       LIMIT 1"""
                ).fetchone()
                is not None
            )

    def python_import_candidates_for_modules(
        self, modules: Iterable[str]
    ) -> dict[str, list[dict]]:
        """Return indexed Python import rows that may resolve through modules.

        This is a reverse-lookup primitive for bounded impact traversal.  It
        deliberately returns candidates rather than claiming resolution: the
        caller still applies the existing longest-module-prefix rule.
        """
        if TYPE_CHECKING:
            self = cast("WorkspaceMapStore", self)
        unique = sorted(
            {str(module).strip(".") for module in modules if str(module).strip(".")}
        )
        if not unique:
            return {}
        self._count_read("python_import_candidates_for_modules")
        sql = """SELECT m.value,e.path,e.target,e.line FROM json_each(?) m
                 JOIN edge e ON e.target=m.value
                     OR (e.target>=m.value||'.' AND e.target<m.value||'/')
                 JOIN file_map f ON f.path=e.path
                 WHERE e.kind='import' AND f.language='python'
                 ORDER BY e.path,e.line,e.target"""
        with self._lock:
            rows = self._db.execute(sql, (json.dumps(unique),)).fetchall()
        out: dict[str, list[dict]] = {module: [] for module in unique}
        for module, path, target, line in rows:
            out[module].append({"path": path, "target": target, "line": line})
        return out

    def relative_python_imports(self, packages: set[str]) -> list[dict]:
        """Fetch authored relative imports in the newly visited top-level packages."""
        if TYPE_CHECKING:
            self = cast("WorkspaceMapStore", self)
        self._count_read("relative_python_imports")
        with self._lock:
            rows = self._db.execute(
                """SELECT DISTINCT e.path,e.target,f.module_name
                   FROM (SELECT 1 FROM edge WHERE kind='import'
                         AND target>='.' AND target<'/' LIMIT 1) AS has_relative
                   CROSS JOIN file_map f JOIN edge e ON e.path=f.path
                   WHERE e.kind='import' AND e.target>='.' AND e.target<'/'
                     AND f.language='python'
                     AND substr(f.module_name,1,instr(f.module_name||'.','.')-1)
                         IN (SELECT value FROM json_each(?))""",
                (json.dumps(sorted(packages)),),
            ).fetchall()
        return [dict(row) for row in rows]

    def all_edges(self, kind: str | None = None) -> list[dict]:
        if TYPE_CHECKING:
            self = cast("WorkspaceMapStore", self)
        with self._lock:
            if kind is None:
                rows = self._db.execute(
                    "SELECT * FROM edge ORDER BY path,line"
                ).fetchall()
            else:
                rows = self._db.execute(
                    "SELECT * FROM edge WHERE kind=? ORDER BY path,line",
                    (kind,),
                ).fetchall()
        return [dict(row) for row in rows]

    def top_import_targets(self, limit: int = 12) -> list[tuple[str, int]]:
        if TYPE_CHECKING:
            self = cast("WorkspaceMapStore", self)
        with self._lock:
            rows = self._db.execute(
                """SELECT e.target,COUNT(*) n FROM edge e INDEXED BY edge_import_path_idx JOIN file_map f ON f.path=e.path
                   WHERE e.kind='import' AND f.evidence_visibility='source'
                   GROUP BY e.target ORDER BY n DESC,e.target LIMIT ?""",
                (limit,),
            ).fetchall()
        return [(str(row[0]), int(row[1])) for row in rows]

    def file_digests(self) -> list[tuple[str, str]]:
        if TYPE_CHECKING:
            self = cast("WorkspaceMapStore", self)
        with self._lock:
            rows = self._db.execute(
                "SELECT path,file_digest FROM file_map ORDER BY path"
            ).fetchall()
        return [(str(row[0]), str(row[1])) for row in rows]

    def symbol_at(self, path: str, qualname: str) -> dict | None:
        if TYPE_CHECKING:
            self = cast("WorkspaceMapStore", self)
        with self._lock:
            row = self._db.execute(
                """SELECT s.*, f.evidence_visibility FROM symbol s JOIN file_map f ON f.path=s.path
                WHERE s.path=? AND s.qualname=?""",
                (path, qualname),
            ).fetchone()
        return None if row is None else dict(row)
