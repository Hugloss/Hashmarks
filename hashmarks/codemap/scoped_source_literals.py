from __future__ import annotations

import tokenize
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from itertools import islice, zip_longest
from typing import TYPE_CHECKING, cast

from hashmarks.freshness import freshness_state
from hashmarks.operation_contract import operation_schema, validate_operation_response
from hashmarks.paths import normalize_relative_path

from .python_option_call_context import attach_option_call_context
from .repository_observation import evidence_identity
from .scoped_source_anchors import MAX_SCOPED_ANCHORS
from .source_member_reuse import source_member_once

if TYPE_CHECKING:
    from .python_attribute_keys import PythonAttributeKeys
    from .repository_source import RepositorySource


@dataclass(frozen=True, slots=True)
class _AliasArgument:
    """Nearby tokens for comparing syntax, never a resolved call or binding."""

    head: tuple[str, ...]
    keyword: str
    after_comma: bool
    split: bool
    column: int = field(compare=False)

    @property
    def shape(self) -> tuple[bool, ...]:
        return len(self.head) > 1, bool(self.keyword), self.after_comma, self.split


def _thin_alias_lines(lines: dict[int, _AliasArgument]) -> None:
    """Keep the first two and last, discarding crowded, repeated examples first."""
    positions = list(lines)
    counts = Counter(lines.values())
    shapes = Counter(item.shape for item in lines.values())

    def redundancy(index: int) -> tuple[int, int, int]:
        argument = lines[positions[index]]
        gap = positions[index + 1] - positions[index - 1]
        return counts[argument], shapes[argument.shape], -gap

    drop = max(range(2, len(positions) - 1), key=redundancy)
    del lines[positions[drop]]


@dataclass(slots=True)
class _AliasSample:
    """Bounded per-spelling sample from the existing Python token stream."""

    lines: dict[str, dict[int, _AliasArgument]]
    delimiter_line: int = 0
    keyword_start: int = 0
    keyword_value: int = 0
    recent: tuple[str, ...] = ()
    heads: list[tuple[str, ...]] = field(default_factory=list)

    def _record(self, token: tokenize.TokenInfo, start: int) -> None:
        line, column = token.start
        selected = self.lines[token.string]
        if line in selected:
            return
        selected[line] = _AliasArgument(
            self.heads[-1] if self.heads else (),
            self.recent[-2] if self.keyword_value else "",
            self.recent[0 if self.keyword_value else -1] == ",",
            start + 1 == line,
            column,
        )
        if len(selected) > MAX_SCOPED_ANCHORS:
            _thin_alias_lines(selected)

    def observe(self, token: tokenize.TokenInfo, kind: str | None) -> None:
        if token.type in (tokenize.NL, tokenize.COMMENT):
            return
        start = self.delimiter_line or self.keyword_value
        line = token.start[0]
        if start and kind == "identifier" and token.string in self.lines:
            self._record(token, start)
        # Keep the name or dotted spelling before the opener across nested
        # expressions, keyword arguments, comments and physical line breaks.
        if token.type == tokenize.OP:
            if token.string in ("(", "[", "{"):
                self.heads.append(
                    self.recent if self.recent[-2:-1] == (".",) else self.recent[-1:]
                )
            elif self.heads and token.string in (")", "]", "}"):
                self.heads.pop()
        self.recent = (*self.recent[-2:], token.string)
        # Only a delimited NAME followed by a single '=' introduces a
        # keyword-shaped value. Ordinary assignments must not fill the sample.
        self.keyword_value = self.keyword_start if token.string == "=" else 0
        self.keyword_start = self.delimiter_line if kind == "identifier" else 0
        self.delimiter_line = (
            line if token.type == tokenize.OP and token.string in ("(", ",") else 0
        )


def _prioritize_alias_lines(
    hits: list[dict[str, object]], sample: dict[int, _AliasArgument]
) -> None:
    """Give the first four nominations syntactic variety before path balancing."""
    if len(sample) <= 4:
        return
    # Match the syntax lines in order to the physical LF locators. Bare CR
    # can collapse several nominations onto one line. Keep source order if
    # that happened or the occurrence bound prevented a complete pairing.
    physical = dict.fromkeys(
        cast("int", hit["line"]) for hit in hits if hit.get("sampled_alias_line")
    )
    if len(physical) != len(sample):
        return
    selected = dict(zip(physical, sample.values(), strict=True))
    while len(selected) > 4:
        _thin_alias_lines(selected)
    hits.sort(
        key=lambda hit: not (hit.get("sampled_alias_line") and hit["line"] in selected)
    )


