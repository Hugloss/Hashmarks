"""Bounded spelling and syntax observations for navigation profiles."""

from __future__ import annotations

import ast
from collections import Counter, defaultdict
from copy import deepcopy
from dataclasses import dataclass, field
from itertools import combinations
from pathlib import PurePosixPath
from typing import TYPE_CHECKING

from hashmarks.producer_identity import native_producer_implementation_identity
from hashmarks.python_ast_cache import (
    iter_python_scoped_statements,
    note_overlap_indexed_only,
    note_python_tree_use,
    observe_parse_origin,
    observe_parse_phase,
    parse_python_ast,
)
from hashmarks.records import qualified_symbol_span

from .model import allocate_symbol_occurrence, symbol_occurrence_parts
from .navigation_body_shape import BodySyntaxObservation, observe_python_body
from .navigation_overlap_costs import operation
from .navigation_overlap_projection import (
    OverlapCursor,
    OverlapGroup,
    OverlapProjection,
    OverlapSite,
)
from .parsers import artifact_key_for, parser_signature
from .providers import TreeSitterRangeProvider, source_grammar
from .python_ast import identifier_terms, module_binding_names, python_source_byte_lines
from .python_binding_scope import function_defaults
from .source_coordinates import indexed_line_count, indexed_python_line_basis
from .source_member_reuse import source_member_once
from .structural_locality_model import locality_symbol_id, locality_target_parts

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from hashmarks.python_ast_cache import PythonSourceSnapshot
    from hashmarks.python_parse_inputs import ParseOrigin

    from .structural_locality import RepositoryStructure

_MAX_FILES = 256
_MAX_BYTES = 8 * 1024 * 1024
_MAX_GROUPS = 8
_MAX_SITES = 4
_WIDE_GROUPS = 32
_WIDE_SITES = 8
_MAX_BODY_NODES = 512
MAX_OVERLAP_FILES = 4096
_REUSE_MAX_GROUPS = 8192
_REUSE_MAX_SITES = 32768
_REUSE_MAX_DERIVED_BYTES = 16 * 1024 * 1024
_MAX_RETAINED_NAME_KEYS = 4096
# Only these skip reasons prove the member was read or size-checked, so
# naming the first skipped file cannot reveal an availability failure.
# Disclosure requires every skip to be measurement-bound: any availability
# skip keeps all skipped identities aggregate-only, so swapping which
# interior file is unavailable cannot change the disclosed sample.
_DISCLOSABLE_SKIP_REASONS = frozenset(
    {"source-size-bound", "syntax-unavailable", "parse-failed"}
)


@dataclass(frozen=True)
class _OverlapReuse:
    """One bounded derived sample; no source bytes or syntax trees retained."""

    request: tuple[object, ...]
    observation: dict[str, object]
    families: dict[str, list[OverlapGroup]]
    binding: dict[str, object]
    prefix: str | None
    group_digests: dict[str, list[str]]


def validate_overlap_file_limit(value: int | None) -> int:
    """Keep the normal sample small; widening is explicit and still bounded."""
    if value is None:
        return _MAX_FILES
    if type(value) is not int or not 1 <= value <= MAX_OVERLAP_FILES:
        raise ValueError(
            f"overlap_file_limit must be between 1 and {MAX_OVERLAP_FILES}"
        )
    return value


def validate_overlap_preview(value: str | None) -> str | None:
    """Only an explicit wider projection changes the default preview budget."""
    if value is not None and (type(value) is not str or value != "wide"):
        raise ValueError("overlap_preview must be 'wide' when supplied")
    return value


_BodyTargets = dict[tuple[str, str, int, int], str]


@dataclass
class _BodyOccurrences:
    """Qualify indexed selectors against the syntax already walked for this file."""

    first_line: dict[str, int] = field(default_factory=dict)

    def _record(self, name: str, line: int) -> None:
        # A declaration inside an earlier conditional can arrive later in BFS.
        if name not in self.first_line or line < self.first_line[name]:
            self.first_line[name] = line

    def observe(self, node: ast.AST, owner: str) -> None:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            self._record(owner, node.lineno)
        elif not owner and isinstance(node, ast.stmt):
            for name, _ in module_binding_names(node):
                self._record(name.id, node.lineno)

    def target(
        self,
        targets: _BodyTargets,
        owner: str,
        node: ast.FunctionDef | ast.AsyncFunctionDef,
    ) -> str:
        selector = targets.get((owner, node.name, node.lineno, node.end_lineno or 0))
        if not selector:
            return ""
        # A Python function cannot share a start line with another declaration.
        # Only prior use of its lexical name affects the canonical occurrence.
        expected = owner
        if self.first_line[owner] < node.lineno:
            expected = allocate_symbol_occurrence({owner}, owner, node.lineno)
        return selector if selector.partition("::")[2] == expected else ""


