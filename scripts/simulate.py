"""Checks with simulated runs that the statistics can be trusted.

The true result of each simulated run is known, so wrong verdicts can be
counted.

Full version: 2,000 runs per setting, compared with the pass marks in
CLAUDE.md. Short version (--short): 200 runs. It fails only if the
result can't be explained by chance.
"""

import argparse
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass

import numpy as np
from scipy.stats import binom

from demo.fake.app import FakeConfig, FakeSystem
from evaluator.stats.estimates import PairedScores, cases_needed
from evaluator.stats.verdict import Plan, Verdict, choose_test, compare, decide

MID, LEVEL, POWER = 0.10, 0.05, 0.80
MAX_FALSE_ALARMS, MIN_POWER, COVERAGE = 0.06, 0.75, (0.93, 0.97)
CHANCE = 0.001
# Fewer than in real runs, to save time. This makes the simulated
# results slightly less exact.
RESAMPLES = 1_999


@dataclass(frozen=True)
class Setting:
    """One pair of fake systems.

    shared: both systems find the same cases difficult.
    """

    name: str
    accuracy_a: float
    accuracy_b: float
    repeats: int
    noise_b: float = 0.0
    shared: bool = False
    cases_per_company: int = 1

    @property
    def difference(self) -> float:
        """The true difference."""
        return self.accuracy_b - self.accuracy_a


EQUAL = [
    Setting("1 repeat, unrelated errors", 0.55, 0.55, 1),
    Setting("3 repeats, unrelated errors", 0.55, 0.55, 3),
    Setting("3 repeats, varying answers", 0.55, 0.55, 3, noise_b=0.5),
    Setting("3 repeats, shared errors", 0.70, 0.70, 3, noise_b=0.5, shared=True),
    Setting("3 repeats, high pass rate", 0.90, 0.90, 3, noise_b=0.5),
    Setting("3 repeats, 3 cases per company", 0.55, 0.55, 3, noise_b=0.5, cases_per_company=3),
]
DIFFERENT = [
    Setting("1 repeat, unrelated errors", 0.50, 0.60, 1),
    Setting("3 repeats, unrelated errors", 0.50, 0.60, 3),
    Setting("3 repeats, varying answers", 0.50, 0.60, 3, noise_b=0.5),
    Setting("3 repeats, shared errors", 0.65, 0.75, 3, noise_b=0.5, shared=True),
    Setting("3 repeats, high pass rate", 0.80, 0.90, 3, noise_b=0.5),
]


def draw(setting: Setting, cases: int, seed: int) -> PairedScores:
    """Ask both fake systems about all cases."""
    systems = [
        FakeSystem(FakeConfig(accuracy=setting.accuracy_a, seed=2 * seed)),
        FakeSystem(
            FakeConfig(
                accuracy=setting.accuracy_b,
                seed=2 * seed + (0 if setting.shared else 1),
                repeat_noise=setting.noise_b,
            )
        ),
    ]
    companies = [str(number // setting.cases_per_company) for number in range(cases)]
    means = []
    for system in systems:
        # Cases of one company get the same difficulty, so they are
        # fully dependent.
        rates = {
            company: float(np.mean([system.is_correct(company) for _ in range(setting.repeats)]))
            for company in dict.fromkeys(companies)
        }
        means.append(np.array([rates[company] for company in companies]))
    return PairedScores(means[0], means[1], companies)


def make_plan(setting: Setting, cases: int) -> Plan:
    """Fix the plan before the run."""
    test = choose_test(
        is_rate=True,
        repeats=setting.repeats,
        one_case_per_company=setting.cases_per_company == 1,
    )
    return Plan(test, True, True, setting.repeats, MID, LEVEL, POWER, cases)


def calculate_cases(setting: Setting) -> int:
    """Return the cases needed for the MID, from a large pilot."""
    pilot = draw(setting, 20_000, 10_000_000)
    return cases_needed(float(np.var(pilot.b - pilot.a, ddof=1)), MID, LEVEL, POWER, 100)


def simulate(work: tuple[Setting, int, int, int]) -> Counter[str]:
    """Run a part of the simulated runs and count the results."""
    setting, cases, first, last = work
    plan, count = make_plan(setting, cases), Counter[str]()
    for seed in range(first, last):
        result = compare(draw(setting, cases, seed), plan, np.random.default_rng(seed), RESAMPLES)
        count[decide(result, plan, 0, 0).verdict] += 1
        count["covered"] += result.interval_95.low <= setting.difference <= result.interval_95.high
    return count


def within(observed: int, runs: int, low: float, high: float, short: bool) -> bool:
    """Compare a share with its mark.

    The short version allows for chance.
    """
    if not short:
        return low <= observed / runs <= high
    return bool(
        binom.sf(observed - 1, runs, high) > CHANCE and binom.cdf(observed, runs, low) > CHANCE
    )


def main() -> int:
    """Run all settings and print a table."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--short", action="store_true")
    short = parser.parse_args().short
    runs, parts = (200, 4) if short else (2_000, 20)
    failed = False
    print(
        "| Setting | True difference | Cases | Wrong verdict | Found | Equivalent | Coverage | |"
    )
    print("| --- | --- | --- | --- | --- | --- | --- | --- |")
    settings = [*EQUAL[1:3], DIFFERENT[2]] if short else [*EQUAL, *DIFFERENT]
    with ProcessPoolExecutor() as pool:
        for setting in settings:
            equal = setting in EQUAL
            cases = 450 if equal else calculate_cases(setting)
            step = runs // parts
            work = [(setting, cases, part * step, (part + 1) * step) for part in range(parts)]
            count = sum(pool.map(simulate, work), Counter[str]())
            a, b = count[Verdict.A_BETTER], count[Verdict.B_BETTER]
            ok = within(count["covered"], runs, *COVERAGE, short)
            if equal:
                ok = ok and within(a + b, runs, 0, MAX_FALSE_ALARMS, short)
            else:
                ok = ok and within(b, runs, MIN_POWER, 1, short)
            failed = failed or not ok
            shares = [
                f"{(a + b if equal else a) / runs:.1%}",
                "-" if equal else f"{b / runs:.1%}",
                f"{count[Verdict.EQUIVALENT] / runs:.1%}",
                f"{count['covered'] / runs:.1%}",
            ]
            print(
                f"| {setting.name} | {setting.difference * 100:.0f} points | {cases} | "
                f"{' | '.join(shares)} | {'ok' if ok else 'MISSED'} |",
                flush=True,
            )
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
