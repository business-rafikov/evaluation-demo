# Statistics

The rules are in `CLAUDE.md`. This file explains the methods and the number of
cases. The code is in `src/evaluator/stats/`. It uses SciPy and statsmodels and is
tested against published examples.

## Methods

| Method | What it does | Don't use it when |
| --- | --- | --- |
| Wilson interval | Range for a pass rate | there are several repeats, or several cases per company |
| Bootstrap over cases | Resamples cases to get a range | there are few cases, or all results are the same |
| Exact McNemar test | Compares only the cases where A and B differ | there are several repeats, a numeric score, or several cases per company |
| Paired permutation test | Randomly swaps A and B within each case | cases are not paired |
| Paired bootstrap interval | Range for the difference | there are few cases, or all differences are the same |
| Cohen's kappa | Agreement beyond chance | nearly all labels are the same: read raw agreement too |
| Weighted kappa | The same for ordered scores | the scores have no order |
| Spearman correlation | Whether two scores rank answers alike | you need to know if the values are equal: read the mean difference |
| Holm correction | Corrects p-values of many secondary metrics | for the primary metric: there is only one |

If several cases come from one company, companies are resampled and swapped
instead of cases, also when there is one repeat.

## Number of cases

Formula: `cases = factor x variance of the case differences / MID^2`

- Factor 7.85 finds a real difference equal to the MID (5% significance, 80%
  power).
- Factor 8.56 confirms that two equal systems are equivalent (80% power).
- For "not enough data", the report uses the larger factor, so that a new run of
  that size can support either result.
- If a run already has that number and still gives no decision, the report also shows
  the number for a real difference of half the MID (factor 7.85). It never uses the
  observed difference.

I simulated the whole verdict procedure, 2,000 runs per row, with 3 repeats and a
MID of 10 points. System A is stable, like the baseline. Pass rates are near 50%,
which is the hardest situation.

| How the systems relate | Cases | Finds a 10-point difference | Confirms equal systems |
| --- | --- | --- | --- |
| Unrelated errors, stable AI answers | 200 | 46% | 26% |
| | 300 | 67% | 57% |
| | 400 | 80% | 75% |
| | **450** | **83%** | **82%** |
| Unrelated errors, varying AI answers | 200 | 57% | 44% |
| | **450** | **89%** | **90%** |
| Partly shared errors, varying AI answers | 200 | 72% | 65% |
| | **450** | **95%** | **97%** |

With 450 cases and equal systems, a wrong "better" verdict appeared in 0.3-5.1%
of runs. The 95% interval contained the true difference in 94.3-95.5% of runs.

**Decision: 450 final cases and 200 development cases per scenario.**

- 450 still leaves 427 cases if the allowed 5% are excluded.
- If the systems' errors tend to be opposite, even 450 can be too few. The
  verdict is then "not enough data".
- More repeats help little. With 400 cases and varying AI answers, power was 78%
  with 1 repeat, 88% with 3 and 89% with 5.
- 200 development cases give a pass rate within about 7 points, 100 within about
  10 points.
- After tuning, the number is checked again with the variance measured on
  development cases, and fixed before the final run.

## Simulations of the finished module

`uv run python -m scripts.simulate`, 2,000 runs per row, on 2026-12-26. The module
reaches all three pass marks: at most 6% wrong verdicts, at least 75% power, and 93-97%
coverage.

| Setting | True difference | Cases | Wrong verdict | Found | Equivalent | Coverage | |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1 repeat, unrelated errors | 0 points | 450 | 3.6% | - | 83.7% | 95.9% | ok |
| 3 repeats, unrelated errors | 0 points | 450 | 3.4% | - | 83.7% | 95.9% | ok |
| 3 repeats, varying answers | 0 points | 450 | 5.0% | - | 93.2% | 94.4% | ok |
| 3 repeats, shared errors | 0 points | 450 | 0.0% | - | 100.0% | 94.0% | ok |
| 3 repeats, high pass rate | 0 points | 450 | 0.0% | - | 100.0% | 94.3% | ok |
| 3 repeats, 3 cases per company | 0 points | 450 | 4.2% | - | 29.4% | 94.8% | ok |
| 1 repeat, unrelated errors | 10 points | 416 | 0.0% | 81.3% | 4.5% | 95.5% | ok |
| 3 repeats, unrelated errors | 10 points | 416 | 0.0% | 81.0% | 4.5% | 95.5% | ok |
| 3 repeats, varying answers | 10 points | 312 | 0.0% | 80.3% | 4.7% | 95.3% | ok |
| 3 repeats, shared errors | 10 points | 132 | 0.0% | 79.2% | 6.2% | 94.0% | ok |
| 3 repeats, high pass rate | 10 points | 175 | 0.0% | 83.4% | 4.9% | 94.7% | ok |

- "Wrong verdict": a better verdict for equal systems, or for the worse system.
- The rows with 10 points use the number of cases that `cases_needed` calculates.
- The simulation uses 1,999 resamples to save time. Real runs use 9,999.
- With shared errors and equal systems, A and B give the same answers, so a wrong
  verdict is impossible.

## Additions to the rules (approved)

1. **Minimum for EQUIVALENT: 100 cases.** The bootstrap is unreliable in small
   runs. If A and B never differ, the interval has zero width and the verdict is
   EQUIVALENT even with a few cases. In one simulation with a real 10-point
   difference and 20 cases, this wrong verdict appeared in 12% of runs, instead
   of at most 5%. Below 100 cases the verdict is NOT ENOUGH DATA.
2. **Pass rate when every case has the same result.** The bootstrap would give an
   interval of zero width, for example 100% to 100%. Use the Wilson interval on
   the number of cases (or companies) instead, and say so in the report.