def _body_target(path: str, row: Mapping[str, object]) -> str:
    """Only hand off exact selectors that survive the locality parser unchanged."""
    target = locality_symbol_id(row)
    try:
        parts = locality_target_parts(target)
    except ValueError:
        return ""
    return target if parts == (path, row["qualname"]) else ""


def _normalized_name_keys(name: str) -> tuple[str, ...]:
    """Derive overlap key spellings once, preserving the original term order."""
    terms = sorted(set(identifier_terms(name)) - {name.lower()})
    if len(terms) >= 2:
        return tuple(" ".join(pair) for pair in combinations(terms[:6], 2))
    if len(name) >= 5 and not name.startswith("__"):
        return (name.lower(),)
    return ()


@dataclass
class _Observations:
    caller_sources: dict[str, PythonSourceSnapshot] = field(
        default_factory=dict, repr=False
    )
    python_digest_counts: Counter[str] = field(default_factory=Counter, repr=False)
    body_limit_count: int = 0
    invalid_symbol_span_count: int = 0
    names: dict[tuple[str, str], list[OverlapSite]] = field(
        default_factory=lambda: defaultdict(list)
    )
    bodies: dict[bytes, list[OverlapSite]] = field(
        default_factory=lambda: defaultdict(list)
    )
    shapes: dict[tuple[str, bytes], list[tuple[OverlapSite, BodySyntaxObservation]]] = (
        field(default_factory=lambda: defaultdict(list))
    )
    shape_exclusions: Counter[str] = field(default_factory=Counter)
    defaults: dict[str, list[tuple[OverlapSite, tuple[type, object] | None]]] = field(
        default_factory=lambda: defaultdict(list)
    )
    _name_keys: dict[str, tuple[str, ...]] = field(default_factory=dict, repr=False)

    def name(self, kind: str, site: OverlapSite) -> None:
        """Reuse only private, bounded derived spelling keys in this observation."""
        name = site.name
        keys = self._name_keys.get(name)
        if keys is None:
            keys = _normalized_name_keys(name)
            if len(self._name_keys) < _MAX_RETAINED_NAME_KEYS:
                self._name_keys[name] = keys
        for key in keys:
            self.names[kind, key].append(site)

    def default(self, site: OverlapSite, value: ast.expr) -> None:
        # Compare syntax locally. No authored values or their digests leave this read.
        literal = (
            (type(value.value), value.value)
            if isinstance(value, ast.Constant)
            else None
        )
        self.defaults[site.name.casefold()].append((site, literal))

    def indexed_symbols(
        self,
        path: str,
        rows: Sequence[Mapping[str, object]],
        *,
        line_count: int,
        language: str,
    ) -> _BodyTargets:
        """Use the same qualified rows for name sites and Python body handoff."""
        targets: _BodyTargets = {}
        for row in rows:
            if row["kind"] == "binding" or (
                language not in {"java", "sql"}
                and row["kind"] not in {"function", "method", "class"}
            ):
                continue
            span = qualified_symbol_span(
                row["start_line"], row["end_line"], line_count=line_count
            )
            if span is None:
                self.invalid_symbol_span_count += 1
                continue
            name = str(row["name"])
            self.name("symbol", OverlapSite(path, span[0], name))
            if language == "python" and row["kind"] != "class":
                lexical, _ = symbol_occurrence_parts(str(row["qualname"]))
                key = (lexical, name, *span)
                # A second indexed claim at this site defeats unique correspondence.
                targets[key] = "" if key in targets else _body_target(path, row)
        return targets

    def python(self, path: str, tree: ast.Module, targets: _BodyTargets) -> None:
        note_python_tree_use(tree, "overlap")
        occurrences = _BodyOccurrences()
        bodies: list[tuple[ast.FunctionDef | ast.AsyncFunctionDef, str]] = []
        fields: dict[tuple[ast.Module | ast.ClassDef, str], list[ast.stmt]] = (
            defaultdict(list)
        )
        with operation("python_statements"):
            for node, owner, scope in iter_python_scoped_statements(tree):
                occurrences.observe(node, owner)
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    bodies.append((node, owner))
                elif isinstance(scope, (ast.Module, ast.ClassDef)) and isinstance(
                    node, (ast.Assign, ast.AnnAssign, ast.Global, ast.Nonlocal)
                ):
                    fields[scope, owner].append(node)

        # An earlier declaration or a scope redirect can arrive later in BFS.
        with operation("python_fields"):
            for (_, owner), statements in fields.items():
                self._fields(path, owner, statements)
        for function, owner in bodies:
            with operation("python_defaults"):
                for parameter, value in function_defaults(function):
                    self.default(
                        OverlapSite(
                            path, value.lineno, parameter.arg, "parameter", owner
                        ),
                        value,
                    )
                target = occurrences.target(targets, owner, function)
            self._body(
                OverlapSite(
                    path, function.lineno, function.name, qualname=owner, target=target
                ),
                function,
            )

    def _fields(self, path: str, owner: str, statements: list[ast.stmt]) -> None:
        global_names = {
            name
            for stmt in statements
            if isinstance(stmt, ast.Global)
            for name in stmt.names
        }
        nonlocal_names = {
            name
            for stmt in statements
            if isinstance(stmt, ast.Nonlocal)
            for name in stmt.names
        }
        for stmt in statements:
            if not isinstance(stmt, (ast.Assign, ast.AnnAssign)) or stmt.value is None:
                continue
            for target, direct in module_binding_names(stmt):
                if not direct or target.id in nonlocal_names:
                    continue
                if isinstance(stmt, ast.Assign) and not target.id.isupper():
                    continue
                field_owner = "" if target.id in global_names else owner
                kind = "class-member" if field_owner else "module-assignment"
                self.default(
                    OverlapSite(path, stmt.value.lineno, target.id, kind, field_owner),
                    stmt.value,
                )

    def _body(
        self, site: OverlapSite, node: ast.FunctionDef | ast.AsyncFunctionDef
    ) -> None:
        observation = observe_python_body(node, max_nodes=_MAX_BODY_NODES)
        if observation.state in {"node-limit", "syntax-limit"}:
            self.body_limit_count += 1
        if observation.exact is not None:
            self.bodies[observation.exact].append(site)
        if observation.shape is not None:
            assert observation.normalization is not None
            self.shapes[observation.normalization, observation.shape].append(
                (site, observation)
            )
        else:
            self.shape_exclusions[observation.shape_state] += 1


