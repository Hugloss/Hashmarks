from __future__ import annotations

import time
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, TypedDict

from hashmarks.operation_contract import operation_schema, validate_operation_response
from hashmarks.paths import normalize_relative_path
from hashmarks.records import EvidenceVisibility

from .context_defaults import REPOSITORY_CONTEXT_DEFAULTS
from .decision_session import ReadScopeOwner, decision_scoped
from .documentation_toc import toc_topics
from .model import (
    PYTHON_SIGNATURE_PREVIEW_BYTES,
    ContextDisclosure,
    ContextItem,
    ContextPack,
    SearchHit,
)
from .providers import source_grammar
from .python_ast import estimate_tokens
from .query_primitives import _TASK_EVIDENCE_FAMILIES, _TASK_GOVERNANCE_CUES, _WORD_RE
from .query_router import route_query
from .repository_domains import is_test_path
from .repository_orientation import repository_documentation_toc, repository_orientation
from .repository_source import SourceRangeError, SourceSymbolNotFound
from .signature_preview import outline_disclosure, signature_disclosure
from .singleflight import SingleFlight
from .work_context import WorkContextProjection

if TYPE_CHECKING:
    from .context_cache import ContextCache
    from .decision_session import DecisionScope
    from .find_engine import RepositorySearch
    from .import_resolution import PythonImportSites
    from .repository_source import RepositorySource
    from .structural_locality import RepositoryStructure


_SOURCE_UPGRADE_LIMIT = 4


def _signature_context(path: str, signature: str) -> tuple[str, str]:
    disclosure = signature_disclosure(path, signature)
    if "signature_preview" in disclosure:
        return "signature-preview", disclosure["signature_preview"]
    return "signature", signature


@dataclass(frozen=True, slots=True)
class _ContextPackMetadata:
    query: str
    token_budget: int
    level: ContextDisclosure
    confidence: str
    generation: int
    identity_generation: int | None
    stale: bool | None


@dataclass(slots=True)
class _ContextItemState:
    items: list[ContextItem]
    used: int
    seen: set[tuple[str, str | None]]
    item_index: dict[tuple[str, str | None], int]


@dataclass(frozen=True, slots=True)
class _SourceUpgrade:
    index: int
    start: int
    end: int
    original: ContextItem
    source: ContextItem

    @property
    def cost(self) -> int:
        return self.source.estimated_tokens - self.original.estimated_tokens

    def includes(self, other: _SourceUpgrade) -> bool:
        return (
            self.source.path == other.source.path
            and self.start < other.start <= other.end <= self.end
            and other.source.content in self.source.content
        )


class TaskContextPlan(TypedDict):
    schema: str
    task: str
    query: str
    intent: str
    token_budget: int
    disclosure: str
    limit: int
    reasons: list[str]
    ranking_effect: str


