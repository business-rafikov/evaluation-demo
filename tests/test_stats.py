"""Statistics compared with published examples and independent calculations."""

import numpy as np
import pytest
from scipy import stats

from evaluator.stats.agreement import numeric_agreement, pass_agreement, weighted_kappa
from evaluator.stats.estimates import (
    PairedScores,
    bootstrap_means,
    case_variance,
    cases_needed,
    cases_to_detect,
    holm,
    mcnemar_test,
    mean_interval,
    percentile_interval,
    permutation_test,
    wilson_interval,
)
from evaluator.stats.verdict import Plan, Verdict, choose_test, compare, decide

# Darwin's data on plant heights, used by Fisher (1935) for the first paired permutation test.
DARWIN = [49, -67, 8, 16, 6, 23, 28, 41, 14, 29, 56, 24, 75, 60, -48]


def rng(seed: int = 1) -> np.random.Generator:
    return np.random.default_rng(seed)


def paired(a: list[float], b: list[float], group: list[str] | None = None) -> PairedScores:
    names = group or [str(number) for number in range(len(a))]
    return PairedScores(np.array(a, float), np.array(b, float), names)


def outcomes(both: int, only_a: int, only_b: int, neither: int) -> PairedScores:
    a = [1.0] * (both + only_a) + [0.0] * (only_b + neither)
    b = [1.0] * both + [0.0] * only_a + [1.0] * only_b + [0.0] * neither
    return paired(a, b)


def plan(cases: int, **changes: object) -> Plan:
    values: dict[str, object] = {
        "test": "mcnemar",
        "is_rate": True,
        "higher_is_better": True,
        "repeats": 1,
        "mid": 0.10,
        "significance_level": 0.05,
        "power": 0.80,
        "planned_cases": cases,
    }
    return Plan(**(values | changes))  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("passed", "cases", "low", "high"),
    [(81, 263, 0.2553, 0.3662), (15, 148, 0.0624, 0.1605), (0, 20, 0.0, 0.1611)],
)
def test_wilson_matches_newcombe_1998(passed: int, cases: int, low: float, high: float) -> None:
    interval = wilson_interval(passed, cases)
    assert (interval.low, interval.high) == pytest.approx((low, high), abs=5e-5)


def test_mcnemar_matches_binomial_test() -> None:
    # Agresti, Categorical Data Analysis: 150 and 86 people changed their opinion.
    expected = stats.binomtest(86, 236, 0.5).pvalue
    assert mcnemar_test(outcomes(794, 150, 86, 570)) == pytest.approx(expected, rel=1e-9)
    assert mcnemar_test(outcomes(5, 0, 0, 5)) == 1.0


def test_mcnemar_refuses_wrong_data() -> None:
    with pytest.raises(ValueError, match="pass/fail"):
        mcnemar_test(paired([0.5, 1], [1, 1]))
    with pytest.raises(ValueError, match="independent"):
        mcnemar_test(paired([0, 1], [1, 1], ["x", "x"]))


def test_permutation_matches_fisher_1935() -> None:
    # 1,726 of all 32,768 sign changes are at least as extreme.
    scores = paired([0.0] * 15, [float(value) for value in DARWIN])
    assert permutation_test(scores, rng(), resamples=40_000) == pytest.approx(1726 / 32768)


def test_permutation_equals_mcnemar_for_single_pass_fail_results() -> None:
    scores = outcomes(100, 20, 38, 50)
    assert permutation_test(scores, rng()) == pytest.approx(mcnemar_test(scores), abs=0.006)