def _group_ordered(sites: Sequence[OverlapSite], **facts: str) -> OverlapGroup:
    # Show distinct files first even when one member declares the name repeatedly.
    first: dict[str, OverlapSite] = {}
    rest = []
    for site in sites:
        if site.path in first:
            rest.append(site)
        else:
            first[site.path] = site
    return OverlapGroup([*first.values(), *rest], facts)


def _group(sites: list[OverlapSite], **facts: str) -> OverlapGroup:
    return _group_ordered(sorted(sites), **facts)


def _names(facts: _Observations, family: str) -> list[OverlapGroup]:
    groups = []
    seen = set()
    for (kind, terms), sites in sorted(facts.names.items()):
        if kind != family or len({site.path for site in sites}) < 2:
            continue
        identity = tuple(sorted(sites))
        if identity not in seen:
            # The duplicate-detection key already contains sorted sites.
            groups.append(_group_ordered(identity, kind=kind, shared_terms=terms))
            seen.add(identity)
    return groups


def _defaults(facts: _Observations) -> list[OverlapGroup]:
    """Build default-value groups in one pass over their occurrence records."""
    groups = []
    for key, occurrences in sorted(facts.defaults.items()):
        sites: list[OverlapSite] = []
        paths: set[str] = set()
        literals: set[tuple[type, object] | None] = set()
        for site, value in occurrences:
            sites.append(site)
            paths.add(site.path)
            literals.add(value)
        if len(paths) < 2:
            continue
        state = "matching-literals" if len(literals) == 1 else "different-literals"
        groups.append(
            _group(
                sites,
                key=key,
                syntax="expression-present" if None in literals else state,
            )
        )
    return groups


