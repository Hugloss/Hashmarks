"""Bounded spelling and syntax observations for navigation profiles."""

from __future__ import annotations

import ast
from collections import defaultdict
from dataclasses import dataclass, field
from hashlib import sha256
from itertools import combinations, islice
from pathlib import PurePosixPath
from typing import TYPE_CHECKING

from hashmarks.producer_identity import native_producer_implementation_identity
from hashmarks.python_ast_cache import parse_python_ast

from .navigation_overlap_projection import OverlapCursor, project_overlap
from .providers import source_grammar
from .python_ast import identifier_terms
from .python_binding_scope import function_defaults
from .structural_locality import _body_without_docstring
from .structural_locality_model import locality_coordinate

if TYPE_CHECKING:
    from .structural_locality import RepositoryStructure

_MAX_FILES = 256
_MAX_BYTES = 8 * 1024 * 1024
_MAX_GROUPS = 8
_MAX_SITES = 4
_MAX_BODY_NODES = 512
_Site = tuple[str, int, str]


@dataclass
class _Observations:
    body_limit_count: int = 0
    names: dict[tuple[str, str], list[_Site]] = field(
        default_factory=lambda: defaultdict(list)
    )
    bodies: dict[bytes, list[_Site]] = field(default_factory=lambda: defaultdict(list))
    defaults: dict[str, list[tuple[_Site, tuple[type, object] | None]]] = field(
        default_factory=lambda: defaultdict(list)
    )

    def name(self, kind: str, site: _Site) -> None:
        name = site[2]
        terms = sorted(set(identifier_terms(name)) - {name.lower()})
        if len(terms) >= 2:
            for pair in combinations(terms[:6], 2):
                self.names[kind, " ".join(pair)].append(site)
        elif len(name) >= 5 and not name.startswith("__"):
            self.names[kind, name.lower()].append(site)

    def default(self, path: str, key: str, value: ast.expr) -> None:
        # Compare syntax locally. No authored values or their digests leave this read.
        literal = (
            (type(value.value), value.value)
            if isinstance(value, ast.Constant)
            else None
        )
        self.defaults[key.casefold()].append(((path, value.lineno, key), literal))

    def python(self, path: str, tree: ast.Module) -> None:
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                for parameter, value in function_defaults(node):
                    self.default(path, parameter.arg, value)
                body = _body_without_docstring(node)
                if len(body) >= 2:
                    self._body((path, node.lineno, node.name), body)
            elif isinstance(node, (ast.ClassDef, ast.Module)):
                self._fields(path, node.body)

    def _fields(self, path: str, statements: list[ast.stmt]) -> None:
        for stmt in statements:
            if (
                isinstance(stmt, ast.AnnAssign)
                and isinstance(stmt.target, ast.Name)
                and stmt.value
            ):
                self.default(path, stmt.target.id, stmt.value)
            elif isinstance(stmt, ast.Assign) and len(stmt.targets) == 1:
                target = stmt.targets[0]
                if isinstance(target, ast.Name) and target.id.isupper():
                    self.default(path, target.id, stmt.value)

    def _body(self, site: _Site, body: list[ast.stmt]) -> None:
        block = ast.Module(body=body, type_ignores=[])
        if next(islice(ast.walk(block), _MAX_BODY_NODES, None), None) is not None:
            self.body_limit_count += 1
            return
        try:
            fingerprint = sha256(ast.dump(block).encode()).digest()
        except (RecursionError, ValueError):
            self.body_limit_count += 1
            return
        self.bodies[fingerprint].append(site)


def _group(sites: list[_Site], **facts: str) -> dict[str, object]:
    # Show distinct files first even when one member declares the name repeatedly.
    first: dict[str, _Site] = {}
    rest = []
    for site in sorted(sites):
        if site[0] in first:
            rest.append(site)
        else:
            first[site[0]] = site
    return {
        **facts,
        "site_count": len(sites),
        "sites": [
            {"path": path, "line": line, "name": name}
            for path, line, name in [*first.values(), *rest]
        ],
    }


