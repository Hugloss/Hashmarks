"""Aggregate live single-member reconciliation work for one observed read."""

from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterator


@dataclass(slots=True)
class ReconciliationCosts:
    checks: int = 0
    digests: int = 0
    admission_ns: int = 0
    digest_ns: int = 0
    artifact_ns: int = 0

    def record(self) -> dict[str, int | float]:
        return {
            "checks": self.checks,
            "digests": self.digests,
            "admission_seconds": self.admission_ns / 1e9,
            "digest_seconds": self.digest_ns / 1e9,
            "artifact_seconds": self.artifact_ns / 1e9,
        }


current_reconciliation_costs: ContextVar[ReconciliationCosts | None] = ContextVar(
    "reconciliation_costs", default=None
)


@contextmanager
def observe_reconciliation_costs() -> Iterator[ReconciliationCosts]:
    costs = ReconciliationCosts()
    token = current_reconciliation_costs.set(costs)
    try:
        yield costs
    finally:
        current_reconciliation_costs.reset(token)