def _shapes(facts: _Observations) -> list[OverlapGroup]:
    """Qualify sites and exact differences before deriving shape details."""
    groups = []
    for (normalization, _), occurrences in facts.shapes.items():
        sites: list[OverlapSite] = []
        paths: set[str] = set()
        exact: set[bytes | None] = set()
        for site, observation in occurrences:
            sites.append(site)
            paths.add(site.path)
            exact.add(observation.exact)
        if len(paths) < 2 or len(exact) == 1:
            continue  # Single-file or exact-body groups provide no shape evidence.

        identifiers: set[bytes | None] = set()
        literals: set[bytes | None] = set()
        for _site, observation in occurrences:
            identifiers.add(observation.identifiers)
            literals.add(observation.literals)
        groups.append(
            _group(
                sites,
                syntax=normalization,
                identifier_spellings=(
                    "matching" if len(identifiers) == 1 else "different"
                ),
                literal_values="matching" if len(literals) == 1 else "different",
                semantic_equivalence="not-established",
            )
        )
    return groups


def _sample_sources(
    snapshots: dict[str, PythonSourceSnapshot] | None,
    rows: Mapping[str, Mapping[str, object]],
    hints: Mapping[str, str] | None,
) -> dict[str, PythonSourceSnapshot]:
    """Route existing caller trees to matching sample paths without reading files."""
    if not snapshots:
        return {}
    candidates = {
        digest: snapshots[path]
        for path, digest in (hints or {}).items()
        if path in snapshots and digest and "parsed" in vars(snapshots[path])
    }
    for unused in snapshots.keys() - rows.keys():
        del snapshots[unused]
    # At most one reference per sample path, no new snapshots or trees.
    # A stale or colliding hint cannot bypass the exact-text and grammar
    # check in parse_python_ast after this path's own live source read.
    if candidates:
        for path, row in rows.items():
            if path not in snapshots and row["language"] == "python":
                candidate = candidates.get(str(row.get("file_digest")))
                if candidate is not None:
                    snapshots[path] = candidate
    return snapshots


def _plain_bindings_cover_equals(
    raw: bytes, symbols: Sequence[Mapping[str, object]]
) -> bool:
    """Every '=' needs a distinct indexed, non-default assignment site."""
    count = raw.count(b"=")
    if not count:
        return True
    if count > len(symbols):
        return False
    lines = python_source_byte_lines(raw)
    covered: set[int] = set()
    for symbol in symbols:
        if symbol["kind"] != "binding":
            continue
        name, start = symbol["name"], symbol["start_line"]
        if type(start) is not int or not 1 <= start <= len(lines):
            continue
        if (
            isinstance(name, str)
            and name.isascii()
            and name.isidentifier()
            and not name.isupper()
        ):
            left, marker, _ = lines[start - 1].partition(b"=")
            if marker and left.strip(b" \t") == name.encode():
                covered.add(start)
    return len(covered) == count


def _overlap_origin(
    structure: RepositoryStructure,
    path: str,
    revision: object,
    row: Mapping[str, object],
    raw: bytes,
    symbols: Sequence[Mapping[str, object]],
) -> ParseOrigin | None:
    """Only skip a tree when neither body nor field work is possible."""
    if any(s["kind"] in {"function", "method"} for s in symbols):
        return "overlap_function"
    provider = structure.index.range_provider
    # Index rows alone cannot rule out class fields or missing declarations.
    # Limit temporary line storage and leave empty inputs on normal tree reuse.
    if not raw or len(raw) > 64 * 1024 or b"def" in raw:
        return "overlap_unproven"
    if (
        not isinstance(revision, str)
        or revision != row.get("file_digest")
        or type(provider) is not TreeSitterRangeProvider
        or row.get("artifact_key")
        != artifact_key_for(revision, "python", range_provider=provider, path=path)
    ):
        return "overlap_unproven"
    if not _plain_bindings_cover_equals(raw, symbols):
        return "overlap_assignment"
    return None