def _names(facts: _Observations, family: str) -> list[dict[str, object]]:
    groups = []
    seen = set()
    for (kind, terms), sites in sorted(facts.names.items()):
        if kind != family or len({site[0] for site in sites}) < 2:
            continue
        identity = tuple(sorted(sites))
        if identity not in seen:
            groups.append(_group(sites, kind=kind, shared_terms=terms))
            seen.add(identity)
    return groups


def _defaults(facts: _Observations) -> list[dict[str, object]]:
    groups = []
    for key, occurrences in sorted(facts.defaults.items()):
        sites = [site for site, _ in occurrences]
        if len({site[0] for site in sites}) < 2:
            continue
        literals = {value for _, value in occurrences}
        state = "matching-literals" if len(literals) == 1 else "different-literals"
        groups.append(
            _group(
                sites,
                key=key,
                syntax="expression-present" if None in literals else state,
            )
        )
    return groups


def _observe_file(
    structure: RepositoryStructure,
    facts: _Observations,
    path: str,
    remaining: int,
) -> int | None:
    meta, raw = structure.source.member(path, include_bytes=True, max_bytes=remaining)
    if raw is None or meta.get("index_state") != "indexed":
        return None
    row = structure.reads.file_row(path)
    if not row or row.get("parse_error") is not None:
        return None
    if row["language"] == "python":
        try:
            tree = parse_python_ast(raw, filename=path)
        except (ValueError, SyntaxError, RecursionError):
            return None
        facts.python(path, tree)
    facts.name("file", (path, 1, PurePosixPath(path).stem))
    for item in structure.reads.symbols_for_path(path):
        if item["kind"] in {"function", "method", "class"}:
            facts.name(
                "symbol",
                (path, locality_coordinate(item["start_line"]), str(item["name"])),
            )
    return len(raw)


def _provider_signatures(
    structure: RepositoryStructure, paths: list[str]
) -> dict[str, str | None]:
    grammars = {source_grammar(path) for path in paths}
    return {
        grammar: structure.index.range_provider.signature(grammar)
        for grammar in sorted(item for item in grammars if item is not None)
    }


def navigation_overlap(
    structure: RepositoryStructure,
    prefix: str,
    targets: tuple[str, ...],
    *,
    cursor: OverlapCursor | None = None,
    repository_identity: str,
) -> dict[str, object]:
    """Compare the bounded directory sample or files containing explicit targets."""
    paths = (
        sorted({target.split("::", 1)[0] for target in targets})
        if targets
        else structure.store.navigation_files(prefix, limit=_MAX_FILES + 1)
    )
    facts = _Observations()
    used = skipped = 0
    for path in paths[:_MAX_FILES]:
        size = _observe_file(structure, facts, path, _MAX_BYTES - used)
        if size is None:
            skipped += 1
        else:
            used += size
    observation = {
        "scope": "target-files" if targets else "scoped-files",
        "bounds": {
            "files": _MAX_FILES,
            "bytes": _MAX_BYTES,
            "groups_per_family": _MAX_GROUPS,
            "sites_per_group": _MAX_SITES,
            "python_body_nodes": _MAX_BODY_NODES,
        },
        "files_observed": min(len(paths), _MAX_FILES) - skipped,
        "files_skipped": skipped,
        "more_files": len(paths) > _MAX_FILES,
        "body_limit_count": facts.body_limit_count,
        "negative_evidence_admissible": False,
    }
    families = {
        "file_names": _names(facts, "file"),
        "symbol_names": _names(facts, "symbol"),
        "python_bodies": [
            _group(sites)
            for sites in facts.bodies.values()
            if len({site[0] for site in sites}) > 1
        ],
        "python_defaults": _defaults(facts),
    }
    return {
        **observation,
        **project_overlap(
            families,
            {
                "repository_identity": repository_identity,
                "provider_implementation_identity": native_producer_implementation_identity(),
                "syntax_provider_signatures": _provider_signatures(
                    structure, paths[:_MAX_FILES]
                ),
                "selection": {"prefix": prefix, "targets": targets},
                "observation": observation,
            },
            cursor,
            group_limit=_MAX_GROUPS,
            site_limit=_MAX_SITES,
        ),
    }