@dataclass(slots=True)
class _LiteralSetState:
    """Request-scoped aggregation; never an independent source/index owner."""

    paths: list[str]
    literals: tuple[str, ...]
    start_generation: int
    limit: int
    max_total_bytes: int
    max_member_bytes: int
    context_lines: int
    python_option_call_context: bool = False
    reuse_member: bool = False
    balance_paths: bool = False
    preferred_lines: Mapping[str, frozenset[int]] = field(default_factory=dict)
    alias_paths: Mapping[str, set[str]] = field(default_factory=dict)
    attribute_keys: PythonAttributeKeys | None = None
    members: list[dict[str, object]] = field(default_factory=list)
    observed_bytes: int = 0
    complete: bool = True
    counts: dict[str, int] = field(init=False)
    hits: dict[str, list[dict[str, object]]] = field(init=False)
    path_hits: list[list[dict[str, object]]] = field(default_factory=list)
    additional_hits: list[list[dict[str, object]]] = field(default_factory=list)
    additional_count: int = 0

    def __post_init__(self) -> None:
        self.counts = dict.fromkeys(self.literals, 0)
        self.hits = {literal: [] for literal in self.literals}

    def add(
        self,
        record: dict[str, object],
        hits: dict[str, list[dict[str, object]]],
        consumed: int,
    ) -> None:
        self.members.append(record)
        self.observed_bytes += consumed
        counts = record["observed_match_counts"]
        if not isinstance(counts, dict):
            self.complete = False
            return
        for literal in self.literals:
            self.counts[literal] += cast("int", counts[literal])
        # Include every observed match in the counts. Extra lookup files
        # may fill unused slots only after the original sample is complete.
        if self.attribute_keys and record["path"] in self.attribute_keys.additional:
            self.additional_hits.append(self._round_robin(list(hits.values())))
            self.additional_count += sum(counts.values())
            return
        if self.balance_paths:
            self.path_hits.append(self._round_robin(list(hits.values())))
        for literal in self.literals:
            selected = self.hits[literal]
            selected.extend(hits[literal][: max(0, self.limit - len(selected))])

    def _round_robin(
        self, groups: Sequence[Sequence[dict[str, object]]]
    ) -> list[dict[str, object]]:
        return list(
            islice(
                (hit for row in zip_longest(*groups) for hit in row if hit is not None),
                self.limit,
            )
        )

    def path_balanced(self) -> bool:
        return (
            self.balance_paths
            and len(self.path_hits) > 1
            and sum(self.counts.values()) - self.additional_count > self.limit
        )

    def selected_hits(self) -> list[dict[str, object]]:
        """Balance capped rows across literals and optionally across observed paths."""
        groups = self.path_hits if self.path_balanced() else list(self.hits.values())
        selected = self._round_robin(groups)
        if self.additional_count and len(selected) < self.limit:
            more = self._round_robin(self.additional_hits)
            selected.extend(more[: self.limit - len(selected)])
        return selected


