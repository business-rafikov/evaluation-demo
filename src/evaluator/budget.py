"""Stops AI calls that could cost more than allowed.

Before each call, the maximum possible cost is reserved and saved.
Afterwards it is replaced by the real cost. A call that could exceed a
limit is not made. Limits exist per call, run, day and month.
"""

import threading
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Protocol

from evaluator.records import CostRecord


class BudgetExceededError(Exception):
    """The next call could exceed a money limit, so it was not made."""


class CostLog(Protocol):
    """The part of the storage that the budget needs."""

    def read_costs(self) -> list[CostRecord]:
        """Return all earlier records."""
        ...

    def append_cost(self, record: CostRecord) -> None:
        """Save one record on disk."""
        ...


@dataclass(frozen=True)
class MoneyLimits:
    """Limits in micro-dollars."""

    per_call: int
    per_run: int
    per_day: int
    per_month: int


@dataclass
class _Entry:
    run_id: str
    at: datetime
    amount: int


def utc_now() -> datetime:
    """Return the current time."""
    return datetime.now(UTC)


class Budget:
    """Counts reserved and real costs of all runs.

    Days and months are in UTC.
    """

    def __init__(
        self, log: CostLog, limits: MoneyLimits, clock: Callable[[], datetime] = utc_now
    ) -> None:
        """Read the earlier costs of all runs."""
        self._log = log
        self._limits = limits
        self._clock = clock
        self._lock = threading.Lock()
        self._entries: dict[str, _Entry] = {}
        self._run_limits: dict[str, int] = {}
        for record in log.read_costs():
            self._apply(record)

    def limit_run(self, run_id: str, limit: int) -> None:
        """Set a lower limit for one run."""
        self._run_limits[run_id] = min(limit, self._limits.per_run)

    def spent(self, run_id: str) -> int:
        """Return the cost of a run.

        A reservation without a real cost counts as spent.
        """
        with self._lock:
            return sum(entry.amount for entry in self._entries.values() if entry.run_id == run_id)

    def reserve(self, run_id: str, amount: int) -> str:
        """Reserve the maximum cost of one call on disk.

        Raise BudgetExceededError if it could exceed a limit.
        """
        with self._lock:
            now = self._clock()
            entries = self._entries.values()
            month = [e for e in entries if (e.at.year, e.at.month) == (now.year, now.month)]
            checks = [
                ("per call", 0, self._limits.per_call),
                (
                    "per run",
                    sum(e.amount for e in entries if e.run_id == run_id),
                    self._run_limits.get(run_id, self._limits.per_run),
                ),
                (
                    "per day",
                    sum(e.amount for e in month if e.at.day == now.day),
                    self._limits.per_day,
                ),
                ("per month", sum(e.amount for e in month), self._limits.per_month),
            ]
            for name, used, limit in checks:
                if used + amount > limit:
                    raise BudgetExceededError(
                        f"The money limit {name} is reached: {_usd(used)} of {_usd(limit)} is "
                        f"used, and the next call can cost up to {_usd(amount)}."
                    )
            record = CostRecord(
                type="reserved",
                reservation_id=uuid.uuid4().hex,
                run_id=run_id,
                at=now,
                amount_microusd=amount,
            )
            self._log.append_cost(record)
            self._apply(record)
            return record.reservation_id

    def settle(self, reservation_id: str, amount: int) -> None:
        """Replace a reservation with the real cost."""
        with self._lock:
            entry = self._entries[reservation_id]
            record = CostRecord(
                type="real",
                reservation_id=reservation_id,
                run_id=entry.run_id,
                at=self._clock(),
                amount_microusd=amount,
            )
            self._log.append_cost(record)
            self._apply(record)

    def _apply(self, record: CostRecord) -> None:
        # The cost belongs to the day of the reservation.
        known = self._entries.get(record.reservation_id)
        at = known.at if known else record.at
        self._entries[record.reservation_id] = _Entry(record.run_id, at, record.amount_microusd)


def _usd(amount: int) -> str:
    return f"${amount / 1_000_000:.4f}"
