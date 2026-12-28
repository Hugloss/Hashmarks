from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import TYPE_CHECKING, cast

from hashmarks.ownership_decision import (
    OwnershipDecisionState,
    ownership_authority_contract,
    ownership_candidate_path,
    ownership_decision_trace,
    project_owner_candidate,
)
from hashmarks.records import EvidenceVisibility

from .model import SearchHit
from .ownership_candidate_evidence import OwnershipCandidateEvidenceMixin
from .ownership_candidate_resolution import OwnershipCandidateResolutionMixin
from .query_primitives import (
    _TASK_STOPWORDS,
    _has_structural_term,
    _python_identifier_aliases,
    _query_terms,
    _task_identifiers,
    _task_words,
)
from .repository_domains import RepositoryDomain, classify_repository_path
from .task_action_types import (
    _TaskActionAmbiguityPayloadState,
    _TaskActionDiscriminationState,
    _TaskActionExactIdentifierEvidence,
    _TaskActionProjectionState,
)
from .task_evidence_contract import read_task_candidate

if TYPE_CHECKING:
    from .ownership_graph import RepositoryOwnership
    from .ownership_relation_types import (
        StructuralOwnerCandidate,
        StructuralOwnerResolution,
    )
    from .task_evidence_types import (
        TaskActionBounds,
        TaskActionOwnershipFields,
        TaskAmbiguity,
    )

_EXACT_IDENTIFIER_INDEX_LIMIT = 1024