class ScopedSourceLiteralsMixin:
    """Explicit multi-literal composition over the canonical source observer."""

    def _scoped_literal_set_member(
        self, path: str, state: _LiteralSetState
    ) -> tuple[dict[str, object], dict[str, list[dict[str, object]]], int]:
        """Observe one canonical byte capture for every requested literal."""
        if TYPE_CHECKING:
            self = cast("RepositorySource", self)
        empty: dict[str, list[dict[str, object]]] = {
            literal: [] for literal in state.literals
        }
        if state.observed_bytes >= state.max_total_bytes:
            return (
                {
                    "path": path,
                    "state": "unknown",
                    "reason": "scope-byte-budget-exhausted",
                    "availability": "unavailable",
                    "observed_match_counts": None,
                },
                empty,
                0,
            )
        byte_bound = min(
            state.max_total_bytes - state.observed_bytes, state.max_member_bytes
        )
        member, raw = (
            source_member_once(self, path, max_bytes=byte_bound)
            if state.reuse_member
            else self._bounded_source_observation(path, byte_bound)
        )
        record = {
            "path": path,
            "state": member["state"],
            "reason": member.get("reason"),
            "member_revision": member.get("member_revision"),
            "availability": "unavailable",
            "observed_match_counts": None,
        }
        if raw is None:
            return record, empty, 0
        if b"\x00" in raw:
            record.update(availability="unsupported", reason="null-byte-text")
            return record, empty, len(raw)
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            record.update(availability="unsupported", reason="invalid-utf8")
            return record, empty, len(raw)
        empty, counts = self._literal_set_hits(path, raw, text, member, state)
        record.update(
            availability="observed",
            observed_match_counts=counts,
        )
        return record, empty, len(raw)

    def _literal_set_hits(
        self,
        path: str,
        raw: bytes,
        text: str,
        member: Mapping[str, object],
        state: _LiteralSetState,
    ) -> tuple[dict[str, list[dict[str, object]]], dict[str, int]]:
        if TYPE_CHECKING:
            self = cast("RepositorySource", self)
        empty: dict[str, list[dict[str, object]]] = {}
        ranges = self._literal_symbol_ranges(member, raw)
        # Do not let the spelling from one import change the sample in
        # another member. A tokenizer failure discards partial nominations.
        samples: dict[str, dict[int, _AliasArgument]] = (
            {
                name: {}
                for name in state.literals
                if path in state.alias_paths.get(name, ())
            }
            if state.alias_paths
            else {}
        )
        token_kinds = self._python_source_token_kinds(
            text, path, sample=_AliasSample(samples) if samples else None
        )
        if state.attribute_keys is not None:
            state.attribute_keys.observe(member, raw, text, token_kinds)
        counts: dict[str, int] = {}
        for literal in state.literals:
            sample = samples.get(literal) if token_kinds else None
            hits, count = self._source_occurrences(
                text,
                literal,
                member=member,
                limit=state.limit,
                ranges=ranges,
                token_kinds=token_kinds,
                preferred_lines=state.preferred_lines.get(path, frozenset()),
                sampled_lines=sample,
            )
            if sample and not state.preferred_lines.get(path):
                _prioritize_alias_lines(hits, sample)
            empty[literal] = hits
            counts[literal] = count
        if state.python_option_call_context:
            attach_option_call_context(
                path, raw, text, [row for hits in empty.values() for row in hits]
            )
        for literal, hits in empty.items():
            self._source_evidenced_hits(
                hits, text=text, literal=literal, context_lines=state.context_lines
            )
        return empty, counts

    @staticmethod
    def _validated_literal_set(literals: Sequence[str]) -> tuple[str, ...]:
        if isinstance(literals, (str, bytes)) or not 1 <= len(literals) <= 8:
            raise ValueError("literals must contain between 1 and 8 exact strings")
        if any(not isinstance(value, str) for value in literals):
            raise ValueError("literals must contain only strings")
        if len(set(literals)) != len(literals):
            raise ValueError("literals must be distinct")
        return tuple(sorted(literals))

    @staticmethod
    def _validated_literal_paths(paths: Sequence[str]) -> list[str]:
        if isinstance(paths, (str, bytes)) or not 1 <= len(paths) <= 32:
            raise ValueError("scope must contain between 1 and 32 explicit paths")
        return sorted(
            {normalize_relative_path(path, allow_root=False) for path in paths}
        )

    def _literal_set_request(
        self,
        paths: Sequence[str],
        literals: Sequence[str],
        limit: int,
        max_total_bytes: int,
        max_member_bytes: int,
        context_lines: int,
    ) -> tuple[list[str], tuple[str, ...]]:
        """Reject invalid input before source observation and generation reads."""
        if not 1 <= max_total_bytes <= 8_388_608:
            raise ValueError("max_total_bytes must be between 1 and 8388608")
        if type(context_lines) is not int or context_lines not in (0, 1):
            raise ValueError("context_lines must be 0 or 1")
        selected_literals = self._validated_literal_set(literals)
        selected_paths = self._validated_literal_paths(paths)
        if TYPE_CHECKING:
            self = cast("RepositorySource", self)
        for literal in selected_literals:
            self._validate_source_observation(literal, limit, max_member_bytes, 2_000)
        return selected_paths, selected_literals

    @staticmethod
    def _literal_set_qualification(
        coverage: bool, freshness: str, count: int, displayed: int
    ) -> dict[str, object]:
        if not coverage:
            return {
                "exact_match_count": None,
                "completeness": "unknown",
                "truncation": "unknown",
                "negative_evidence": "not-admissible",
            }
        truncated = count > displayed
        return {
            "exact_match_count": count,
            "completeness": "incomplete" if truncated else "complete",
            "truncation": "truncated" if truncated else "complete",
            "negative_evidence": (
                "admissible-within-explicit-member-and-literal-set"
                if freshness == "current" and count == 0
                else "not-admissible"
            ),
        }

    @staticmethod
    def _literal_set_facts(
        state: _LiteralSetState,
        selected: list[dict[str, object]],
        *,
        coverage: bool,
        qualified: bool,
    ) -> list[dict[str, object]]:
        return [
            {
                "literal": literal,
                "observed_match_count": state.counts[literal],
                "exact_match_count": state.counts[literal] if coverage else None,
                "returned_occurrence_count": sum(
                    row["literal"] == literal for row in selected
                ),
                "negative_evidence": (
                    "admissible-within-explicit-member-set"
                    if qualified and state.counts[literal] == 0
                    else "not-admissible"
                ),
            }
            for literal in state.literals
        ]

    def _literal_set_result(self, state: _LiteralSetState) -> dict[str, object]:
        if TYPE_CHECKING:
            self = cast("RepositorySource", self)
        generation, identity_generation, stale = self.reads.generation_status()
        coverage = state.complete and generation == state.start_generation
        freshness = freshness_state(stale) if coverage else "stale"
        selected = state.selected_hits()
        returned_by_path = Counter(cast("str", row["path"]) for row in selected)
        for member in state.members:
            if member["availability"] == "observed":
                member["returned_occurrence_count"] = returned_by_path[
                    cast("str", member["path"])
                ]
        count = sum(state.counts.values())
        result: dict[str, object] = {
            "schema": operation_schema("source_observation", "literals"),
            "observation_scope": "explicit-member-and-literal-set-only",
            "paths": state.paths,
            "literals": list(state.literals),
            "generation": generation,
            "identity_generation": identity_generation,
            "freshness": freshness,
            "member_observations": state.members,
            "literal_observations": self._literal_set_facts(
                state,
                selected,
                coverage=coverage,
                qualified=coverage and freshness == "current",
            ),
            "source_coverage": "complete" if coverage else "unknown",
            "observed_match_count": count,
            "occurrences": selected,
            "selection_order": (
                "lexical-sample-then-additional-lookup-paths"
                if state.additional_count
                else "indexed-line-priority-then-round-robin"
                if state.preferred_lines
                else "delimited-identifier-sample-then-round-robin"
                if state.alias_paths
                else "round-robin-by-path-and-literal"
                if state.path_balanced()
                else "round-robin-by-literal"
            ),
            **self._literal_set_qualification(
                coverage, freshness, count, len(selected)
            ),
            "limits": {
                "returned_occurrences": state.limit,
                "max_total_bytes": state.max_total_bytes,
                "max_member_bytes": state.max_member_bytes,
                "literal_count": len(state.literals),
                "context_lines": state.context_lines,
                **(
                    {"python_option_call_context": "non-test-python-paths"}
                    if state.python_option_call_context
                    else {}
                ),
            },
            "observed_source_bytes": state.observed_bytes,
            "authority": "repository-evidence-only",
            "execution_effect": "none",
        }
        result["observation_identity"] = evidence_identity(
            operation_schema("source_observation", "literals"), result
        )
        return validate_operation_response(
            "source_observation", result, mode="literals"
        )

    def scoped_literals(  # noqa: PLR0913 - preserve existing native source bounds and explicit syntax-context selector
        self,
        paths: Sequence[str],
        literals: Sequence[str],
        *,
        limit: int = 100,
        max_total_bytes: int = 4_194_304,
        max_member_bytes: int = 1_048_576,
        context_lines: int = 0,
        python_option_call_context: bool = False,
        reuse_member: bool = False,
        balance_paths: bool = False,
        preferred_lines: Mapping[str, frozenset[int]] | None = None,
        alias_paths: Mapping[str, set[str]] | None = None,
        attribute_keys: PythonAttributeKeys | None = None,
    ) -> dict[str, object]:
        """One stable source read per member, with qualified per-literal counts."""
        if type(balance_paths) is not bool:
            raise ValueError("balance_paths must be a boolean")
        if type(reuse_member) is not bool:
            raise ValueError("reuse_member must be a boolean")
        if type(python_option_call_context) is not bool:
            raise ValueError("python_option_call_context must be a boolean")
        if TYPE_CHECKING:
            self = cast("RepositorySource", self)
        selected_paths, selected_literals = self._literal_set_request(
            paths, literals, limit, max_total_bytes, max_member_bytes, context_lines
        )
        if preferred_lines and (
            not set(preferred_lines) <= set(selected_paths)
            or sum(map(len, preferred_lines.values())) > 1024
            or any(
                type(line) is not int or line < 1
                for lines in preferred_lines.values()
                for line in lines
            )
        ):
            raise ValueError(
                "preferred lines must be bounded positive locators in the source scope"
            )
        state = _LiteralSetState(
            paths=selected_paths,
            literals=selected_literals,
            start_generation=self.store.generation(),
            limit=limit,
            max_total_bytes=max_total_bytes,
            max_member_bytes=max_member_bytes,
            context_lines=context_lines,
            python_option_call_context=python_option_call_context,
            reuse_member=reuse_member,
            balance_paths=balance_paths,
            preferred_lines=preferred_lines or {},
            alias_paths=alias_paths or {},
            attribute_keys=attribute_keys,
        )
        if attribute_keys is not None:
            # Existing lexical candidates keep first use of the shared byte budget.
            state.paths.sort(key=attribute_keys.additional.__contains__)
        for path in state.paths:
            record, hits, consumed = self._scoped_literal_set_member(path, state)
            state.add(record, hits, consumed)
        return self._literal_set_result(state)
