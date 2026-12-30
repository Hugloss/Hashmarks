"""Fixed operation totals for an accepted navigation overlap analysis."""

from __future__ import annotations

from contextlib import contextmanager, nullcontext
from contextvars import ContextVar
from dataclasses import dataclass, field
from time import perf_counter_ns
from typing import TYPE_CHECKING, Literal, get_args

if TYPE_CHECKING:
    from collections.abc import Iterator
    from contextlib import AbstractContextManager

_Name = Literal[
    "sample_inputs",
    "source",
    "syntax_check",
    "python_parse",
    "indexed_symbols",
    "python_statements",
    "python_fields",
    "python_defaults",
    "body_facts",
    "body_render",
    "body_fallback",
    "body_exact_hash",
    "body_shape",
    "name_groups",
    "exact_groups",
    "default_groups",
    "shape_groups",
]


@dataclass(slots=True)
class _Operation:
    calls: int = 0
    elapsed_ns: int = 0


class _Interval:
    """One clock pair, without a generator or retained per-call record."""

    __slots__ = ("row", "started")

    def __init__(self, row: _Operation) -> None:
        self.row = row

    def __enter__(self) -> None:
        self.started = perf_counter_ns()

    def __exit__(self, *_error: object) -> None:
        self.row.elapsed_ns += perf_counter_ns() - self.started
        self.row.calls += 1


@dataclass(slots=True)
class OverlapCosts:
    operations: dict[str, _Operation] = field(
        default_factory=lambda: {name: _Operation() for name in get_args(_Name)}
    )

    def record(self) -> dict[str, dict[str, int | float]]:
        return {
            name: {"calls": op.calls, "seconds": op.elapsed_ns / 1e9}
            for name, op in self.operations.items()
            if op.calls
        }


_active: ContextVar[OverlapCosts | None] = ContextVar("overlap_costs", default=None)
_DISABLED = nullcontext()


@contextmanager
def observe_overlap_costs() -> Iterator[OverlapCosts]:
    costs = OverlapCosts()
    token = _active.set(costs)
    try:
        yield costs
    finally:
        _active.reset(token)


def operation(name: _Name) -> AbstractContextManager[None]:
    costs = _active.get()
    return _DISABLED if costs is None else _Interval(costs.operations[name])