def _observe_file(
    structure: RepositoryStructure,
    facts: _Observations,
    path: str,
    remaining: int,
    *,
    indexed_line_bound: int | None = None,
) -> tuple[int, str | None]:
    """Keep consumed source bytes separate from post-read qualification."""
    snapshot = facts.caller_sources.pop(path, None)
    with operation("source"):
        meta, raw = source_member_once(structure.source, path, max_bytes=remaining)
        consumed = len(raw) if raw is not None else 0
        if raw is None or meta.get("index_state") != "indexed":
            return consumed, str(meta.get("reason", "unindexed"))
        row = structure.reads.file_row(path)
        if not row or row.get("parse_error") is not None:
            return consumed, "syntax-unavailable"
    tree = None
    with operation("syntax_check"):
        symbols = structure.reads.symbols_for_path(path)
        origin = (
            _overlap_origin(
                structure, path, meta.get("member_revision"), row, raw, symbols
            )
            if row["language"] == "python"
            else None
        )
    if origin is not None:
        try:
            # Indexed multiplicity is only a retention hint. The syntax
            # owner still checks exact admitted bytes and grammar on every hit.
            with operation("python_parse"), observe_parse_origin(origin):
                tree = parse_python_ast(
                    raw,
                    filename=path,
                    snapshot=snapshot,
                    retain_on_miss=facts.python_digest_counts[
                        str(row.get("file_digest"))
                    ]
                    > 1,
                )
        except (ValueError, SyntaxError, RecursionError):
            return consumed, "parse-failed"
    elif row["language"] == "python":
        note_overlap_indexed_only(consumed)
    with operation("indexed_symbols"):
        facts.name("file", OverlapSite(path, 1, PurePosixPath(path).stem))
        # The profile may already have qualified this same indexed revision.
        line_count = (
            indexed_line_bound
            if indexed_line_bound is not None
            else indexed_line_count(
                raw, line_basis=indexed_python_line_basis(row) or "physical-lf"
            )
        )
        targets = facts.indexed_symbols(
            path,
            symbols,
            line_count=line_count,
            language=str(row["language"]),
        )
    if tree is not None:
        facts.python(path, tree, targets)
    return consumed, None


def _provider_signatures(
    structure: RepositoryStructure, paths: list[str]
) -> dict[str, str]:
    # Bind the same parser authority as ingestion, including Python's runtime.
    # A representative path preserves the separate TSX grammar without repeating
    # signature construction for every member in the bounded sample.
    grammar_paths = {
        grammar: path for path in paths if (grammar := source_grammar(path)) is not None
    }
    return {
        grammar: parser_signature(grammar, structure.index.range_provider, path=path)
        for grammar, path in sorted(grammar_paths.items())
    }


def _source_sample_still_current(
    structure: RepositoryStructure, sample: list[str]
) -> bool:
    """Revalidate every indexed byte member before reusing prior derived groups."""
    with structure.reads.diagnostic_phase("navigation.overlap_validation"):
        # The read scope already holds rows shared with the navigation targets.
        indexed = structure.reads.file_rows(sample)
        used = 0
        for path in sample:
            meta, raw = source_member_once(
                structure.source, path, max_bytes=_MAX_BYTES - used
            )
            if raw is None or meta.get("index_state") != "indexed":
                return False
            row = indexed.get(path)
            if row is None or row.get("parse_error") is not None:
                return False
            used += len(raw)
        return True


def _estimated_group_bytes(group: OverlapGroup) -> int:
    """Bound the retained strings and structural overhead, not only site counts."""
    fields = sum(
        len(value.encode("utf-8", "surrogatepass"))
        for pair in group.facts.items()
        for value in pair
    )
    sites = sum(
        128
        + sum(
            len(value.encode("utf-8", "surrogatepass"))
            for value in (
                site.path,
                site.name,
                site.kind,
                site.owner,
                site.qualname,
                site.target,
            )
        )
        for site in group.sites
    )
    return 128 + fields + sites


