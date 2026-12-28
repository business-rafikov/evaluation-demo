"""Small helpers that all scenarios of the generator use.

Examples are random numbers from the seed, company names and months.
"""

import datetime as dt
from dataclasses import dataclass

import numpy as np

SEED = 20260101


@dataclass(frozen=True)
class Split:
    """One case set. Splits never share a company or a random stream."""

    name: str
    cases: int
    number: int


SPLITS = (Split("development", 200, 1), Split("final", 450, 2))


def rng_for(scenario: int, split: Split, case: int) -> np.random.Generator:
    """Independent random numbers for every case."""
    return np.random.default_rng(np.random.SeedSequence([SEED, scenario, split.number, case]))


def company_name(scenario: int, split: Split, case: int) -> str:
    """Neutral name that can't belong to a real company."""
    return f"Company {scenario}{split.number}{case:04d}"


def add_months(year: int, month: int, count: int) -> tuple[int, int]:
    """Move forward by whole months."""
    index = year * 12 + month - 1 + count
    return index // 12, index % 12 + 1


def month_name(year: int, month: int) -> str:
    """Return a month as 2025-03."""
    return f"{year}-{month:02d}"


def days_in_month(year: int, month: int) -> int:
    """Return the number of days in a month."""
    following = dt.date(*add_months(year, month, 1), 1)
    return (following - dt.date(year, month, 1)).days


def money(cents: int) -> float:
    """Convert whole cents to an amount with two decimals."""
    return round(cents / 100, 2)