class OwnershipCandidatesMixin(
    OwnershipCandidateResolutionMixin, OwnershipCandidateEvidenceMixin
):
    def _task_action_discrimination_state(
        self, task: str, rows: Sequence[dict[str, object]]
    ) -> _TaskActionDiscriminationState:
        task_terms = [
            value.lower()
            for value in _task_words(task)
            if len(value) >= 4 and value.lower() not in _TASK_STOPWORDS
        ]
        row_text = {id(row): self._task_action_discrimination_text(row) for row in rows}
        term_rows = {
            term: sum(term in text for text in row_text.values()) for term in task_terms
        }
        return _TaskActionDiscriminationState(
            task_terms=task_terms, row_text=row_text, term_rows=term_rows
        )

    def _task_action_discrimination_text(self, row: dict[str, object]) -> str:
        if TYPE_CHECKING:
            self = cast("RepositoryOwnership", self)
        metadata = " ".join(
            str(row.get(key) or "").lower()
            for key in ("path", "name", "qualname", "signature")
        )
        symbols = " ".join(
            " ".join(
                str(symbol.get(key) or "").lower()
                for key in ("name", "qualname", "signature")
            )
            for symbol in self.reads.symbols_for_path(str(row.get("path") or ""))
        )
        return f"{metadata} {symbols}"

    def _task_action_row_text(
        self, row: dict[str, object], state: _TaskActionDiscriminationState
    ) -> str:
        cached = state.row_text.get(id(row))
        if cached is not None:
            return cached
        text = self._task_action_discrimination_text(row)
        state.row_text[id(row)] = text
        return text

    def _task_action_specificity(
        self, row: dict[str, object], state: _TaskActionDiscriminationState
    ) -> float:
        text = self._task_action_row_text(row, state)
        return sum(
            1.0 / state.term_rows[term]
            for term in state.task_terms
            if state.term_rows[term] and term in text
        )

    def _has_distinctive_task_anchor(
        self, row: dict[str, object], state: _TaskActionDiscriminationState
    ) -> bool:
        text = self._task_action_row_text(row, state)
        return any(
            term in text and state.term_rows.get(term, 0) <= 8
            for term in state.task_terms
        )

    def _has_identifier_anchor(
        self,
        row: dict[str, object],
        state: _TaskActionDiscriminationState,
        verification_anchor_tokens: Sequence[str],
    ) -> bool:
        if not verification_anchor_tokens:
            return False
        text = self._task_action_row_text(row, state)
        return self._identifier_anchor_count(text, verification_anchor_tokens) > 0

    def _task_action_specific_test_candidate(
        self,
        rows: Sequence[dict[str, object]],
        discrimination: _TaskActionDiscriminationState,
    ) -> dict[str, object] | None:
        candidates = [
            row
            for row in rows
            if self._has_distinctive_task_anchor(row, discrimination)
            and RepositoryDomain.TEST.value in cast("Sequence[str]", row["domains"])
        ]
        if not candidates:
            return None
        return max(
            candidates,
            key=lambda row: (
                self._task_action_specificity(row, discrimination),
                -int(cast("int | str", row.get("canonical_rank") or 10_000)),
            ),
        )

    def _task_action_structural_start_rows(
        self,
        task: str,
        rows: Sequence[dict[str, object]],
        discrimination: _TaskActionDiscriminationState,
    ) -> list[tuple[dict[str, object], list[str]]]:
        """Nominate visible retrieved paths by normalized path/symbol terms."""
        exact_terms = self._task_action_exact_identifier_terms(task)
        task_terms = {
            term
            for term in _query_terms(task)
            if len(term) >= 4 and term not in _TASK_STOPWORDS
        }
        starts: list[tuple[dict[str, object], list[str]]] = []
        for row in rows:
            domains = set(cast("Sequence[str]", row.get("domains") or ()))
            if not (
                {RepositoryDomain.SOURCE.value, RepositoryDomain.TEST.value} & domains
            ):
                continue
            text = self._task_action_row_text(row, discrimination)
            matched = (
                [term for term in exact_terms if _has_structural_term(text, term)]
                if exact_terms
                else sorted(task_terms.intersection(_query_terms(text)))
            )
            if matched:
                starts.append((row, matched))
        return starts

    def _task_action_local_island(
        self, task: str, hits: Sequence[SearchHit], limit: int
    ) -> bool:
        if TYPE_CHECKING:
            self = cast("RepositoryOwnership", self)
        island_paths = [
            hit.path
            for hit in self.search._task_local_lexical_island_hits(task, limit=limit)
        ]
        return bool(island_paths) and island_paths == [hit.path for hit in hits]

    @staticmethod
    def _task_action_is_go_package_row(
        row: dict[str, object], verify_parent: Path
    ) -> bool:
        path = str(row.get("path") or "")
        return (
            path.endswith(".go")
            and not path.endswith("_test.go")
            and Path(path).parent == verify_parent
        )

    @classmethod
    def _task_action_go_package_rows(
        cls, verify_path: str, rows: Sequence[dict[str, object]]
    ) -> list[dict[str, object]]:
        if not verify_path.endswith("_test.go"):
            return []
        verify_parent = Path(verify_path).parent
        return [
            row
            for row in rows
            if cls._task_action_is_go_package_row(row, verify_parent)
        ]

    def _task_action_go_specific_entry(
        self,
        package_rows: Sequence[dict[str, object]],
        discrimination: _TaskActionDiscriminationState,
    ) -> dict[str, object] | None:
        specific_rows = [
            row
            for row in package_rows
            if self._task_action_specificity(row, discrimination) > 0.0
        ]
        if not specific_rows:
            return None
        return max(
            specific_rows,
            key=lambda row: (
                self._task_action_specificity(row, discrimination),
                -int(cast("int | str", row.get("canonical_rank") or 10_000)),
            ),
        )

    def _task_action_go_entry(
        self,
        verify_path: str,
        rows: Sequence[dict[str, object]],
        discrimination: _TaskActionDiscriminationState,
        task_local_island: bool,
    ) -> dict[str, object] | None:
        package_rows = self._task_action_go_package_rows(verify_path, rows)
        go_entry = self._task_action_go_specific_entry(package_rows, discrimination)
        if go_entry is None and len(package_rows) == 1 and task_local_island:
            return package_rows[0]
        return go_entry

    def _task_action_projected_owner_row(
        self,
        owner_path: str,
        resolved: Mapping[str, object],
        rows: list[dict[str, object]],
        limit: int,
    ) -> dict[str, object]:
        if TYPE_CHECKING:
            self = cast("RepositoryOwnership", self)
        existing = next(
            (row for row in rows if str(row.get("path")) == owner_path),
            None,
        )
        if existing is not None:
            return existing
        file_row = self.reads.file_row(owner_path)
        # A bounded file relationship nominates a path, not a declaration.
        # Selecting the file's first symbol would manufacture symbol authority
        # unrelated to the relationship that produced this candidate.
        projected = {
            "path": owner_path,
            "canonical_rank": limit + int(cast("int | str", resolved["depth"])),
            "canonical_score": 0.0,
            "domains": [
                domain.value for domain in classify_repository_path(owner_path)
            ],
            "roles": ["edit", "related"],
            "name": None,
            "qualname": None,
            "signature": None,
            "start_line": None,
            "end_line": None,
            "evidence_visibility": (
                str(file_row["evidence_visibility"])
                if file_row is not None
                else EvidenceVisibility.SOURCE.value
            ),
            "structural_projection": True,
        }
        rows.append(projected)
        return projected

    @staticmethod
    def _task_action_structural_owner_evidence(
        resolved: StructuralOwnerCandidate, owner_path: str
    ) -> StructuralOwnerResolution:
        return {
            **resolved,
            "selected": owner_path,
            "authority_admissible": False,
            "authority_reason": "bounded-structural-candidate-only",
            "secret_knowledge_used": False,
            "effect": "repository-owner-projection-only",
            "consumer_action": "external",
        }

    def _task_action_current_edit_has_identifier_anchor(
        self,
        edit: dict[str, object] | None,
        discrimination: _TaskActionDiscriminationState,
        verification_anchor_tokens: Sequence[str],
    ) -> bool:
        return bool(
            isinstance(edit, dict)
            and self._has_identifier_anchor(
                edit, discrimination, verification_anchor_tokens
            )
        )

    @staticmethod
    def _task_action_should_promote_contract_surface(
        current_edit_has_identifier_anchor: bool,
        explicit_policy_surface: bool,
        explicit_architecture_contract: bool,
        cue_words: set[str],
        strong_config_cues: set[str],
        authority_cues: set[str],
    ) -> bool:
        explicit_policy_config_surface = bool(
            explicit_policy_surface and cue_words.intersection(strong_config_cues)
        )
        return bool(
            explicit_architecture_contract
            or explicit_policy_config_surface
            or (
                cue_words.intersection(authority_cues)
                and not current_edit_has_identifier_anchor
            )
        )

    @staticmethod
    def _task_action_contract_edit_candidate(
        rows: Sequence[dict[str, object]], failed: set[str]
    ) -> dict[str, object] | None:
        return next(
            (
                row
                for row in rows
                if "contract" in cast("Sequence[str]", row["roles"])
                and RepositoryDomain.DOC.value
                not in cast("Sequence[str]", row["domains"])
                and RepositoryDomain.TEST.value
                not in cast("Sequence[str]", row["domains"])
                and not str(row["path"]).lower().startswith("benchmarks/")
                and str(row["path"]) not in failed
            ),
            None,
        )

    @staticmethod
    def _task_action_locality_parts(path: str) -> set[str]:
        generic = {
            "src",
            "tests",
            "test",
            "checks",
            "frontend",
            "backend",
            "lib",
            "app",
        }
        return {
            part.lower()
            for part in Path(path).parent.parts
            if part.lower() not in generic
        }

    @staticmethod
    def _task_action_paths(
        edit: dict[str, object] | None,
        verify: dict[str, object] | None,
    ) -> list[str]:
        return [
            str(row.get("path") or "")
            for row in (edit, verify)
            if isinstance(row, dict) and row.get("path")
        ]

    @classmethod
    def _task_action_contract_is_local(
        cls,
        contract: dict[str, object],
        edit: dict[str, object] | None,
        verify: dict[str, object] | None,
    ) -> bool:
        contract_path = str(contract.get("path") or "")
        action_paths = cls._task_action_paths(edit, verify)
        if contract_path in action_paths:
            return True
        contract_parts = cls._task_action_locality_parts(contract_path)
        action_parts = set().union(
            *(cls._task_action_locality_parts(path) for path in action_paths)
        )
        return bool(contract_parts.intersection(action_parts))

    def _task_action_verification_projection_row(
        self,
        selected_path: str,
        rows: list[dict[str, object]],
        limit: int,
    ) -> dict[str, object]:
        if TYPE_CHECKING:
            self = cast("RepositoryOwnership", self)
        existing = next(
            (row for row in rows if str(row.get("path") or "") == selected_path),
            None,
        )
        if existing is not None:
            return existing
        file_row = self.reads.file_row(selected_path)
        # Python node identity comes from the qualified reference below.
        symbols = (
            ()
            if selected_path.endswith(".py")
            else self.reads.symbols_for_path(selected_path)
        )
        symbol = symbols[0] if symbols else {}
        projected = {
            "path": selected_path,
            "canonical_rank": limit + 1,
            "canonical_score": 0.0,
            "domains": [
                domain.value for domain in classify_repository_path(selected_path)
            ],
            "roles": ["verify"],
            "name": symbol.get("name"),
            "qualname": symbol.get("qualname"),
            "signature": symbol.get("signature"),
            "start_line": symbol.get("start_line"),
            "end_line": symbol.get("end_line"),
            "evidence_visibility": (
                str(file_row["evidence_visibility"])
                if file_row is not None
                else EvidenceVisibility.SOURCE.value
            ),
            "verification_projection": True,
        }
        rows.append(projected)
        return projected

    def _task_action_verification_test_symbol(
        self, row: dict[str, object], selected_verification: Mapping[str, object]
    ) -> dict[str, object]:
        if TYPE_CHECKING:
            self = cast("RepositoryOwnership", self)
        test_symbol = selected_verification.get("test_symbol")
        path = str(row["path"])
        if not path.endswith(".py"):
            return (
                {**row, "verification_test_symbol": test_symbol} if test_symbol else row
            )
        if test_symbol is not None and test_symbol == row.get("qualname"):
            return {**row, "verification_test_symbol": test_symbol}
        candidates = (
            self.reads.symbols_for_path(path) if isinstance(test_symbol, str) else ()
        )
        symbol = next(
            (symbol for symbol in candidates if symbol.get("qualname") == test_symbol),
            {},
        )
        return {
            **row,
            **{
                key: symbol.get(key)
                for key in ("name", "qualname", "start_line", "end_line", "signature")
            },
            "verification_test_symbol": symbol.get("qualname"),
        }

    def _task_action_finalize_verification_selection(
        self,
        selected_verification: object,
        rows: list[dict[str, object]],
        limit: int,
    ) -> dict[str, object] | None:
        if not isinstance(selected_verification, dict):
            return None
        selected_path = str(selected_verification.get("path") or "")
        if not selected_path:
            return None
        selected_row = self._task_action_verification_projection_row(
            selected_path, rows, limit
        )
        return self._task_action_verification_test_symbol(
            selected_row, selected_verification
        )

    @classmethod
    def _task_action_exact_identifier_terms(cls, task: str) -> list[str]:
        """Return explicit identifier references without promoting generic task words."""
        qualified: list[str] = []
        standalone: list[str] = []
        for token in _task_identifiers(task):
            if "." in token:
                qualified.append(token)
            elif cls._is_task_identifier_anchor(token):
                standalone.append(token)
        return list(dict.fromkeys(value.lower() for value in [*qualified, *standalone]))

    def _task_action_reference_backed_source_projection(
        self,
        row: Mapping[str, object],
        symbol_names: set[str],
    ) -> dict[str, object] | None:
        """Recover exact source ownership only from existing import authority.

        A path-shaped test name is not enough to grant edit authority.  When a
        row is both TEST and SOURCE, a non-test source import must resolve
        uniquely back to that exact path through the existing import-owner
        resolver.  This keeps ordinary tests verification-only while allowing
        production modules such as qualification helpers to prove their actual
        implementation role.
        """
        if TYPE_CHECKING:
            self = cast("RepositoryOwnership", self)
        path = str(row.get("path") or "")
        domains = set(map(str, cast("Sequence[str]", row.get("domains") or ())))
        if (
            not path
            or RepositoryDomain.TEST.value not in domains
            or RepositoryDomain.SOURCE.value not in domains
            or not symbol_names
        ):
            return None
        refs = self.reads.refs_many(sorted(symbol_names), limit_per_target=128)
        for symbol_name in sorted(symbol_names):
            for ref in refs.get(symbol_name, ()):
                source_path = self._task_action_proven_source_import(ref, path)
                if source_path is not None:
                    roles = list(
                        dict.fromkeys(
                            [*cast("Sequence[str]", row.get("roles") or ()), "edit"]
                        )
                    )
                    return {
                        **row,
                        "roles": roles,
                        "reference_backed_source_projection": True,
                        "reference_backed_source_path": source_path,
                    }
        return None

    def _task_action_proven_source_import(
        self, ref: Mapping[str, object], owner_path: str
    ) -> str | None:
        if TYPE_CHECKING:
            self = cast("RepositoryOwnership", self)
        if str(ref.get("kind") or "") != "import":
            return None
        source_path = str(ref.get("path") or "")
        target = str(ref.get("target") or "")
        if not source_path or not target or source_path == owner_path:
            return None
        source_domains = set(classify_repository_path(source_path))
        if (
            RepositoryDomain.TEST in source_domains
            or RepositoryDomain.SOURCE not in source_domains
        ):
            return None
        owners, ambiguous = self.imports._resolve_import_owner_evidence(
            source_path, target
        )
        if not ambiguous and list(dict.fromkeys(owners)) == [owner_path]:
            return source_path
        return None

    def _task_action_exact_identifier_terms_evidence(
        self,
        task: str,
        failed: set[str],
    ) -> tuple[set[str], tuple[str, ...]]:
        """Return admitted exact terms without strengthening generic-name bounds."""
        if TYPE_CHECKING:
            self = cast("RepositoryOwnership", self)
        terms = set(self._task_action_exact_identifier_terms(task))
        explicit = bool(terms)
        plain_tokens = {
            token.lower()
            for token in _task_identifiers(task)
            if "." not in token
            and len(token) >= 4
            and token.lower() not in _TASK_STOPWORDS
        }
        indexed, complete = self._task_action_exact_symbol_index_window(
            tuple(sorted(plain_tokens))
        )
        indexed_file_rows = self.reads.file_rows(
            str(symbol.get("path") or "") for symbol in indexed
        )
        exact_paths: dict[str, set[str]] = {}
        for symbol in indexed:
            path = str(symbol.get("path") or "")
            name = str(symbol.get("name") or "").lower()
            if name not in plain_tokens or not path or path in failed:
                continue
            file_row = indexed_file_rows.get(path)
            if file_row is None or (
                str(file_row.get("evidence_visibility") or "")
                == EvidenceVisibility.DENY.value
            ):
                continue
            domains = classify_repository_path(path)
            if RepositoryDomain.TEST in domains or not {
                RepositoryDomain.SOURCE,
                RepositoryDomain.SCRIPT,
            }.intersection(domains):
                continue
            exact_paths.setdefault(name, set()).add(path)
        terms.update(token for token, paths in exact_paths.items() if len(paths) > 1)
        reasons = (
            ("plain-ambiguity-symbol-index-limit",)
            if not explicit and not complete
            else ()
        )
        return terms, reasons

    @staticmethod
    def _task_action_path_module_aliases(path: str) -> set[str]:
        module_parts = Path(path).with_suffix("").parts
        aliases = {Path(path).stem.lower()}
        aliases.update(
            ".".join(part.lower() for part in module_parts[index:])
            for index in range(len(module_parts))
        )
        return {alias for alias in aliases if alias}

    def _task_action_index_projection(
        self,
        symbol: Mapping[str, object],
        failed: set[str],
        canonical_rank: int,
        projection_flag: str,
    ) -> dict[str, object] | None:
        if TYPE_CHECKING:
            self = cast("RepositoryOwnership", self)
        path = str(symbol.get("path") or "")
        if not path or path in failed:
            return None
        domains = [domain.value for domain in classify_repository_path(path)]
        if (
            RepositoryDomain.SOURCE.value not in domains
            and RepositoryDomain.SCRIPT.value not in domains
        ):
            return None
        file_row = self.reads.file_row(path)
        if not isinstance(file_row, Mapping) or (
            str(file_row.get("evidence_visibility") or "")
            == EvidenceVisibility.DENY.value
        ):
            return None
        return {
            "path": path,
            "canonical_rank": canonical_rank,
            "canonical_score": 0.0,
            "domains": domains,
            "roles": ["edit", "related"],
            "name": symbol.get("name"),
            "qualname": symbol.get("qualname"),
            "signature": symbol.get("signature"),
            "start_line": symbol.get("start_line"),
            "end_line": symbol.get("end_line"),
            "evidence_visibility": str(file_row["evidence_visibility"]),
            "exact_identifier_projection": True,
            projection_flag: True,
        }

    def _task_action_matching_qualified_identifiers(
        self,
        path: str,
        symbol: Mapping[str, object],
        qualified_terms: Sequence[str],
        python_aliases: tuple[str, ...] = (),
    ) -> set[str]:
        if TYPE_CHECKING:
            self = cast("RepositoryOwnership", self)
        if not qualified_terms:
            return set()
        # A module prefix cannot stand in for a missing enclosing class.
        # Repeated declarations share a spelling but keep distinct indexed IDs.
        identity = str(symbol.get("qualname") or symbol.get("name") or "")
        identity = identity.partition("@L")[0].lower()
        module_aliases = self._task_action_path_module_aliases(path)
        file_row = self.reads.file_row(path)
        module_name = (
            str(file_row.get("module_name") or "").lower()
            if isinstance(file_row, Mapping)
            else ""
        )
        if module_name:
            module_parts = module_name.split(".")
            module_aliases.update(
                ".".join(module_parts[index:]) for index in range(len(module_parts))
            )
        if python_aliases and file_row and file_row.get("language") == "python":
            qualified_terms = (*qualified_terms, *python_aliases)
        accepted = {identity}
        accepted.update(f"{alias}.{identity}" for alias in module_aliases)
        return accepted.intersection(qualified_terms)

    def _task_action_python_path(self, path: str) -> bool:
        if TYPE_CHECKING:
            self = cast("RepositoryOwnership", self)
        row = self.reads.file_row(path)
        return row is not None and row.get("language") == "python"

    def _task_action_exact_symbol_index_window(
        self,
        names: Sequence[str],
    ) -> tuple[list[dict[str, object]], bool]:
        if TYPE_CHECKING:
            self = cast("RepositoryOwnership", self)
        if not names:
            return [], True
        probe = self.reads.exact_symbol_candidates(
            names, limit=_EXACT_IDENTIFIER_INDEX_LIMIT + 1
        )
        return (
            list(probe[:_EXACT_IDENTIFIER_INDEX_LIMIT]),
            len(probe) <= _EXACT_IDENTIFIER_INDEX_LIMIT,
        )

    def _task_action_import_spellings(
        self, terms: Sequence[str], python_aliases: Mapping[str, str]
    ) -> tuple[str, ...]:
        """Resolve Python exports with the names recorded by the parser."""
        if TYPE_CHECKING:
            self = cast("RepositoryOwnership", self)
        spellings = dict.fromkeys(terms)
        for literal, canonical in python_aliases.items():
            raw_paths = self.reads.module_paths(literal.rsplit(".", 1)[0])
            if all(self._task_action_python_path(path) for path in raw_paths):
                spellings.pop(literal, None)
            paths = self.reads.module_paths(canonical.rsplit(".", 1)[0])
            if any(self._task_action_python_path(path) for path in paths):
                spellings[canonical] = None
        return tuple(spellings)

    def _task_action_qualified_identifier_index_evidence(
        self,
        qualified_terms: Sequence[str],
        failed: set[str],
        *,
        canonical_rank: int,
        task: str = "",
    ) -> tuple[list[dict[str, object]], bool]:
        """Recover explicit qualified symbols without strengthening a hit bound."""
        python_aliases = _python_identifier_aliases(task, set(qualified_terms))
        terminal_names = tuple(
            dict.fromkeys(
                term.rsplit(".", 1)[-1].lower()
                for term in (*qualified_terms, *python_aliases.values())
                if "." in term
            )
        )
        indexed, complete = self._task_action_exact_symbol_index_window(terminal_names)
        candidates: list[dict[str, object]] = []
        seen: set[tuple[str, str]] = set()
        direct_terms: set[str] = set()
        import_complete = True
        for symbol in indexed:
            path = str(symbol.get("path") or "")
            matched_terms = self._task_action_matching_qualified_identifiers(
                path, symbol, qualified_terms, tuple(python_aliases.values())
            )
            if not matched_terms:
                continue
            candidate = self._task_action_index_projection(
                symbol,
                failed,
                canonical_rank,
                "qualified_identifier_index_projection",
            )
            if candidate is None:
                continue
            key = (
                path,
                str(symbol.get("qualname") or symbol.get("name") or ""),
            )
            if key in seen:
                continue
            seen.add(key)
            direct_terms.update(matched_terms)
            candidates.append(candidate)
        for term in self._task_action_import_spellings(qualified_terms, python_aliases):
            candidate, resolved = self._task_action_qualified_import_candidate(
                term, failed, canonical_rank, direct=term in direct_terms
            )
            import_complete &= resolved
            if candidate is None:
                continue
            key = (
                str(candidate.get("path") or ""),
                str(candidate.get("qualname") or candidate.get("name") or ""),
            )
            if key not in seen:
                seen.add(key)
                candidates.append(candidate)
        return candidates, complete and import_complete

    def _task_action_qualified_import_candidate(
        self,
        term: str,
        failed: set[str],
        canonical_rank: int,
        *,
        direct: bool,
    ) -> tuple[dict[str, object] | None, bool]:
        """Follow one explicit module export through the bounded import owner."""
        if TYPE_CHECKING:
            self = cast("RepositoryOwnership", self)
        if direct:
            return None, True
        module, exported_name = term.rsplit(".", 1)
        facades = self.reads.module_paths(module)
        if not facades:
            return None, True
        if len(facades) != 1:
            return None, False
        facade = facades[0]
        owners, unresolved = self.imports._resolve_import_owner_evidence(facade, term)
        if unresolved:
            return None, False
        leaves = [path for path in owners if path != facade]
        if len(leaves) != 1:
            return None, False
        symbol = next(
            (
                row
                for row in self.reads.symbols_for_path(leaves[0])
                if str(row.get("name") or "").lower() == exported_name.lower()
            ),
            None,
        )
        candidate = (
            self._task_action_index_projection(
                symbol, failed, canonical_rank, "qualified_import_owner_projection"
            )
            if symbol is not None
            else None
        )
        return candidate, candidate is not None

    def _task_action_plain_identifier_index_evidence(
        self,
        terms: set[str],
        failed: set[str],
        *,
        canonical_rank: int,
        python_aliases: tuple[str, ...] = (),
    ) -> tuple[list[dict[str, object]], bool]:
        """Recover exact identifiers without letting a bound prove uniqueness."""
        plain_terms = tuple(
            sorted(term for term in (*terms, *python_aliases) if "." not in term)
        )
        indexed, complete = self._task_action_exact_symbol_index_window(plain_terms)
        candidates: list[dict[str, object]] = []
        seen: set[tuple[str, str]] = set()
        for symbol in indexed:
            path = str(symbol.get("path") or "")
            name = str(symbol.get("name") or "").lower()
            qualname = str(symbol.get("qualname") or "").lower()
            if terms.isdisjoint((name, qualname)) and not (
                (name in python_aliases or qualname in python_aliases)
                and self._task_action_python_path(path)
            ):
                continue
            candidate = self._task_action_index_projection(
                symbol,
                failed,
                canonical_rank,
                "plain_identifier_index_projection",
            )
            if candidate is None:
                continue
            if RepositoryDomain.TEST.value in cast(
                "Sequence[str]", candidate["domains"]
            ):
                projected = self._task_action_reference_backed_source_projection(
                    candidate,
                    {str(symbol.get("name") or "")},
                )
                if projected is None:
                    continue
                candidate = projected
            key = (
                path,
                str(symbol.get("qualname") or symbol.get("name") or ""),
            )
            if key in seen:
                continue
            seen.add(key)
            candidates.append(candidate)
        return candidates, complete

    def _task_action_qualified_identifier_index_candidates(
        self,
        qualified_terms: Sequence[str],
        failed: set[str],
        *,
        canonical_rank: int,
    ) -> list[dict[str, object]]:
        candidates, _complete = self._task_action_qualified_identifier_index_evidence(
            qualified_terms,
            failed,
            canonical_rank=canonical_rank,
        )
        return candidates

    def _task_action_plain_identifier_index_candidates(
        self,
        terms: set[str],
        failed: set[str],
        *,
        canonical_rank: int,
    ) -> list[dict[str, object]]:
        candidates, _complete = self._task_action_plain_identifier_index_evidence(
            terms,
            failed,
            canonical_rank=canonical_rank,
        )
        return candidates

    def _task_action_exact_index_evidence(
        self,
        task: str,
        terms: set[str],
        qualified_terms: Sequence[str],
        failed: set[str],
        *,
        canonical_rank: int,
    ) -> _TaskActionExactIdentifierEvidence:
        aliases = _python_identifier_aliases(
            task, {term for term in terms if "." not in term}
        )
        qualified, qualified_complete = (
            self._task_action_qualified_identifier_index_evidence(
                qualified_terms,
                failed,
                canonical_rank=canonical_rank,
                task=task,
            )
        )
        plain, plain_complete = self._task_action_plain_identifier_index_evidence(
            terms,
            failed,
            canonical_rank=canonical_rank,
            python_aliases=tuple(aliases.values()),
        )
        reasons = tuple(
            reason
            for complete, reason in (
                (qualified_complete, "qualified-exact-symbol-index-limit"),
                (plain_complete, "plain-exact-symbol-index-limit"),
            )
            if not complete
        )
        return _TaskActionExactIdentifierEvidence(
            candidates=[*qualified, *plain],
            search_complete=not reasons,
            bound_reasons=reasons,
        )

    @classmethod
    def _task_action_requested_edit_span(cls, task: str) -> str:
        """Return the bounded request span that names the edit surface."""
        original = task
        task = re.sub(
            r"^\s*with\s+.+?,\s*(?=(?:fix|change|update|replace|edit|modify)\b)",
            "",
            task,
            flags=re.IGNORECASE,
        )
        dependency_first = re.match(
            r"^\s*(?:use|call|apply)\s+.+?\s+(?:in|from|inside|within)\s+(.+)$",
            task,
            flags=re.IGNORECASE,
        )
        dependency_tail = re.search(
            r"\s(?:so|when|using|with|by|via|through|to use|to call)\s",
            task,
            flags=re.IGNORECASE,
        )
        span = (
            dependency_first.group(1)
            if dependency_first
            else task[: dependency_tail.start()]
            if dependency_tail
            else task
        )
        # A dependency cannot supply the edit owner when a different identifier
        # is requested, even if only that dependency exists in the index.
        if span != original and cls._task_action_exact_identifier_terms(span):
            return span
        return original

    def _task_action_exact_identifier_edit_candidates(
        self,
        task: str,
        rows: Sequence[dict[str, object]],
        failed: set[str],
    ) -> _TaskActionExactIdentifierEvidence:
        """Project exact active source symbols already present in canonical task rows.

        This is discrimination only: it neither discovers new paths nor reranks
        canonical retrieval. Test-only, failed, lexical/comment-only,
        and merely substring-related evidence cannot become exact edit authority.
        """
        if TYPE_CHECKING:
            self = cast("RepositoryOwnership", self)
        task = self._task_action_requested_edit_span(task)
        terms, term_bound_reasons = self._task_action_exact_identifier_terms_evidence(
            task, failed
        )
        qualified_terms = tuple(
            dict.fromkeys(
                value.lower() for value in _task_identifiers(task) if "." in value
            )
        )
        # A plain method name can still be an exact identifier even when it lacks
        # underscore/case cues (for example ``close`` or ``resolve``).  Promote
        # such a token only as an ambiguity signal when canonical retrieval
        # already contains at least two live source definitions with that exact
        # symbol name.  This adds no discovery/ranking authority and prevents
        # lexical order from manufacturing a unique edit owner.
        if not terms:
            return _TaskActionExactIdentifierEvidence(
                [],
                not term_bound_reasons,
                term_bound_reasons,
            )
        candidates: list[dict[str, object]] = []
        for row in rows:
            path = str(row.get("path") or "")
            if not path or path in failed:
                continue
            matches = [
                symbol
                for symbol in self.reads.symbols_for_path(path)
                if str(symbol.get("name") or "").lower() in terms
                or str(symbol.get("qualname") or "").lower() in terms
                or self._task_action_matching_qualified_identifiers(
                    path, symbol, qualified_terms
                )
            ]
            if not matches:
                continue
            candidate_row = row
            if "edit" not in cast(
                "Sequence[str]", row.get("roles", [])
            ) or RepositoryDomain.TEST.value in cast(
                "Sequence[str]", row.get("domains", [])
            ):
                symbol_names = {
                    str(symbol.get("name") or "")
                    for symbol in matches
                    if symbol.get("name")
                }
                candidate_row = self._task_action_reference_backed_source_projection(
                    row, symbol_names
                )
                if candidate_row is None:
                    continue
            symbol = max(
                matches,
                key=lambda value: (
                    str(value.get("qualname") or "").lower() in terms,
                    str(value.get("name") or "").lower() in terms,
                    "." in str(value.get("qualname") or ""),
                    -int(cast("int | str", value.get("start_line") or 0)),
                ),
            )
            candidates.append(
                {
                    **candidate_row,
                    "name": symbol.get("name"),
                    "qualname": symbol.get("qualname"),
                    "signature": symbol.get("signature"),
                    "start_line": symbol.get("start_line"),
                    "end_line": symbol.get("end_line"),
                    "exact_identifier_projection": True,
                }
            )
        projection_rank = (
            max(
                (
                    int(cast("int | str", row.get("canonical_rank") or 0))
                    for row in rows
                ),
                default=0,
            )
            + 1
        )
        indexed_evidence = self._task_action_exact_index_evidence(
            task,
            terms,
            qualified_terms,
            failed,
            canonical_rank=projection_rank,
        )
        existing = {
            (
                str(row.get("path") or ""),
                str(row.get("qualname") or row.get("name") or ""),
            )
            for row in candidates
        }
        candidates.extend(
            row
            for row in indexed_evidence.candidates
            if (
                str(row.get("path") or ""),
                str(row.get("qualname") or row.get("name") or ""),
            )
            not in existing
        )
        bound_reasons = (*term_bound_reasons, *indexed_evidence.bound_reasons)
        return _TaskActionExactIdentifierEvidence(
            candidates=candidates,
            search_complete=not bound_reasons,
            bound_reasons=bound_reasons,
        )

    def _task_action_structural_exact_identifier_owner(
        self,
        resolved: StructuralOwnerCandidate,
        exact_identifier_edits: Sequence[Mapping[str, object]],
    ) -> str | None:
        """Return a structurally selected duplicate only with exact import proof.

        Multiple task-local exact symbols are ambiguous by default.  Existing
        structural evidence may narrow them only when the final ownership hop is
        backed by one non-ambiguous exact import identity for the selected symbol.
        A facade/re-export therefore remains ambiguous: its resolver frontier
        contains both the facade and implementation owner rather than one exact
        source path.
        """
        if TYPE_CHECKING:
            self = cast("RepositoryOwnership", self)
        selected_path = str(resolved.get("path") or "")
        source_path = str(resolved.get("source_path") or "")
        if not selected_path or not source_path:
            return None
        selected = next(
            (
                row
                for row in exact_identifier_edits
                if str(row.get("path") or "") == selected_path
            ),
            None,
        )
        if selected is None:
            return None
        symbol_names = {
            str(selected.get(key) or "").rsplit(".", 1)[-1]
            for key in ("name", "qualname")
            if selected.get(key)
        }
        if not symbol_names:
            return None
        # JS/TS structural ownership already carries adapter-backed exact module
        # resolution.  Preserve that language-native proof when its final hop is
        # the exact source -> selected import edge.  Python continues through the
        # import-owner frontier below so facade/re-export ambiguity stays closed.
        if self._task_action_polyglot_import_proves_owner(
            resolved, source_path, selected_path
        ) or self._task_action_python_import_proves_owner(
            source_path, selected_path, symbol_names
        ):
            return selected_path
        return None

    @staticmethod
    def _task_action_polyglot_import_proves_owner(
        resolved: StructuralOwnerCandidate, source_path: str, selected_path: str
    ) -> bool:
        source_suffix = Path(source_path).suffix.lower()
        corroboration = set(resolved["corroboration"])
        owner_path = resolved["owner_path"]
        if (
            source_suffix in {".go", ".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx"}
            and "exact-module-resolution" in corroboration
            and owner_path
        ):
            final_hop = owner_path[-1]
            return (
                final_hop["from"] == source_path
                and final_hop["to"] == selected_path
                and final_hop["relation"] == "imports"
            )
        return False

    def _task_action_python_import_proves_owner(
        self, source_path: str, selected_path: str, symbol_names: set[str]
    ) -> bool:
        if TYPE_CHECKING:
            self = cast("RepositoryOwnership", self)
        for edge in self.store.edges_from(source_path):
            if str(edge.get("kind") or "") != "import":
                continue
            if str(edge.get("target_short") or "") not in symbol_names:
                continue
            target = str(edge.get("target") or "")
            if not target:
                continue
            owners, ambiguous = self.imports._resolve_import_owner_evidence(
                source_path, target
            )
            if not ambiguous and list(dict.fromkeys(owners)) == [selected_path]:
                return True
        return False

    def _task_action_identifier_edit_candidates(
        self,
        rows: Sequence[dict[str, object]],
        failed: set[str],
        discrimination: _TaskActionDiscriminationState,
        verification_anchor_tokens: Sequence[str],
    ) -> list[dict[str, object]]:
        return [
            row
            for row in rows
            if "edit" in cast("Sequence[str]", row.get("roles", []))
            and RepositoryDomain.TEST.value
            not in cast("Sequence[str]", row.get("domains", []))
            and str(row.get("path") or "") not in failed
            and self._has_identifier_anchor(
                row, discrimination, verification_anchor_tokens
            )
        ]

    @staticmethod
    def _task_action_explicit_field_contract(
        edit: dict[str, object] | None,
        verification_anchor_tokens: Sequence[str],
        cue_words: set[str],
    ) -> bool:
        return bool(
            isinstance(edit, dict)
            and "/models/" in f"/{str(edit.get('path') or '')}"
            and any("_" in token for token in verification_anchor_tokens)
            and cue_words.intersection(
                {"field", "fields", "validation", "model", "contract"}
            )
        )

    @staticmethod
    def _task_action_decisive_qualified_verification(
        verification_relevance: Mapping[str, object],
        verification_identity_ambiguity: bool,
    ) -> bool:
        selected = verification_relevance.get("selected")
        return bool(
            verification_relevance.get("selection_changed")
            and isinstance(selected, dict)
            and (selected.get("direct_reference") or selected.get("indirect_reference"))
            and not verification_identity_ambiguity
        )

    @staticmethod
    def _task_action_repository_rare_anchor(
        projection_state: _TaskActionProjectionState,
        task_terms: Sequence[str],
    ) -> bool:
        return any(
            0 < int(projection_state.document_frequency.get(term, 0)) <= 8
            for term in task_terms
        )

    @staticmethod
    def _task_action_weak_contract_anchor_ambiguity(
        edit: dict[str, object] | None,
        verification_anchor_tokens: Sequence[str],
        structural_owner: Mapping[str, object] | None,
        explicit_surface_selected: bool,
        repository_rare_anchor: bool,
        decisive_qualified_verification: bool,
    ) -> bool:
        selected_roles = (
            set(cast("Sequence[str]", edit.get("roles", [])))
            if isinstance(edit, dict)
            else set()
        )
        unanchored_contract = bool(
            edit is not None
            and "contract" in selected_roles
            and not verification_anchor_tokens
        )
        unresolved_surface = bool(
            structural_owner is None and not explicit_surface_selected
        )
        weak_repository_evidence = bool(
            not repository_rare_anchor and not decisive_qualified_verification
        )
        return unanchored_contract and unresolved_surface and weak_repository_evidence

    @staticmethod
    def _task_action_global_ambiguity(
        edit: dict[str, object] | None,
        competing: Sequence[dict[str, object]],
        structural_owner: Mapping[str, object] | None,
        localized_config_edit: bool,
        decisive_identifier_surface: bool,
        ambiguity_flags: Sequence[bool],
    ) -> bool:
        competing_action_roles = bool(
            edit is not None
            and competing
            and int(cast("int | str", edit["canonical_rank"])) > 2
            and structural_owner is None
            and not localized_config_edit
            and not decisive_identifier_surface
        )
        return edit is None or any(ambiguity_flags) or competing_action_roles

    @staticmethod
    def _task_action_competing_ambiguity_candidate(
        row: dict[str, object],
    ) -> dict[str, object]:
        roles = list(cast("Sequence[str]", row.get("roles") or []))
        if "verify" in roles:
            plausibility = "verification-surface-resembles-authority"
            discriminator = (
                "prefer the implementation/contract owner unless the task "
                "explicitly asks to modify verification behavior"
            )
        elif "contract" in roles:
            plausibility = "contract-or-configuration-may-govern-behavior"
            discriminator = (
                "inspect whether the requested behavior is declared here or "
                "implemented behind this contract"
            )
        else:
            plausibility = "alternate-edit-authority"
            discriminator = (
                "inspect symbol ownership, callers, and repository relationships "
                "to determine the actual implementation owner"
            )
        return {
            **row,
            "plausibility": plausibility,
            "discriminator": discriminator,
        }

    @classmethod
    def _task_action_ambiguity_candidates(
        cls,
        edit: dict[str, object] | None,
        competing: Sequence[dict[str, object]],
        per_role: int,
    ) -> list[dict[str, object]]:
        candidates: list[dict[str, object]] = []
        if edit is not None:
            candidates.append(
                {
                    **edit,
                    "plausibility": "current-best-edit-authority",
                    "discriminator": (
                        "inspect ownership/definition evidence and verify whether this "
                        "path owns the requested behavior"
                    ),
                }
            )
        remaining = max(0, per_role - len(candidates))
        candidates.extend(
            cls._task_action_competing_ambiguity_candidate(row)
            for row in competing[:remaining]
        )
        return candidates

    @staticmethod
    def _task_action_ambiguity_reason(
        edit: dict[str, object] | None,
        ordered_flags: Sequence[tuple[str, bool]],
        ambiguous: bool,
    ) -> str:
        flagged_reason = next(
            (reason for reason, active in ordered_flags if active),
            None,
        )
        if flagged_reason == "exact-identifier-search-bounded":
            return flagged_reason
        if edit is None:
            return "no-edit-candidate"
        if flagged_reason is not None:
            return flagged_reason
        return "competing-action-roles" if ambiguous else "resolved-by-role"

    @staticmethod
    def _task_action_bounds_payload(limit: int, per_role: int) -> TaskActionBounds:
        return {"limit": limit, "per_role": per_role}

    @staticmethod
    def _task_action_discovery_effect(
        verification_relevance: Mapping[str, object],
    ) -> str:
        selected = verification_relevance.get("selected")
        projected = bool(
            verification_relevance.get("selection_changed")
            and isinstance(selected, dict)
            and selected.get("canonical_rank") is None
        )
        return "bounded-verification-reference-projection" if projected else "none"

    @staticmethod
    def _task_action_sorted_verification_origins(
        origins: Sequence[dict[str, object]],
    ) -> list[dict[str, object]]:
        return sorted(
            origins,
            key=lambda row: (
                int(cast("int | str", row["canonical_rank"])),
                str(row["path"]),
                str(row["owner_path"]),
            ),
        )

    @classmethod
    def _task_action_ambiguity_payload(
        cls,
        state: _TaskActionAmbiguityPayloadState,
    ) -> TaskAmbiguity:
        return {
            "schema": "hashmarks.action-ambiguity.v2",
            "ambiguous": state.ambiguous,
            "reason": state.reason,
            "candidates": (
                [read_task_candidate(row) for row in state.candidates]
                if state.ambiguous
                else []
            ),
            "alternatives": [read_task_candidate(row) for row in state.alternatives],
            "task_local_structural_owners": sorted(state.structural_owners),
            "task_local_verification_origins": (
                [
                    read_task_candidate(row)
                    for row in cls._task_action_sorted_verification_origins(
                        state.verification_origins
                    )
                ]
                if state.multi_structural_owner_ambiguity
                else []
            ),
            "discrimination_question": (
                "Which worker-visible path actually owns the requested behavior, "
                "and what repository evidence distinguishes ownership from "
                "verification or compatibility surfaces?"
                if state.ambiguous
                else None
            ),
            "secret_knowledge_used": False,
        }

    @staticmethod
    def _task_action_competing_rows(
        edit: dict[str, object] | None,
        rows: Sequence[dict[str, object]],
    ) -> list[dict[str, object]]:
        if edit is None:
            return []
        return [
            row
            for row in rows
            if row["path"] != edit["path"]
            and (
                "edit" in cast("Sequence[str]", row["roles"])
                or "verify" in cast("Sequence[str]", row["roles"])
                or "contract" in cast("Sequence[str]", row["roles"])
            )
        ]

    @staticmethod
    def _task_action_multi_identifier_edit_ambiguity(
        identifier_edit_paths: set[str],
        structural_owner: Mapping[str, object] | None,
        decisive_qualified_verification: bool,
        explicit_surface_selected: bool,
    ) -> bool:
        return bool(
            len(identifier_edit_paths) > 1
            and structural_owner is None
            and not decisive_qualified_verification
            and not explicit_surface_selected
        )

    @staticmethod
    def _task_action_authority_proof_scope(
        owner_basis: str | None,
        structural_owner: Mapping[str, object] | None,
    ) -> tuple[str | None, bool]:
        if owner_basis in {
            "qualified-symbol",
            "unique-exact-symbol",
            "exact-symbol",
            "exact-import-owner",
        }:
            return "repository-global-symbol-identity", True
        if owner_basis == "literal-path":
            return "repository-global-path-identity", True
        if owner_basis == "literal-reference-owner":
            return (
                "repository-relationship-proof",
                structural_owner is not None,
            )
        if owner_basis == "structural-owner":
            return (
                "repository-relationship-proof",
                bool(
                    structural_owner is not None
                    and structural_owner.get("authority_admissible") is True
                ),
            )
        return None, False

    @staticmethod
    def _task_action_ownership_payload_fields(
        edit: Mapping[str, object] | None,
        competing: Sequence[Mapping[str, object]],
        structural_owner: Mapping[str, object] | None,
        ambiguous: bool,
        ambiguity_reason: str,
        owner_basis: str | None,
    ) -> TaskActionOwnershipFields:
        explicit_target_basis = (
            str(edit.get("explicit_target_basis") or "")
            if isinstance(edit, Mapping)
            else ""
        )
        owner_eligible = explicit_target_basis != "explicit-test-edit"
        proof_scope, proof_scope_complete = (
            OwnershipCandidatesMixin._task_action_authority_proof_scope(
                owner_basis, structural_owner
            )
        )
        trace = ownership_decision_trace(
            OwnershipDecisionState(
                edit=edit,
                competing=competing,
                structural_owner=structural_owner,
                ambiguous=ambiguous,
                ambiguity_reason=(
                    ambiguity_reason
                    if owner_eligible
                    else "explicit-target-not-ownership"
                ),
                owner_eligible=owner_eligible,
                authority_basis=owner_basis,
                proof_scope=proof_scope,
                proof_scope_complete=proof_scope_complete,
            )
        )
        authority = ownership_authority_contract(trace)
        admitted_edit, _candidate, _resolved = project_owner_candidate(
            {"edit": edit, "ownership_authority": authority}
        )
        action_edit = admitted_edit if ambiguous else edit
        return {
            "ownership_decision_trace": trace,
            "ownership_authority": authority,
            "admitted_edit": None
            if admitted_edit is None
            else read_task_candidate(dict(admitted_edit)),
            "action_edit": None
            if action_edit is None
            else read_task_candidate(dict(action_edit)),
            "candidate_path": ownership_candidate_path({"edit": edit}),
        }