def test_permutation_swaps_whole_companies() -> None:
    # Ten equal cases of one company are one observation, not ten.
    a, b = [0.0] * 30, [1.0] * 30
    group = [str(number // 10) for number in range(30)]
    assert permutation_test(paired(a, b, group), rng()) == pytest.approx(0.25)
    assert permutation_test(paired(a, b), rng()) < 0.001
    assert permutation_test(paired(a, a), rng()) == 1.0
    assert permutation_test(paired(a, b, ["x"] * 30), rng()) == 1.0


def test_bootstrap_matches_the_formula_for_large_samples() -> None:
    values = rng(5).normal(10, 2, 2000)
    names = [str(number) for number in range(2000)]
    interval = percentile_interval(bootstrap_means(values, names, rng()), 0.95)
    error = 1.96 * values.std(ddof=1) / 2000**0.5
    expected = (values.mean() - error, values.mean() + error)
    assert (interval.low, interval.high) == pytest.approx(expected, abs=0.006)


def test_bootstrap_is_wider_when_cases_share_a_company() -> None:
    values = np.repeat(rng(5).normal(0, 1, 40), 10)
    alone = bootstrap_means(values, [str(number) for number in range(400)], rng()).std()
    grouped = bootstrap_means(values, [str(number // 10) for number in range(400)], rng()).std()
    assert grouped / alone == pytest.approx(10**0.5, rel=0.05)


def test_pass_rate_interval_methods() -> None:
    names = [str(number) for number in range(50)]
    mixed = np.array([1.0, 0.0] * 25)
    one = mean_interval(mixed, names, is_rate=True, repeats=1, rng=rng())
    several = mean_interval(mixed, names, is_rate=True, repeats=3, rng=rng())
    same = mean_interval(np.ones(50), names, is_rate=True, repeats=3, rng=rng())
    assert (one.method, several.method) == ("Wilson interval", "Bootstrap over cases")
    assert same.high == pytest.approx(1.0)
    assert 0.9 < same.low < 0.95
    assert "same result" in same.method


def test_holm_example() -> None:
    assert holm([0.01, 0.04, 0.03, 0.005]) == pytest.approx([0.03, 0.06, 0.06, 0.02])
    assert holm([]) == []


def test_kappa_matches_published_example() -> None:
    # 50 grant applications, two readers: 20 yes/yes, 5 yes/no, 10 no/yes, 15 no/no.
    first = [True] * 25 + [False] * 25
    second = [True] * 20 + [False] * 5 + [True] * 10 + [False] * 15
    result = pass_agreement(first, second)
    assert (result.raw, result.kappa) == pytest.approx((0.7, 0.4))
    assert pass_agreement([True] * 5, [True] * 5).kappa is None


def test_weighted_kappa_matches_its_definition() -> None:
    first, second = [1, 1, 2, 3, 3, 2], [1, 2, 2, 3, 1, 3]
    observed = np.mean([(x - y) ** 2 for x, y in zip(first, second, strict=True)])
    expected = np.mean([(x - y) ** 2 for x in first for y in second])
    assert weighted_kappa(first, second, [1, 2, 3]) == pytest.approx(1 - observed / expected)


def test_spearman_matches_published_example() -> None:
    iq = [106, 100, 86, 101, 99, 103, 97, 113, 112, 110]
    television = [7, 27, 2, 50, 28, 29, 20, 12, 6, 17]
    result = numeric_agreement(iq, television)
    assert result.spearman == pytest.approx(-29 / 165)
    assert numeric_agreement([1, 1, 1], [1, 2, 3]).spearman is None


def test_cases_needed_matches_the_textbook_formula() -> None:
    # (1.95996 + 0.84162)^2 = 7.849 and (1.64485 + 1.28155)^2 = 8.564
    assert cases_needed(0.49, 0.10, 0.05, 0.80, 100) == 420
    assert cases_needed(0.49, 0.10, 0.01, 0.80, 100) == 573
    assert cases_needed(0.0, 0.10, 0.05, 0.80, 100) == 100
    # (1.95996 + 0.84162)^2 x 0.4 / 0.05^2
    assert cases_to_detect(0.4, 0.05, 0.05, 0.80) == 1256


def test_variance_of_single_and_grouped_cases() -> None:
    scores = paired([0, 0, 0, 0], [1, 0, 1, 1])
    assert case_variance(scores) == pytest.approx(0.25)
    values = [float(x) for x in rng(2).normal(0, 1, 50).repeat(4)]
    grouped = paired([0.0] * 200, values, [str(number // 4) for number in range(200)])
    assert case_variance(grouped) == pytest.approx(4 * np.var(values[::4], ddof=1))


@pytest.mark.parametrize(
    ("scores", "changes", "verdict"),
    [
        (outcomes(200, 10, 60, 130), {}, Verdict.B_BETTER),
        (outcomes(200, 60, 10, 130), {}, Verdict.A_BETTER),
        (outcomes(200, 60, 10, 130), {"higher_is_better": False}, Verdict.B_BETTER),
        (outcomes(250, 20, 20, 110), {}, Verdict.EQUIVALENT),
        (outcomes(20, 6, 9, 15), {}, Verdict.NOT_ENOUGH_DATA),
        (outcomes(40, 0, 0, 10), {}, Verdict.NOT_ENOUGH_DATA),
    ],
)
def test_verdicts(scores: PairedScores, changes: dict[str, object], verdict: Verdict) -> None:
    settings = plan(scores.cases, **changes)
    assert decide(compare(scores, settings, rng()), settings, 0, 0).verdict is verdict


def test_small_but_significant_difference_is_equivalent_and_mentioned() -> None:
    scores = outcomes(900, 10, 40, 50)
    decision = decide(compare(scores, plan(1000), rng()), plan(1000), 0, 0)
    assert decision.verdict is Verdict.EQUIVALENT
    assert "statistically significant" in decision.notes[0]


def test_invalid_comes_first() -> None:
    scores = outcomes(200, 10, 60, 130)
    result = compare(scores, plan(400), rng())
    assert decide(result, plan(400), 20, 0).verdict is Verdict.B_BETTER
    assert decide(result, plan(400), 21, 0).verdict is Verdict.INVALID
    assert decide(result, plan(400), 0, 1).verdict is Verdict.INVALID
    assert decide(None, plan(400), 0, 0).verdict is Verdict.INVALID


def test_same_seed_gives_the_same_result() -> None:
    scores = outcomes(60, 20, 30, 40)
    settings = plan(150, test="permutation", repeats=3)
    assert compare(scores, settings, rng()) == compare(scores, settings, rng())


def test_test_is_chosen_from_the_design() -> None:
    assert choose_test(is_rate=True, repeats=1, one_case_per_company=True) == "mcnemar"
    assert choose_test(is_rate=True, repeats=3, one_case_per_company=True) == "permutation"
    assert choose_test(is_rate=True, repeats=1, one_case_per_company=False) == "permutation"
    assert choose_test(is_rate=False, repeats=1, one_case_per_company=True) == "permutation"
