"""Statistical methods for comparing two systems on the same cases.

It contains confidence intervals, significance tests and the number of
cases needed. verdict.py uses them to decide.
"""

import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np
from numpy.typing import NDArray
from scipy import stats
from statsmodels.stats.contingency_tables import mcnemar
from statsmodels.stats.multitest import multipletests
from statsmodels.stats.proportion import proportion_confint

RESAMPLES = 9_999
# Limits memory: resamples are processed in groups.
_BATCH = 1_000

type Floats = NDArray[np.float64]


@dataclass(frozen=True)
class Interval:
    """A confidence interval and the method that produced it."""

    low: float
    high: float
    level: float
    method: str


@dataclass(frozen=True)
class PairedScores:
    """Scores of both systems for the same cases.

    Repeats are already averaged.

    group: the company of each case. Cases of one company are resampled
    together.
    """

    a: Floats
    b: Floats
    group: Sequence[str]

    def __post_init__(self) -> None:
        """Check that every case has both scores."""
        if not len(self.a) == len(self.b) == len(self.group):
            raise ValueError("Both systems need a score for every case")
        if len(self.a) == 0:
            raise ValueError("There are no cases")

    @property
    def cases(self) -> int:
        """Number of cases."""
        return len(self.a)

    @property
    def difference(self) -> float:
        """Mean of B minus mean of A."""
        return float(np.mean(self.b - self.a))


def wilson_interval(passed: float, cases: int, level: float = 0.95) -> Interval:
    """Interval for a pass rate with one independent result per case."""
    low, high = proportion_confint(passed, cases, alpha=1 - level, method="wilson")
    return Interval(float(low), float(high), level, "Wilson interval")


def group_totals(values: Floats, group: Sequence[str]) -> tuple[Floats, Floats]:
    """Return the sum of the values and the cases of each group."""
    _, index = np.unique(np.asarray(group), return_inverse=True)
    return (
        np.bincount(index, weights=values).astype(np.float64),
        np.bincount(index).astype(np.float64),
    )


def _ratio(total: Any, count: Any, axis: int = -1) -> Any:
    return np.sum(total, axis=axis) / np.sum(count, axis=axis)


def bootstrap_means(
    values: Floats, group: Sequence[str], rng: np.random.Generator, resamples: int = RESAMPLES
) -> Floats:
    """Resample whole groups and return the mean of every resample."""
    total, count = group_totals(values, group)
    if len(total) == 1 or np.ptp(values) == 0:
        return np.full(resamples, float(np.mean(values)))
    result = stats.bootstrap(
        (total, count),
        _ratio,
        paired=True,
        vectorized=True,
        n_resamples=resamples,
        batch=_BATCH,
        method="percentile",
        rng=rng,
    )
    return np.asarray(result.bootstrap_distribution, dtype=np.float64)


def percentile_interval(means: Floats, level: float) -> Interval:
    """Return the middle part of the bootstrap results."""
    low, high = np.quantile(means, [(1 - level) / 2, (1 + level) / 2])
    return Interval(float(low), float(high), level, "Bootstrap over cases")


def mean_interval(
    values: Floats,
    group: Sequence[str],
    *,
    is_rate: bool,
    repeats: int,
    rng: np.random.Generator,
    resamples: int = RESAMPLES,
) -> Interval:
    """95% interval for the mean score of one system."""
    groups = len(set(group))
    if is_rate and groups == len(values) and repeats == 1:
        return wilson_interval(float(np.sum(values)), len(values))
    if is_rate and np.ptp(values) == 0:
        # The bootstrap would give an interval of zero width.
        interval = wilson_interval(float(values[0]) * groups, groups)
        reason = "Wilson interval, because all cases have the same result"
        return Interval(interval.low, interval.high, interval.level, reason)
    return percentile_interval(bootstrap_means(values, group, rng, resamples), 0.95)


def mcnemar_test(scores: PairedScores) -> float:
    """Exact McNemar test for pass/fail.

    It needs one repeat and one case per company.
    """
    if not np.isin(np.concatenate([scores.a, scores.b]), [0.0, 1.0]).all():
        raise ValueError("The McNemar test needs one pass/fail result per case")
    if len(set(scores.group)) != scores.cases:
        raise ValueError("The McNemar test needs independent cases")
    only_a = int(np.sum(scores.a > scores.b))
    only_b = int(np.sum(scores.b > scores.a))
    if only_a + only_b == 0:
        return 1.0
    return float(mcnemar([[0, only_a], [only_b, 0]], exact=True).pvalue)


def permutation_test(
    scores: PairedScores, rng: np.random.Generator, resamples: int = RESAMPLES
) -> float:
    """Swap A and B at random within each company. Two-sided p-value."""
    total_a, count = group_totals(scores.a, scores.group)
    total_b, _ = group_totals(scores.b, scores.group)
    different = total_a != total_b
    if not different.any():
        return 1.0
    cases = float(np.sum(count))

    def statistic(a: Any, b: Any, axis: int = -1) -> Any:
        return np.sum(b - a, axis=axis) / cases

    if different.sum() == 1:
        # Swapping one group gives only two equally likely results.
        return 1.0
    # Groups without a difference never change the statistic.
    result = stats.permutation_test(
        (total_a[different], total_b[different]),
        statistic,
        permutation_type="samples",
        vectorized=True,
        n_resamples=resamples,
        batch=_BATCH,
        rng=rng,
    )
    return float(result.pvalue)


def holm(p_values: Sequence[float]) -> list[float]:
    """Correct the p-values of several secondary metrics."""
    if not p_values:
        return []
    return [float(value) for value in multipletests(p_values, method="holm")[1]]


def case_variance(scores: PairedScores) -> float:
    """Return the variance of the case differences.

    It includes the effect of several cases per company.
    """
    difference = scores.b - scores.a
    total, count = group_totals(difference, scores.group)
    groups = len(total)
    if groups < 2:
        return 0.0
    residuals = total - count * scores.difference
    squared_error = float(np.sum(residuals**2)) / scores.cases**2 * groups / (groups - 1)
    return squared_error * scores.cases


def cases_to_detect(
    variance: float, difference: float, significance_level: float, power: float
) -> int:
    """Return the number of cases that shows such a difference."""
    factor = (stats.norm.ppf(1 - significance_level / 2) + stats.norm.ppf(power)) ** 2
    return math.ceil(float(factor) * variance / difference**2)


def cases_needed(
    variance: float, mid: float, significance_level: float, power: float, minimum: int
) -> int:
    """Return the number of cases needed for a decision.

    It can show a difference of one MID, or that the systems are
    equivalent.

    It uses the MID and the observed variation, never the observed
    difference.
    """
    better = stats.norm.ppf(1 - significance_level / 2) + stats.norm.ppf(power)
    # Two one-sided tests at 5% belong to the 90% interval of the
    # EQUIVALENT rule.
    equivalent = stats.norm.ppf(0.95) + stats.norm.ppf((1 + power) / 2)
    factor = max(better, equivalent) ** 2
    return max(minimum, math.ceil(factor * variance / mid**2))