def _bounded_reuse(
    families: dict[str, list[OverlapGroup]],
    *,
    encoded_group_sizes: Mapping[str, list[int]] | None = None,
) -> bool:
    """Admit only bounded derived snapshots, without a second source-site walk.

    Already computed canonical JSON sizes are an upper estimate of each
    group's stored string payload (after adding per-object overhead). A caller
    with no group-size observations retains the original conservative path.
    Incomplete or invalid size vectors cannot qualify for retained reuse.
    """
    if encoded_group_sizes is not None and (
        encoded_group_sizes.keys() != families.keys()
        or any(
            len(encoded_group_sizes[key]) != len(groups)
            for key, groups in families.items()
        )
    ):
        return False

    count = sites = estimated_bytes = 0
    for key, family in families.items():
        sizes = encoded_group_sizes[key] if encoded_group_sizes is not None else None
        for index, group in enumerate(family):
            count += 1
            sites += len(group.sites)
            if count > _REUSE_MAX_GROUPS or sites > _REUSE_MAX_SITES:
                return False
            # This includes the serialized strings, canonical punctuation,
            # and an allowance for retained Python groups, sites and hashes.
            estimated_bytes += (
                sizes[index] + 128 * (1 + len(group.sites))
                if sizes is not None
                else _estimated_group_bytes(group)
            )
            if estimated_bytes > _REUSE_MAX_DERIVED_BYTES:
                return False
    return True


