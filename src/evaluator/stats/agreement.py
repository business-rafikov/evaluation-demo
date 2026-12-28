"""Measures how well two sources of scores agree.

It is used to compare the judge with the automatic scores and with a
person.
"""

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np
from scipy import stats
from statsmodels.stats.inter_rater import cohens_kappa


@dataclass(frozen=True)
class PassAgreement:
    """Agreement of two pass/fail judgements.

    Kappa is None when it is not defined.
    """

    answers: int
    raw: float
    kappa: float | None


@dataclass(frozen=True)
class NumericAgreement:
    """Agreement of two numeric scores.

    The correlation is None when a score never changes.
    """

    answers: int
    spearman: float | None
    mean_difference: float


def pass_agreement(first: Sequence[bool], second: Sequence[bool]) -> PassAgreement:
    """Raw agreement and Cohen's kappa."""
    kappa = weighted_kappa([int(x) for x in first], [int(x) for x in second], [0, 1])
    same = sum(x == y for x, y in zip(first, second, strict=True))
    return PassAgreement(len(first), same / len(first), kappa)


def weighted_kappa(
    first: Sequence[int], second: Sequence[int], scale: Sequence[int]
) -> float | None:
    """Kappa with quadratic weights for ordered scores.

    With two values it is Cohen's kappa.
    """
    if not first:
        raise ValueError("There are no answers to compare")
    table = np.zeros((len(scale), len(scale)))
    for x, y in zip(first, second, strict=True):
        table[scale.index(x), scale.index(y)] += 1
    if np.max(table.sum(axis=0)) == len(first) and np.max(table.sum(axis=1)) == len(first):
        # Both sources always gave one value, so chance agreement can't
        # be separated.
        return None
    # The library also calculates a standard error, which can fail. We
    # don't use it.
    with np.errstate(invalid="ignore", divide="ignore"):
        return float(cohens_kappa(table, wt="fc" if len(scale) > 2 else None).kappa)


def numeric_agreement(first: Sequence[float], second: Sequence[float]) -> NumericAgreement:
    """Spearman correlation and mean difference (second minus first)."""
    if not first:
        raise ValueError("There are no answers to compare")
    difference = float(np.mean(np.asarray(second) - np.asarray(first)))
    if len(first) < 3 or np.ptp(first) == 0 or np.ptp(second) == 0:
        return NumericAgreement(len(first), None, difference)
    return NumericAgreement(
        len(first), float(stats.spearmanr(first, second).statistic), difference
    )
