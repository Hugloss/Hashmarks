"""Bounded input measurements for one Python parse observer."""

from __future__ import annotations

from dataclasses import dataclass, field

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
    ) -> None:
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


class ParseInputs:
    """Classify misses across all phases. Fingerprints never supply syntax."""

    def __init__(self) -> None:
        self._seen: set[tuple[str, bytes]] = set()
        self.aggregate = _Summary()
        self.exports = _Summary()
        self.phases: dict[str, _Summary] = {}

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
        failed: bool,
    ) -> None:
        repeated = self._repeat(key)
        if phase not in self.phases:
            self.phases[phase] = _Summary()
        self.aggregate.add(size, elapsed_ns, repeated, failed)
        self.phases[phase].add(size, elapsed_ns, repeated, failed)
        if export:
            self.exports.add(size, elapsed_ns, repeated, failed)

    def clear_keys(self) -> None:
        self._seen.clear()

    def record(self) -> dict[str, object]:
        if not self.phases:
            return {}
        return {
            "total": self.aggregate.record(),
            "exports": self.exports.record(),
            "by_phase": {
                name: summary.record() for name, summary in self.phases.items()
            },
        }