class RepositoryContext(WorkContextProjection, ReadScopeOwner):
    """Own context disclosure and reuse over already-qualified repository evidence."""

    def __init__(
        self,
        source: RepositorySource,
        search: RepositorySearch,
        structure: RepositoryStructure,
        cache: ContextCache,
    ) -> None:
        if search.reads is not source.reads or structure.reads is not source.reads:
            raise ValueError("Context inputs must share one repository read scope")
        self.source = source
        self.search = search
        self.structure = structure
        self.cache = cache
        self.native = structure.native
        self.files = source.files
        self.store = source.store
        self.workspace = source.workspace
        self._context_flight: SingleFlight[ContextPack] = SingleFlight()

    @property
    def reads(self) -> DecisionScope:
        return self.source.reads

    def find_member_brief(
        self, query: str, *, limit: int, result_mode: str = "member-brief"
    ) -> dict[str, object]:
        from .find_member_context import find_member_context

        return find_member_context(self, query, limit=limit, result_mode=result_mode)

    @decision_scoped
    def orient(
        self, *, max_areas: int = 12, toc_query: str | list[str] | None = None
    ) -> dict[str, object]:
        if toc_query is not None:
            toc_topics(toc_query)
        self.reads.ready()
        if toc_query is not None:
            toc = repository_documentation_toc(self.source, toc_query)
            generation, identity_generation, stale = self.reads.generation_status()
            return validate_operation_response(
                "repository_context",
                {
                    "schema": operation_schema("repository_context", "toc"),
                    "workspace": str(self.workspace),
                    "generation": generation,
                    "identity_generation": identity_generation,
                    "stale": stale,
                    "documentation_toc": toc,
                },
                mode="toc",
            )
        stats = self.store.stats()
        areas = list(self.store.top_level_counts().items())[:max_areas]
        generation, identity_generation, stale = self.reads.generation_status()
        result: dict[str, object] = {
            "schema": operation_schema("repository_context"),
            "workspace": str(self.workspace),
            "generation": generation,
            "identity_generation": identity_generation,
            "stale": stale,
            "languages": self.store.language_counts(),
            "areas": [{"path": path, "indexed_files": count} for path, count in areas],
            "stats": stats,
            "projects": self.native._fresh_project_nodes()[:20],
            "project_edges": self.native._fresh_project_edges()[:40],
            "frequent_dependency_targets": [
                {"target": target, "references": count}
                for target, count in self.store.top_import_targets(10)
            ],
            "frequent_dependency_targets_basis": "indexed import target occurrences; not resolved dependencies",
            **repository_orientation(self.source),
            "guidance": "Use find/outline/symbol/deps before reading full files.",
        }
        return validate_operation_response("repository_context", result)

    def _context_freshness_warnings(self, stale: bool | None) -> tuple[str, ...]:
        if stale is not None:
            return ()
        last_sync_raw = self.store.meta("last_sync_unix", "") or ""
        if last_sync_raw:
            try:
                last_sync = float(last_sync_raw)
                age = max(0.0, time.time() - last_sync)
                return (
                    f"CodeMap was explicitly reconciled {age:.1f}s ago, but filesystem continuity since that checkpoint is not proven; keep `hashmarks map watch` active (or use the identity daemon generation boundary) for continuously proven freshness",
                )
            except ValueError:
                pass
        return (
            "CodeMap has indexed state, but filesystem continuity is not proven; run `hashmarks map sync` for a fresh checkpoint or keep `hashmarks map watch` active for continuous freshness",
        )

    def _context_action(
        self,
        *,
        query: str,
        token_budget: int,
        limit: int,
        level: ContextDisclosure,
        generation: int,
        hits: tuple[SearchHit, ...],
    ) -> dict[str, object]:
        return {
            "schema": "hashmarks.context-action.v1",
            "retrieval_protocol": "hashmarks.progressive-context.v0.10.16",
            "workspace_fingerprint": self.store.meta("workspace_fingerprint", "") or "",
            "codemap_generation": generation,
            "policy_fingerprint": self.files.policy_fingerprint(),
            "query": query,
            "token_budget": token_budget,
            "limit": limit,
            "disclosure": level.value,
            "hits": [
                {
                    "path": hit.path,
                    "score": hit.score,
                    "kind": hit.kind,
                    "qualname": hit.qualname,
                    "signature": hit.signature,
                    "start_line": hit.start_line,
                    "end_line": hit.end_line,
                    "visibility": hit.evidence_visibility.value,
                }
                for hit in hits
            ],
        }

    @staticmethod
    def _context_payload(
        items: tuple[ContextItem, ...], *, estimated_tokens: int, confidence: str
    ) -> dict[str, object]:
        return {
            "schema": "hashmarks.context-payload.v1",
            "estimated_tokens": estimated_tokens,
            "confidence": confidence,
            "items": [item.as_dict() for item in items],
        }

    @decision_scoped
    def task_plan(
        self,
        task: str,
        *,
        min_budget: int = 512,
        max_budget: int = 2400,
    ) -> TaskContextPlan:
        """Return a deterministic, bounded evidence-budget plan for one task.

        This is advisory policy over existing retrieval/disclosure primitives. It
        does not alter ``context()`` defaults or canonical ``find_task()`` ranking.
        """
        if min_budget < 128:
            raise ValueError("min_budget must be at least 128")
        if max_budget < min_budget:
            raise ValueError("max_budget must be >= min_budget")
        views = self.search.task_query_views(task)
        route = route_query(views["base"])
        words = {value.lower() for value in _WORD_RE.findall(task)}
        governance = bool(words & _TASK_GOVERNANCE_CUES)
        evidence_family = any(
            bool(words & cues) for cues, _values in _TASK_EVIDENCE_FAMILIES
        )
        base_by_intent = {
            "identifier": 768,
            "path": 704,
            "config": 1152,
            "test": 1024,
            "structural": 1024,
            "relationship": 1408,
            "conceptual": 1536,
            "hybrid": 1280,
        }
        budget = base_by_intent.get(route.intent.value, 1280)
        reasons = [f"route:{route.intent.value}"]
        if governance:
            budget += 256
            reasons.append("governance-cues")
        if evidence_family:
            budget += 192
            reasons.append("evidence-family-cues")
        budget = max(min_budget, min(max_budget, budget))
        if route.intent.value in {"identifier", "path"}:
            disclosure = ContextDisclosure.OUTLINE.value
        elif route.intent.value in {"relationship", "structural", "test", "config"}:
            disclosure = ContextDisclosure.EVIDENCE.value
        else:
            disclosure = (
                ContextDisclosure.EVIDENCE.value
                if governance or evidence_family
                else ContextDisclosure.OUTLINE.value
            )
        return {
            "schema": "hashmarks.task-context-plan.v1",
            "task": task,
            "query": task,
            "intent": route.intent.value,
            "token_budget": budget,
            "disclosure": disclosure,
            "limit": 20,
            "reasons": reasons,
            "ranking_effect": "none",
        }

    @decision_scoped
    def task(
        self,
        task: str,
        *,
        token_budget: int | None = None,
        disclosure: ContextDisclosure | str | None = None,
    ) -> ContextPack:
        """Build context using a deterministic adaptive plan unless overridden."""
        plan = self.task_plan(task)
        budget = (
            int(plan["token_budget"]) if token_budget is None else int(token_budget)
        )
        level: ContextDisclosure | str = (
            str(plan["disclosure"]) if disclosure is None else disclosure
        )
        return self.build(
            str(plan["query"]),
            token_budget=budget,
            limit=int(plan["limit"]),
            disclosure=level,
        )

    @decision_scoped
    def build(
        self,
        query: str,
        *,
        token_budget: int = REPOSITORY_CONTEXT_DEFAULTS.token_budget,
        limit: int = REPOSITORY_CONTEXT_DEFAULTS.limit,
        disclosure: ContextDisclosure | str = REPOSITORY_CONTEXT_DEFAULTS.disclosure,
    ) -> ContextPack:
        if token_budget < 128:
            raise ValueError("token budget must be at least 128")
        try:
            level = (
                disclosure
                if isinstance(disclosure, ContextDisclosure)
                else ContextDisclosure(disclosure)
            )
        except ValueError as exc:
            allowed = ", ".join(value.value for value in ContextDisclosure)
            raise ValueError(
                f"invalid context disclosure {disclosure!r}; expected one of: {allowed}"
            ) from exc
        self.reads.ready()
        generation, _identity_generation, stale = self.reads.generation_status()
        key = (
            "context-flight.v1",
            self.store.meta("workspace_fingerprint", "") or "",
            generation,
            self.files.policy_fingerprint(),
            query,
            int(token_budget),
            int(limit),
            level.value,
        )
        # Evidence may qualify Python imports against live source beyond the
        # original hits. Until freshness is proven, each caller must check it.
        share_allowed = stale is False or (
            stale is None
            and level in {ContextDisclosure.ORIENT, ContextDisclosure.OUTLINE}
        )
        if not share_allowed:
            return self._context_impl(
                query, token_budget=token_budget, limit=limit, disclosure=level
            )
        pack, shared = self._context_flight.run(
            key,
            lambda: self._context_impl(
                query, token_budget=token_budget, limit=limit, disclosure=level
            ),
        )
        return replace(pack, shared_flight=True) if shared else pack

    def _context_cached_pack(
        self,
        action: dict[str, object],
        metadata: _ContextPackMetadata,
    ) -> ContextPack | None:
        cached = self.cache.get(action)
        if cached is None:
            return None
        raw_items = cached.payload.get("items", [])
        if not isinstance(raw_items, list):
            return None
        cached_items = tuple(
            ContextItem(
                path=str(item["path"]),
                representation=str(item["representation"]),
                content=str(item["content"]),
                estimated_tokens=int(item["estimated_tokens"]),
                symbol=None if item.get("symbol") is None else str(item["symbol"]),
                reason=None if item.get("reason") is None else str(item["reason"]),
            )
            for item in raw_items
            if isinstance(item, dict)
        )
        return ContextPack(
            query=metadata.query,
            budget=metadata.token_budget,
            disclosure=metadata.level,
            estimated_tokens=int(cached.payload.get("estimated_tokens", 0)),
            confidence=str(cached.payload.get("confidence", metadata.confidence)),
            abstained=False,
            generation=metadata.generation,
            identity_generation=metadata.identity_generation,
            stale=metadata.stale,
            cache_hit=True,
            context_action_hash=cached.action_hash,
            context_result_digest=cached.result_digest.as_key(),
            items=cached_items,
            warnings=self._context_freshness_warnings(metadata.stale),
        )

    def _context_orientation_items(
        self,
        hits: tuple[SearchHit, ...],
        *,
        token_budget: int,
    ) -> tuple[list[ContextItem], int]:
        items: list[ContextItem] = []
        used = 0
        seen: set[tuple[str, str | None]] = set()
        for hit in hits[:16]:
            key = (hit.path, hit.qualname)
            if key in seen:
                continue
            label = hit.path if hit.qualname is None else f"{hit.path}::{hit.qualname}"
            tokens = estimate_tokens(label)
            if tokens <= 0 or used + tokens > token_budget:
                continue
            seen.add(key)
            items.append(
                ContextItem(
                    path=hit.path,
                    representation="candidate",
                    content=label,
                    estimated_tokens=tokens,
                    symbol=hit.qualname,
                    reason=f"ranked orientation candidate; relevance {hit.score:.1f}",
                )
            )
            used += tokens
        return items, used

    def _context_hit_outline(
        self, hit: SearchHit
    ) -> tuple[str, str, str | None] | None:
        if hit.qualname is not None and hit.signature is not None:
            representation, content = _signature_context(hit.path, hit.signature)
            return representation, content, hit.qualname
        python_member = source_grammar(hit.path) == "python"
        row = self.store.outline(
            hit.path,
            signature_token_limit=PYTHON_SIGNATURE_PREVIEW_BYTES // 4
            if python_member
            else None,
        )
        if (
            row is None
            or EvidenceVisibility(str(row["evidence_visibility"]))
            is EvidenceVisibility.DENY
        ):
            return None
        content = str(row["outline"] or hit.path)
        # Duplicated lines only nominate an outline for inspection. The source
        # projection proves shared assignment ranges from indexed coordinates.
        lines = content.split("\n") if python_member else []
        if row.get("has_oversized_signature") or len(lines) != len(set(lines)):
            projection = outline_disclosure(
                hit.path,
                content,
                [symbol.copy() for symbol in self.reads.symbols_for_path(hit.path)],
                inline_previews=True,
            )
            content = str(projection["outline"])
        return "outline", content, None

    def _context_outline_items(
        self,
        hits: tuple[SearchHit, ...],
        *,
        token_budget: int,
    ) -> tuple[
        list[ContextItem],
        int,
        set[tuple[str, str | None]],
        dict[tuple[str, str | None], int],
    ]:
        items: list[ContextItem] = []
        used = 0
        seen: set[tuple[str, str | None]] = set()
        item_index: dict[tuple[str, str | None], int] = {}
        for hit in hits[:16]:
            key = (hit.path, hit.qualname)
            if key in seen:
                continue
            if hit.qualname is None and any(
                existing_path == hit.path for existing_path, _ in seen
            ):
                continue
            outline = self._context_hit_outline(hit)
            if outline is None:
                continue
            representation, content, symbol = outline
            tokens = estimate_tokens(content)
            if tokens <= 0 or used + tokens > token_budget:
                continue
            seen.add(key)
            item_index[key] = len(items)
            items.append(
                ContextItem(
                    path=hit.path,
                    representation=representation,
                    content=content,
                    estimated_tokens=tokens,
                    symbol=symbol,
                    reason=f"structural orientation; ranked relevance {hit.score:.1f}",
                )
            )
            used += tokens
        return items, used, seen, item_index

    def _context_dependency_seeds(
        self, hits: tuple[SearchHit, ...], stale: bool | None
    ) -> list[tuple[str, str]]:
        seeds = []
        for hit in hits[:4]:
            if hit.qualname is None:
                continue
            if source_grammar(hit.path) == "python":
                if stale or hit.evidence_visibility is not EvidenceVisibility.SOURCE:
                    continue
                self.source.ensure_current(hit.path)
            seeds.append((hit.path, hit.qualname))
        return seeds

    def _context_edges(
        self, hits: tuple[SearchHit, ...], stale: bool | None
    ) -> list[dict]:
        seeds = self._context_dependency_seeds(hits, stale)
        neighborhoods = self.reads.edges_from_many(seeds, limit_per_seed=12)
        edges = []
        seen = set()
        for path, name in seeds:
            rows = neighborhoods.get((path, name), ())
            if source_grammar(path) != "python":
                edges.extend(dict(row, source=name) for row in rows)
                continue
            # A class and its method can both nominate the same call site.
            # SQL LIKE may also admit case variants and wildcard matches.
            for edge in rows:
                source = str(edge["source"])
                if source != name and not source.startswith(name + "."):
                    continue
                key = (path, source, edge["kind"], edge["target"], edge["line"])
                if key not in seen:
                    seen.add(key)
                    edges.append(edge)
        return edges

    def _context_lexical_dependencies(self, edges: list[dict]) -> dict[str, list[dict]]:
        dependency_shorts = [
            str(edge["target"]).rsplit(".", 1)[-1]
            for edge in edges
            if source_grammar(edge["path"]) != "python"
            or edge["kind"] not in {"call", "import"}
        ]
        dependency_rows = self.reads.exact_symbol_candidates(
            dependency_shorts, limit=max(12, min(500, len(set(dependency_shorts)) * 3))
        )
        deps_by_short: dict[str, list[dict]] = {}
        wanted = {value.lower() for value in dependency_shorts}
        for dep in dependency_rows:
            aliases = {
                str(dep.get("name") or "").lower(),
                str(dep.get("qualname") or "").rsplit(".", 1)[-1].lower(),
            }
            for alias in aliases.intersection(wanted):
                deps_by_short.setdefault(alias, []).append(dep)
        return deps_by_short

    def _context_dependency_candidates(
        self,
        edge: dict,
        lexical: dict[str, list[dict]],
        import_sites: dict[str, PythonImportSites],
    ) -> tuple[list[dict], str]:
        path, target, kind = edge["path"], edge["target"], edge["kind"]
        reason = f"{kind} dependency of {edge['source']}"
        candidates = lexical.get(target.rsplit(".", 1)[-1].lower(), [])
        if source_grammar(path) != "python":
            return candidates[:3], reason
        if kind == "call":
            resolved, _, unresolved, search = self.structure._resolve_call_target(edge)
            return (
                [resolved]
                if resolved is not None and not unresolved and search.complete
                else []
            ), reason
        if kind == "import":
            imports = self.structure.imports
            if path not in import_sites:
                import_sites[path] = imports.python_import_sites(path)
            site = import_sites[path].get((edge["line"], target))
            rows, basis = imports.python_dependency_symbols(path, target, site)
            return (rows if basis == "qualified-import" else []), reason
        # A type spelling alone cannot select one of several declarations.
        return (candidates if len(candidates) == 1 else []), (
            f"{kind} name candidate for {edge['source']}"
        )

    def _context_dependency_item(
        self,
        dep: dict[str, object],
        reason: str,
        remaining_tokens: int,
        seen: set[tuple[str, str | None]],
    ) -> tuple[tuple[str, str], ContextItem] | None:
        key = (str(dep["path"]), str(dep["qualname"]))
        if (
            key in seen
            or dep.get("evidence_visibility") == EvidenceVisibility.DENY.value
        ):
            return None
        if self.files.decide(key[0]).evidence_visibility is EvidenceVisibility.DENY:
            return None
        representation, content = _signature_context(
            key[0], str(dep["signature"] or dep["qualname"])
        )
        tokens = estimate_tokens(content)
        if tokens <= 0 or tokens > remaining_tokens:
            return None
        return key, ContextItem(
            path=key[0],
            representation=representation,
            content=content,
            estimated_tokens=tokens,
            symbol=key[1],
            reason=reason,
        )

    def _context_add_dependency_evidence(
        self,
        hits: tuple[SearchHit, ...],
        state: _ContextItemState,
        metadata: _ContextPackMetadata,
    ) -> None:
        edges = self._context_edges(hits, metadata.stale)
        lexical = self._context_lexical_dependencies(edges)
        import_sites: dict[str, PythonImportSites] = {}
        for edge in edges:
            if state.used >= metadata.token_budget:
                break
            candidates, reason = self._context_dependency_candidates(
                edge, lexical, import_sites
            )
            for dep in candidates:
                admitted = self._context_dependency_item(
                    dep, reason, metadata.token_budget - state.used, state.seen
                )
                if admitted is None:
                    continue
                dep_key, item = admitted
                state.seen.add(dep_key)
                state.item_index[dep_key] = len(state.items)
                state.items.append(item)
                state.used += item.estimated_tokens
                break

    @staticmethod
    def _share_nested_python_source(
        state: _ContextItemState,
        selected: list[_SourceUpgrade],
        deferred: list[_SourceUpgrade],
    ) -> None:
        """Share exact nested bodies without displacing any earlier source choices."""
        saved = 0
        shown: list[_SourceUpgrade] = []
        # Inspect enclosing ranges first so references never point to a signature.
        for item in sorted(selected, key=lambda row: row.start):
            parent = next((row for row in shown if row.includes(item)), None)
            if (
                parent is None
                or item.cost <= 0
                or source_grammar(item.source.path) != "python"
            ):
                state.items[item.index] = item.source
                shown.append(item)
                continue
            state.items[item.index] = replace(
                item.original,
                reason=f"source included in items[{parent.index}]; {item.original.reason}",
            )
            saved += item.cost
        # Spend only the duplicate cost on already inspected, budget-blocked
        # ranges, in retrieval order. Never expand the original four-body cap.
        for item in deferred:
            if len(shown) >= _SOURCE_UPGRADE_LIMIT or not saved:
                break
            if item.cost <= saved and not any(
                other.includes(item) or item.includes(other) for other in shown
            ):
                state.items[item.index] = item.source
                shown.append(item)
                saved -= item.cost
        state.used -= saved

    def _context_upgrade_source_items(
        self,
        hits: tuple[SearchHit, ...],
        state: _ContextItemState,
        metadata: _ContextPackMetadata,
        ranked_count: int,
    ) -> None:
        query_tokens = {value.lower() for value in _WORD_RE.findall(metadata.query)}
        wants_tests = bool(query_tokens & {"test", "tests", "testing", "spec", "specs"})
        upgrade_hits = [
            (hit, hit.start_line, hit.end_line)
            for hit in hits
            if hit.qualname is not None
            and hit.signature is not None
            and hit.evidence_visibility is EvidenceVisibility.SOURCE
            and hit.start_line is not None
            and hit.end_line is not None
            and hit.score >= 45
            and ((not is_test_path(hit.path)) or wants_tests)
        ]
        upgrade_hits.sort(
            key=lambda item: (
                is_test_path(item[0].path) and not wants_tests,
                -item[0].score,
                item[0].path,
            )
        )
        selected: list[_SourceUpgrade] = []
        deferred: list[_SourceUpgrade] = []
        seen: set[int] = set()
        for hit, start, end in upgrade_hits:
            index = state.item_index.get((hit.path, hit.qualname))
            if index is None or index in seen:
                continue
            proposal = self._context_source_upgrade(
                hit, start, end, index, state.items[index]
            )
            if proposal is None:
                continue
            seen.add(index)
            if state.used + proposal.cost > metadata.token_budget:
                # A dependency-only signature cannot spend the source savings.
                if (
                    index < ranked_count
                    and proposal.cost <= metadata.token_budget
                    and source_grammar(hit.path) == "python"
                ):
                    deferred.append(proposal)
                continue
            selected.append(proposal)
            state.used += proposal.cost
            if len(selected) == _SOURCE_UPGRADE_LIMIT:
                break
        self._share_nested_python_source(state, selected, deferred)

    def _context_source_upgrade(
        self, hit: SearchHit, start: int, end: int, index: int, current: ContextItem
    ) -> _SourceUpgrade | None:
        try:
            # Native definitions supply their own source coordinates.
            locator = None if hit.kind == "native-definition" else hit.qualname
            body = self.source.slice(hit.path, start, end, qualname=locator)
        except (OSError, SourceSymbolNotFound, SourceRangeError):
            return None
        body_tokens = estimate_tokens(body)
        if not body or (
            current.representation != "signature-preview"
            and body_tokens <= current.estimated_tokens
        ):
            return None
        source = ContextItem(
            path=hit.path,
            representation="source-range",
            content=body,
            estimated_tokens=body_tokens,
            symbol=hit.qualname,
            reason=f"source upgrade after evidence; ranked relevance {hit.score:.1f}",
        )
        return _SourceUpgrade(index, start, end, current, source)

    def _context_items(
        self,
        hits: tuple[SearchHit, ...],
        metadata: _ContextPackMetadata,
    ) -> _ContextItemState:
        if metadata.level is ContextDisclosure.ORIENT:
            items, used = self._context_orientation_items(
                hits, token_budget=metadata.token_budget
            )
            return _ContextItemState(items, used, set(), {})
        items, used, seen, item_index = self._context_outline_items(
            hits, token_budget=metadata.token_budget
        )
        state = _ContextItemState(items, used, seen, item_index)
        ranked_count = len(items)
        if metadata.level in {ContextDisclosure.EVIDENCE, ContextDisclosure.SOURCE}:
            self._context_add_dependency_evidence(hits, state, metadata)
        if metadata.level is ContextDisclosure.SOURCE:
            self._context_upgrade_source_items(hits, state, metadata, ranked_count)
        return state

    def _context_pack_metadata(
        self,
        query: str,
        token_budget: int,
        level: ContextDisclosure,
        hits: tuple[SearchHit, ...],
    ) -> _ContextPackMetadata:
        best = hits[0].score if hits else 0.0
        confidence = (
            "high" if best >= 70 else "medium" if best >= 30 else "insufficient"
        )
        generation, identity_generation, stale = self.reads.generation_status()
        return _ContextPackMetadata(
            query=query,
            token_budget=token_budget,
            level=level,
            confidence=confidence,
            generation=generation,
            identity_generation=identity_generation,
            stale=stale,
        )

    def _context_impl(
        self,
        query: str,
        *,
        token_budget: int = 4000,
        limit: int = 30,
        disclosure: ContextDisclosure | str = ContextDisclosure.SOURCE,
    ) -> ContextPack:
        """Build one bounded context projection from a shared evidence base."""
        if token_budget < 128:
            raise ValueError("token budget must be at least 128")
        try:
            level = (
                disclosure
                if isinstance(disclosure, ContextDisclosure)
                else ContextDisclosure(disclosure)
            )
        except ValueError as exc:
            allowed = ", ".join(value.value for value in ContextDisclosure)
            raise ValueError(
                f"invalid context disclosure {disclosure!r}; expected one of: {allowed}"
            ) from exc

        hits = self.search.find(query, limit=limit)
        metadata = self._context_pack_metadata(query, token_budget, level, hits)
        if metadata.confidence == "insufficient":
            return ContextPack(
                query=query,
                budget=token_budget,
                disclosure=level,
                estimated_tokens=0,
                confidence=metadata.confidence,
                abstained=True,
                generation=metadata.generation,
                identity_generation=metadata.identity_generation,
                stale=metadata.stale,
                warnings=(
                    "retrieval confidence insufficient; repository context omitted",
                ),
            )

        action = self._context_action(
            query=query,
            token_budget=token_budget,
            limit=limit,
            level=level,
            generation=metadata.generation,
            hits=hits,
        )
        # Python call and import qualification consumes current source bytes
        # including re-exports outside the original set of retrieval hits.
        source_bound = level is ContextDisclosure.SOURCE or (
            level is ContextDisclosure.EVIDENCE
            and any(
                hit.qualname and source_grammar(hit.path) == "python"
                for hit in hits[:4]
            )
        )
        cache_allowed = metadata.stale is False or (
            metadata.stale is None and not source_bound
        )
        if cache_allowed:
            cached_pack = self._context_cached_pack(action, metadata)
            if cached_pack is not None:
                return cached_pack

        item_state = self._context_items(hits, metadata)

        freshness_warnings = self._context_freshness_warnings(metadata.stale)
        context_items = tuple(item_state.items)
        action_hash = None
        result_digest = None
        if cache_allowed:
            stored = self.cache.put(
                action,
                self._context_payload(
                    context_items,
                    estimated_tokens=item_state.used,
                    confidence=metadata.confidence,
                ),
            )
            action_hash = stored.action_hash
            result_digest = stored.result_digest.as_key()
        return ContextPack(
            query=query,
            budget=token_budget,
            disclosure=level,
            estimated_tokens=item_state.used,
            confidence=metadata.confidence,
            abstained=False,
            generation=self.store.generation(),
            identity_generation=metadata.identity_generation,
            stale=metadata.stale,
            cache_hit=False,
            context_action_hash=action_hash,
            context_result_digest=result_digest,
            items=context_items,
            warnings=freshness_warnings,
        )

    def _instruction_seed_paths(
        self,
        query: str,
        *,
        seed_limit: int,
    ) -> tuple[list[str], str]:
        try:
            rel = normalize_relative_path(query, allow_root=False)
        except ValueError:
            rel = None
        candidate = None if rel is None else self.workspace / rel
        if rel is not None and candidate is not None and candidate.exists():
            return [rel], "explicit-path"

        seed_paths: list[str] = []
        for hit in self.search.find_task(query, limit=seed_limit):
            if hit.path not in seed_paths:
                seed_paths.append(hit.path)
        return seed_paths, "task-retrieval"

    @decision_scoped
    def instruction_scope(
        self, query: str, *, seed_limit: int = 8
    ) -> dict[str, object]:
        """Compose selected instruction paths without moving retrieval into Source."""
        if seed_limit < 1:
            raise ValueError("seed_limit must be >= 1")
        self.reads.ready()
        paths, basis = self._instruction_seed_paths(query, seed_limit=seed_limit)
        return self.source.instruction_scope(paths, query=query, scope_source=basis)