def navigation_overlap(  # noqa: PLR0913, PLR0914, PLR0915 - source-bound reuse
    structure: RepositoryStructure,
    prefix: str,
    targets: tuple[str, ...],
    *,
    paths: list[str],
    selection_limit: int,
    admitted_files: int,
    repository_identity: str,
    cursor: OverlapCursor | None,
    file_limit: int | None = None,
    preview: str | None = None,
    indexed_line_bounds: Mapping[str, int] | None = None,
    caller_sources: dict[str, PythonSourceSnapshot] | None = None,
    digest_hints: Mapping[str, str] | None = None,
) -> dict[str, object]:
    """Compare the bounded directory sample or files containing explicit targets."""
    file_limit = validate_overlap_file_limit(file_limit)
    preview = validate_overlap_preview(preview)
    group_limit, site_limit = (
        (_WIDE_GROUPS, _WIDE_SITES) if preview == "wide" else (_MAX_GROUPS, _MAX_SITES)
    )
    # Coverage counts the same visible, parsed scope before projection.
    eligible = len(paths) if targets else admitted_files
    sample = paths[:file_limit]
    first_unscanned = paths[file_limit] if len(paths) > file_limit else None
    policy = structure.files.policy_fingerprint()
    provider = native_producer_implementation_identity()
    syntax = _provider_signatures(structure, sample)
    request: tuple[object, ...] = (
        structure.reads.generation,
        repository_identity,
        policy,
        provider,
        tuple(sorted(syntax.items())),
        tuple(sample),
        bool(targets),
        eligible,
        first_unscanned,
    )
    reused = structure._navigation_overlap_snapshot
    if (
        isinstance(reused, _OverlapReuse)
        and reused.request == request
        and _source_sample_still_current(structure, sample)
    ):
        # The admitted groups do not depend on presentation. Rebind the
        # cursor to the *requested* projection, preserving cross-mode rejection.
        bounds = reused.observation["bounds"]
        assert isinstance(bounds, dict)
        bounds = bounds.copy()
        # The exact ordered sample and lookahead already matched. The
        # requested file bound still participates in the cursor identity.
        bounds["files"] = file_limit
        bounds["groups_per_family"] = group_limit
        bounds["sites_per_group"] = site_limit
        bounds.pop("preview", None)
        if preview is not None:
            bounds["preview"] = preview
        observation = {**reused.observation, "bounds": bounds}
        binding = {
            **reused.binding,
            "selection": (prefix, targets, selection_limit),
            "observation": observation,
        }
        same_presentation = reused.binding == binding
        with structure.reads.diagnostic_phase("navigation.overlap_projection"):
            projected = OverlapProjection(group_limit, site_limit).project(
                reused.families,
                binding,
                cursor,
                precomputed_prefix=reused.prefix if same_presentation else None,
                group_digests=reused.group_digests,
            )
        next_prefix = projected.get("cursor_prefix")
        if isinstance(next_prefix, str):
            structure._navigation_overlap_snapshot = _OverlapReuse(
                request,
                observation,
                reused.families,
                binding,
                next_prefix,
                reused.group_digests,
            )
        # A cursor-bearing page can retain this observation just like a cold
        # read. Detach the metadata at the return boundary in both paths.
        return {**deepcopy(observation), **projected}
    structure._navigation_overlap_snapshot = None

    with (
        structure.reads.diagnostic_phase("navigation.overlap_analysis"),
        observe_parse_phase("overlap_analysis"),
    ):
        with operation("sample_inputs"):
            rows = structure.reads.file_rows(sample)
            # One pass over distinct paths. Avoid displacing target trees with
            # single-use parses, but allow repeated content to share a new tree.
            facts = _Observations(
                caller_sources=_sample_sources(caller_sources, rows, digest_hints),
                python_digest_counts=Counter(
                    str(row.get("file_digest"))
                    for row in rows.values()
                    if row["language"] == "python"
                ),
            )
        used = 0
        skipped: list[tuple[int, str]] = []
        for position, path in enumerate(sample):
            bound = (
                indexed_line_bounds.get(path)
                if indexed_line_bounds is not None
                else None
            )
            consumed, reason = _observe_file(
                structure, facts, path, _MAX_BYTES - used, indexed_line_bound=bound
            )
            used += consumed
            if reason is not None:
                skipped.append((position, reason))
        observation: dict[str, object] = {
            "scope": "target-files" if targets else "scoped-files",
            "bounds": {
                "files": file_limit,
                "bytes": _MAX_BYTES,
                "groups_per_family": group_limit,
                "sites_per_group": site_limit,
                **({"preview": preview} if preview is not None else {}),
                "python_body_nodes": _MAX_BODY_NODES,
            },
            "scanned_path_range": [sample[0], sample[-1]] if sample else [],
            "files_observed": len(sample) - len(skipped),
            "files_skipped": len(skipped),
            "skip_reasons": dict(Counter(reason for _, reason in skipped)),
            "first_skipped_path": (
                sample[skipped[0][0]]
                if skipped
                and all(reason in _DISCLOSABLE_SKIP_REASONS for _, reason in skipped)
                else None
            ),
            "files_eligible": eligible,
            "files_unscanned": eligible - len(sample),
            "first_unscanned_path": first_unscanned,
            "more_files": eligible > len(sample),
            "body_limit_count": facts.body_limit_count,
            "body_shape_exclusions": dict(sorted(facts.shape_exclusions.items())),
            "invalid_symbol_span_count": facts.invalid_symbol_span_count,
            "negative_evidence_admissible": False,
        }
        with operation("name_groups"):
            families = {
                "file_names": _names(facts, "file"),
                "symbol_names": _names(facts, "symbol"),
            }
        with operation("exact_groups"):
            families["python_bodies"] = [
                _group(sites)
                for sites in facts.bodies.values()
                if len({site.path for site in sites}) > 1
            ]
        with operation("default_groups"):
            families["python_defaults"] = _defaults(facts)
        with operation("shape_groups"):
            families["python_body_shapes"] = _shapes(facts)
    binding: dict[str, object] = {
        "repository_identity": repository_identity,
        "policy": policy,
        "provider": provider,
        "syntax": syntax,
        "selection": (prefix, targets, selection_limit),
        "sample": sample,
        # Equal totals can hide a change in which members qualified. Bind
        # reasons to the ordered sample privately, preserving complete cursors.
        **({"skipped_members": skipped} if skipped else {}),
        "observation": observation,
    }
    group_digests: dict[str, list[str]] = {}
    encoded_group_sizes: dict[str, list[int]] = {}
    with structure.reads.diagnostic_phase("navigation.overlap_projection"):
        projected = OverlapProjection(group_limit, site_limit).project(
            families,
            binding,
            cursor,
            group_digests=group_digests,
            encoded_group_sizes=encoded_group_sizes,
        )
    prefix_token = projected.get("cursor_prefix")
    if (
        not skipped
        and (prefix_token is None or isinstance(prefix_token, str))
        # A complete one-page observation needs no cursor serialization.
        # Apply the same retention caps using the direct size estimate.
        and _bounded_reuse(
            families,
            encoded_group_sizes=encoded_group_sizes
            if prefix_token is not None
            else None,
        )
    ):
        structure._navigation_overlap_snapshot = _OverlapReuse(
            request, observation, families, binding, prefix_token, group_digests
        )
    # Never hand out nested objects retained by a later replay.
    return {**deepcopy(observation), **projected}
