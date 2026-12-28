"""Compares the two systems and decides the verdict.

The result is A BETTER, B BETTER, EQUIVALENT, NOT ENOUGH DATA or
INVALID. The rules and their order are in CLAUDE.md.
"""

from dataclasses import dataclass
from enum import StrEnum
from typing import Literal

import numpy as np

from evaluator.stats.estimates import (
    RESAMPLES,
    Interval,
    PairedScores,
    bootstrap_means,
    case_variance,
    cases_needed,
    cases_to_detect,
    mcnemar_test,
    mean_interval,
    percentile_interval,
    permutation_test,
)

MAX_EXCLUDED_SHARE = 0.05
MIN_CASES_FOR_EQUIVALENT = 100

type TestName = Literal["mcnemar", "permutation"]


class Verdict(StrEnum):
    """Possible results of a run."""

    INVALID = "INVALID"
    EQUIVALENT = "EQUIVALENT"
    A_BETTER = "A BETTER"
    B_BETTER = "B BETTER"
    NOT_ENOUGH_DATA = "NOT ENOUGH DATA"


@dataclass(frozen=True)
class Plan:
    """Decisions made before the run.

    is_rate: the metric is pass/fail.
    """

    test: TestName
    is_rate: bool
    higher_is_better: bool
    repeats: int
    mid: float
    significance_level: float
    power: float
    planned_cases: int


@dataclass(frozen=True)
class Comparison:
    """All numbers behind the verdict. The difference is B minus A."""

    cases: int
    mean_a: float
    mean_b: float
    interval_a: Interval
    interval_b: Interval
    difference: float
    interval_95: Interval
    interval_90: Interval
    test: TestName
    p_value: float
    variance: float
    cases_needed: int
    cases_for_half_mid: int


@dataclass(frozen=True)
class Decision:
    """The verdict and the rule that produced it."""

    verdict: Verdict
    rule: str
    notes: tuple[str, ...] = ()


def choose_test(*, is_rate: bool, repeats: int, one_case_per_company: bool) -> TestName:
    """Choose the test from the design of a run, not its results."""
    return "mcnemar" if is_rate and repeats == 1 and one_case_per_company else "permutation"


def compare(
    scores: PairedScores, plan: Plan, rng: np.random.Generator, resamples: int = RESAMPLES
) -> Comparison:
    """Compare both systems on the primary metric."""

    def interval(values: np.ndarray[tuple[int], np.dtype[np.float64]]) -> Interval:
        return mean_interval(
            values,
            scores.group,
            is_rate=plan.is_rate,
            repeats=plan.repeats,
            rng=rng,
            resamples=resamples,
        )

    means = bootstrap_means(scores.b - scores.a, scores.group, rng, resamples)
    p_value = (
        mcnemar_test(scores)
        if plan.test == "mcnemar"
        else permutation_test(scores, rng, resamples)
    )
    variance = case_variance(scores)
    return Comparison(
        cases=scores.cases,
        mean_a=float(np.mean(scores.a)),
        mean_b=float(np.mean(scores.b)),
        interval_a=interval(scores.a),
        interval_b=interval(scores.b),
        difference=scores.difference,
        interval_95=percentile_interval(means, 0.95),
        interval_90=percentile_interval(means, 0.90),
        test=plan.test,
        p_value=p_value,
        variance=variance,
        cases_needed=cases_needed(
            variance, plan.mid, plan.significance_level, plan.power, MIN_CASES_FOR_EQUIVALENT
        ),
        cases_for_half_mid=cases_to_detect(
            variance, plan.mid / 2, plan.significance_level, plan.power
        ),
    )


def decide(comparison: Comparison | None, plan: Plan, excluded: int, unfinished: int) -> Decision:
    """Apply the verdict rules in their fixed order."""
    if unfinished:
        return Decision(
            Verdict.INVALID, f"The run is incomplete: {unfinished} cases not finished."
        )
    if excluded > MAX_EXCLUDED_SHARE * plan.planned_cases:
        share = excluded / plan.planned_cases
        return Decision(
            Verdict.INVALID,
            f"{excluded} of {plan.planned_cases} cases ({share:.1%}) were excluded. "
            f"The limit is {MAX_EXCLUDED_SHARE:.0%}.",
        )
    if comparison is None:
        return Decision(Verdict.INVALID, "There are no cases to compare.")

    significant = comparison.p_value <= plan.significance_level
    low, high = comparison.interval_90.low, comparison.interval_90.high
    inside = -plan.mid < low and high < plan.mid
    notes: list[str] = []
    if inside and comparison.cases >= MIN_CASES_FOR_EQUIVALENT:
        if significant:
            notes.append(
                "The difference is statistically significant, but too small to matter in practice."
            )
        return Decision(
            Verdict.EQUIVALENT,
            "The 90% confidence interval of the difference is fully inside -MID to +MID.",
            tuple(notes),
        )
    if inside:
        notes.append(
            f"The interval is inside -MID to +MID, but EQUIVALENT needs at least "
            f"{MIN_CASES_FOR_EQUIVALENT} cases."
        )

    excludes_zero = comparison.interval_95.low > 0 or comparison.interval_95.high < 0
    if significant and excludes_zero:
        b_wins = (comparison.difference > 0) == plan.higher_is_better
        return Decision(
            Verdict.B_BETTER if b_wins else Verdict.A_BETTER,
            "The primary test is significant and the 95% confidence interval excludes zero.",
            tuple(notes),
        )
    if significant:
        notes.append("The primary test is significant, but the 95% interval includes zero.")
    return Decision(
        Verdict.NOT_ENOUGH_DATA,
        "The data shows neither a clear winner nor that the systems are equivalent.",
        tuple(notes),
    )
