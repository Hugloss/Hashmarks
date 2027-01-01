"""Bounded request-local reverse caller nominations over the existing edge index."""

from __future__ import annotations

from collections import deque
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .import_resolution import RepositoryImports

_TAIL_MAX = 8
_TAIL_MIN_BUDGET = 16


def _identity(row: Mapping[str, object]) -> tuple[object, ...]:
    return tuple(row.get(key) for key in ("path", "source", "kind", "target", "line"))


def _merge_rows(*groups: Sequence[dict[str, object]]) -> list[dict[str, object]]:
    unique: dict[tuple[object, ...], dict[str, object]] = {}
    for group in groups:
        for row in group:
            unique.setdefault(_identity(row), row)
    return list(unique.values())


@dataclass
class CallReferenceSearch:
    """Bounded reverse nomination; a targeted tail changes ordering, not authority."""

    resolver: RepositoryImports
    target: tuple[str, str]
    remaining: int
    frontier: deque[tuple[str, int]]
    visited: set[str] = field(default_factory=set)
    rows: list[dict[str, object]] = field(default_factory=list)
    reasons: set[str] = field(default_factory=set)
    alias_paths: dict[str, set[str]] = field(default_factory=dict)
    reexports: list[tuple[str, str]] | None = None
    deferred: tuple[str, int, list[dict[str, object]], set[str]] | None = None

    def _aliases(
        self, path: str, name: str, local: bool, depth: int, *, prefer_path: bool
    ) -> None:
        aliases, reasons = self.resolver._python_reverse_import_aliases(
            path, name, self.target, include_local=local
        )
        self.reasons.update(reasons)
        # A later hop can import a renamed export in a file containing no
        # occurrence of the original spelling. Reuse its qualified path even
        # when this alias has already been visited in another file.
        if self.reexports is not None and 0 < depth < 8:
            self.reexports.extend((path, alias) for alias in aliases)
        for alias in aliases:
            if alias in self.visited:
                continue
            if depth >= 8:
                self.reasons.add("alias-depth-limit")
            else:
                if prefer_path:
                    self.alias_paths.setdefault(alias, set()).add(path)
                self.frontier.append((alias, depth + 1))

    def _suffix_nominations(
        self, name: str, suffix: str, bound: int, *, relative_only: bool
    ) -> list[dict[str, object]]:
        raw = self.resolver.store.refs_matching_target_suffix(
            name,
            suffix,
            limit=bound + 1,
            scope="relative" if relative_only else "exact",
        )
        if len(raw) > bound:
            self.reasons.add("targeted-caller-seed-limit")
        return [
            row
            for row in raw[:bound]
            if row["path"] != self.target[0]
            and row["evidence_visibility"] == "source"
            and row["kind"] in {"call", "import"}
            and (row["target"] == suffix or str(row["target"]).endswith("." + suffix))
            and (not relative_only or str(row["target"]).startswith("."))
        ]

    def _targeted_rows(self, name: str) -> list[dict[str, object]]:
        """Nominate a small qualified-spelling tail only after global truncation."""
        path, qualname = self.target
        if (
            not path.endswith(".py")
            or name != qualname
            or self.remaining < _TAIL_MIN_BUDGET
        ):
            return []
        module = self.resolver.module_for_path(path)
        if not module:
            return []
        bound = min(_TAIL_MAX, self.remaining // 4)
        nominations = self._suffix_nominations(
            name, f"{module}.{name}", bound, relative_only=False
        )
        # Relative source spellings may omit package components. Nominate
        # only literal relative suffixes with the unused small seed budget;
        # the existing import/forward binding owners still qualify identity.
        if "." in module and len(nominations) < bound:
            leaf = module.rsplit(".", 1)[-1]
            nominations = _merge_rows(
                nominations,
                self._suffix_nominations(
                    name, f"{leaf}.{name}", bound - len(nominations), relative_only=True
                ),
            )
        if not nominations:
            return []
        seeds = nominations[: max(1, bound // 2)]
        if len(seeds) < len(nominations):
            self.reasons.add("targeted-caller-seed-limit")
        paths = {str(row["path"]) for row in seeds}
        scoped = self.resolver.store.refs_many_for_paths(
            [name], paths, limit_per_target=bound + 1
        )[name]
        if len(scoped) > bound:
            self.reasons.add("targeted-caller-seed-limit")
        return _merge_rows(seeds, scoped[:bound])[:bound]

    def _consume(
        self,
        selected: Sequence[dict[str, object]],
        name: str,
        depth: int,
        preferred: set[str],
    ) -> None:
        self.remaining -= len(selected)
        imports: dict[str, bool] = {}
        members: set[str] = set()
        for row in selected:
            path = str(row["path"])
            if str(row.get("evidence_visibility")) != "source":
                self.reasons.add("source-unavailable")
                continue
            if row.get("kind") == "call":
                self.rows.append(row)
                members.add(path)
            elif row.get("kind") == "import" and self.target[0].endswith(".py"):
                imports[path] = imports.get(path, False) or bool(row.get("source"))
        self.resolver.store.preload_reconciliation_rows(members | imports.keys())
        for path, local in imports.items():
            self._aliases(path, name, local, depth, prefer_path=path in preferred)

    def _read(self, name: str, depth: int) -> None:
        # Keep the canonical global prefix unless it demonstrably truncates.
        # A small targeted nomination may replace some prefix rows, never
        # increase the number admitted to the binding resolver.
        preferred = self.alias_paths.get(name, set())
        refs = self.resolver.reads.refs_many(
            [name], limit_per_target=self.remaining + 1, preferred_paths=preferred
        )[name]
        limited = len(refs) > self.remaining
        if limited:
            self.reasons.add("reference-limit")
        prefix = refs[: self.remaining]
        tail = self._targeted_rows(name) if limited and depth == 0 else []
        if not tail:
            self._consume(prefix, name, depth, preferred)
            return
        preferred = {str(row["path"]) for row in tail}
        merged = _merge_rows(tail, prefix)
        # A qualified alias needs a little of the same reference budget to
        # observe actual calls. If none was nominated, fill the unused slots.
        reserve = (
            min(_TAIL_MAX, self.remaining // 4)
            if any(row["kind"] == "import" for row in tail)
            else 0
        )
        selected = merged[: self.remaining - reserve]
        self._consume(selected, name, depth, preferred)
        if self.remaining:
            self.deferred = (name, depth, merged[len(selected) :], preferred)

    def run(self) -> tuple[list[dict[str, object]], list[str]]:
        while self.frontier or self.deferred is not None:
            if not self.frontier:
                if not self.remaining or self.deferred is None:
                    break
                name, depth, deferred, preferred = self.deferred
                self.deferred = None
                self._consume(deferred[: self.remaining], name, depth, preferred)
                continue
            name, depth = self.frontier.popleft()
            if name in self.visited:
                continue
            if not self.remaining:
                self.reasons.add("reference-limit")
                break
            self.visited.add(name)
            self._read(name, depth)
        return self.rows, sorted(self.reasons)
