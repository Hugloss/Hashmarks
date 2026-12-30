"""Bounded input measurements for one Python parse observer."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Literal
from weakref import WeakKeyDictionary

if TYPE_CHECKING:
    import ast

ParseOrigin = Literal[
    "overlap_function",
    "overlap_assignment",
    "overlap_unproven",
    "reverse_alias",
    "forwarding",
    "computed_receiver",
    "call_resolution",
    "receiver_function",
    "receiver_disjoint",
]

ReceiverFallback = Literal[
    "outside_caller_group",
    "reference_limit",
    "large_group_source",
    "snapshot_unavailable",
    "indexed_source",
    "overlap_sample",
    "unsupported_owner",
    "owner_lookup",
    "span_limit",
    "over_half_file",
    "combined_over_half",
    "overlapping_spans",
    "source_bounds",
    "cached_tree",
    "function_shape",
    "receiver_spelling",
    "import_binding",
    "expression_scope",
    "binding_unproven",
    "source_changed",
]

ReceiverKind = Literal[
    "parameter",
    "local_binding",
    "self",
    "cls",
    "imported_module",
    "imported_member",
    "bare",
    "expression_local",
    "ambiguous",
    "module_binding",
    "unresolved",
]

TreeConsumer = Literal[
    "call_bindings", "expression_scope", "overlap", "reexport_targets"
]
_BODY_CONSUMERS = frozenset({"call_bindings", "expression_scope", "overlap"})

_MAX_INPUTS = 4096
_SIZE_BANDS = (
    (0, "empty"),
    (4096, "1_to_4096"),
    (16384, "4097_to_16384"),
    (65536, "16385_to_65536"),
)


@dataclass(slots=True)
class _Volume:
    misses: int = 0
    size: int = 0
    elapsed_ns: int = 0

    def add(self, size: int, elapsed_ns: int) -> None:
        self.misses += 1
        self.size += size
        self.elapsed_ns += elapsed_ns

    def record(self) -> dict[str, int | float]:
        return {
            "misses": self.misses,
            "bytes": self.size,
            "seconds": self.elapsed_ns / 1e9,
        }


@dataclass(slots=True)
class _Summary:
    total: _Volume = field(default_factory=_Volume)
    repeated: _Volume = field(default_factory=_Volume)
    unclassified: _Volume = field(default_factory=_Volume)
    maximum: int = 0
    failures: int = 0
    sizes: dict[str, _Volume] = field(default_factory=dict)

    def add(
        self, size: int, elapsed_ns: int, repeated: bool | None, failed: bool
    ) -> str:
        self.total.add(size, elapsed_ns)
        self.maximum = max(self.maximum, size)
        self.failures += failed
        if repeated is None:
            self.unclassified.add(size, elapsed_ns)
        elif repeated:
            self.repeated.add(size, elapsed_ns)
        band = next(
            (name for bound, name in _SIZE_BANDS if size <= bound), "over_65536"
        )
        if band not in self.sizes:
            self.sizes[band] = _Volume()
        self.sizes[band].add(size, elapsed_ns)
        return band

    def record(self) -> dict[str, object]:
        if not self.total.misses:
            return {}
        return {
            **self.total.record(),
            "max_bytes": self.maximum,
            "failures": self.failures,
            "first_misses": self.total.misses
            - self.repeated.misses
            - self.unclassified.misses,
            "repeated": self.repeated.record(),
            "unclassified": self.unclassified.record(),
            "by_size": {name: bucket.record() for name, bucket in self.sizes.items()},
        }


@dataclass(slots=True)
class _ExportTrees:
    """Count each observed consumer at most once per successfully parsed tree."""

    tracked: int = 0
    untracked: int = 0
    failures: int = 0
    body_use: int = 0
    consumers: Counter[TreeConsumer] = field(default_factory=Counter)

    def record(self) -> dict[str, int]:
        return {
            "tracked": self.tracked,
            "untracked": self.untracked,
            "failures": self.failures,
            "body_use": self.body_use,
            "no_body_use_observed": self.tracked - self.body_use,
            "call_bindings": self.consumers["call_bindings"],
            "expression_scope": self.consumers["expression_scope"],
            "overlap": self.consumers["overlap"],
            "reexport_targets": self.consumers["reexport_targets"],
        }


class ParseInputs:
    """Classify misses across all phases. Fingerprints never supply syntax."""

    def __init__(self) -> None:
        self._seen: set[tuple[str, bytes]] = set()
        self.origin: ParseOrigin | None = None
        self.overlap_misses: dict[str, _Volume] = {}
        self.indexed_only_files = 0
        self.indexed_only_bytes = 0
        self.origins: dict[str, _Volume] = {}
        self.computed_receiver_proofs = 0
        self.fallback: ReceiverFallback = "outside_caller_group"
        self.receiver: tuple[int, int, ReceiverFallback] | None = None
        self.local_fallbacks: dict[str, _Volume] = {}
        self.group_proofs = 0
        self.large_groups: dict[str, Counter[str]] = {}
        self.large_proofs = 0
        self.half_file_groups: Counter[str] = Counter()
        self.disjoint_proofs = 0
        self._proof_inputs: set[tuple[str, bytes]] = set()
        self.later_full = _Volume()
        self.proof_tracking_limited = False
        self.receivers: dict[str, _Volume] = {}
        self.function_proofs: Counter[str] = Counter()
        self.aggregate = _Summary()
        self.exports = _Summary()
        self.phases: dict[str, _Summary] = {}
        self._trees: WeakKeyDictionary[
            ast.Module, tuple[_ExportTrees, set[TreeConsumer]]
        ] = WeakKeyDictionary()
        self._uses = _ExportTrees()
        self._uses_by_size: dict[str, _ExportTrees] = {}

    def track_proof(self, key: tuple[str, bytes]) -> None:
        if len(self._proof_inputs) < _MAX_INPUTS and len(key[0]) <= 512:
            self._proof_inputs.add(key)
        elif key not in self._proof_inputs:
            self.proof_tracking_limited = True

    def classify(self, kind: ReceiverKind) -> None:
        if self.receiver is None:
            return
        if kind not in self.receivers:
            self.receivers[kind] = _Volume()
        size, elapsed_ns, reason = self.receiver
        self.receivers[kind].add(size, elapsed_ns)
        if kind == "local_binding":
            self.local_fallbacks.setdefault(reason, _Volume()).add(size, elapsed_ns)
        self.receiver = None

    def _repeat(self, key: tuple[str, bytes]) -> bool | None:
        if key in self._seen:
            return True
        if len(self._seen) >= _MAX_INPUTS or len(key[0]) > 512:
            return None
        self._seen.add(key)
        return False

    def observe(
        self,
        key: tuple[str, bytes],
        size: int,
        elapsed_ns: int,
        *,
        phase: str,
        export: bool,
        tree: ast.Module | None,
    ) -> None:
        origin = (
            "export"
            if export
            else self.origin or ("overlap" if phase == "overlap_analysis" else "other")
        )
        if (
            origin not in {"receiver_function", "receiver_disjoint"}
            and key in self._proof_inputs
        ):
            self.later_full.add(size, elapsed_ns)
        if origin == "call_resolution":
            self.classify("unresolved")
            self.receiver = size, elapsed_ns, self.fallback
        if origin.startswith("overlap_"):
            reason = origin.removeprefix("overlap_")
            if reason not in self.overlap_misses:
                self.overlap_misses[reason] = _Volume()
            self.overlap_misses[reason].add(size, elapsed_ns)
            origin = "overlap"
        if origin not in self.origins:
            self.origins[origin] = _Volume()
        self.origins[origin].add(size, elapsed_ns)
        failed = tree is None
        repeated = self._repeat(key)
        if phase not in self.phases:
            self.phases[phase] = _Summary()
        self.aggregate.add(size, elapsed_ns, repeated, failed)
        self.phases[phase].add(size, elapsed_ns, repeated, failed)
        if export:
            band = self.exports.add(size, elapsed_ns, repeated, failed)
            self._track_export(band, tree)

    def _track_export(self, band: str, tree: ast.Module | None) -> None:
        if band not in self._uses_by_size:
            self._uses_by_size[band] = _ExportTrees()
        bucket = self._uses_by_size[band]
        if tree is None:
            self._uses.failures += 1
            bucket.failures += 1
        elif self._uses.tracked >= _MAX_INPUTS:
            self._uses.untracked += 1
            bucket.untracked += 1
        else:
            self._trees[tree] = bucket, set()
            self._uses.tracked += 1
            bucket.tracked += 1

    def note_use(self, tree: ast.Module, consumer: TreeConsumer) -> None:
        entry = self._trees.get(tree)
        if entry is None or consumer in entry[1]:
            return
        if consumer not in _BODY_CONSUMERS and consumer != "reexport_targets":
            return
        bucket, seen = entry
        first_body = consumer in _BODY_CONSUMERS and _BODY_CONSUMERS.isdisjoint(seen)
        seen.add(consumer)
        for group in (self._uses, bucket):
            group.consumers[consumer] += 1
            group.body_use += first_body

    def clear_keys(self) -> None:
        self._seen.clear()
        self._proof_inputs.clear()
        self._trees.clear()

    def record(self) -> dict[str, object]:
        if not self.phases and not self.indexed_only_files:
            return {}
        self.classify("unresolved")
        exports = self.exports.record()
        if exports:
            exports["tree_use"] = {
                **self._uses.record(),
                "by_size": {
                    band: group.record() for band, group in self._uses_by_size.items()
                },
            }
        return {
            "total": self.aggregate.record(),
            "by_receiver": {k: v.record() for k, v in sorted(self.receivers.items())},
            "local_binding_fallbacks": {
                k: v.record() for k, v in sorted(self.local_fallbacks.items())
            },
            "full_after_proof": self.later_full.record(),
            "proof_tracking_limited": self.proof_tracking_limited,
            "half_file_groups": dict(sorted(self.half_file_groups.items())),
            "disjoint_proofs": self.disjoint_proofs,
            "large_groups": {
                reason: dict(counts)
                for reason, counts in sorted(self.large_groups.items())
            },
            "large_proofs": self.large_proofs,
            "group_proofs": self.group_proofs,
            "function_proofs": dict(sorted(self.function_proofs.items())),
            "overlap_misses": {
                k: v.record() for k, v in sorted(self.overlap_misses.items())
            },
            "overlap_indexed_only": {
                "files": self.indexed_only_files,
                "bytes": self.indexed_only_bytes,
            },
            "by_origin": {
                name: row.record() for name, row in sorted(self.origins.items())
            },
            "exports": exports,
            "by_phase": {
                name: summary.record() for name, summary in self.phases.items()
            },
        }
