# Fake systems with known accuracy

**A:** Fake 70%, **B:** Fake 80%. Run `20261226-154423-d835`, case set `sums/demo`, finished.

## Verdict: NOT ENOUGH DATA

**Rule:** The data shows neither a clear winner nor that the systems are equivalent.

The run already has the calculated number of cases. The real difference is probably close to the MID, so a new run of the same size can also end without a decision.

**Cases needed:** 341 in total by calculation. This run had 450.

**Limitations**

- The verdict covers only the primary metric on this case set. It doesn't cover cost, speed or other kinds of cases.
- With one repeat, the report can't show how much the answers vary.

## Primary metric: `sum.passed`

|  | Pass rate | 95% confidence interval | Method |
| --- | --- | --- | --- |
| A: Fake 70% | 71.8% | 67.4% to 75.7% | Wilson interval |
| B: Fake 80% | 77.1% | 73.0% to 80.8% | Wilson interval |

- **Difference (B - A):** +5.3 points
- 95% confidence interval: -0.4 points to +11.1 points
- 90% confidence interval: +0.4 points to +10.2 points
- p-value: 0.086 (exact McNemar test)
- Minimum important difference: 10.0 points
- Cases compared: 450 of 450, 1 repeat(s) each
- Higher is better

## Secondary metrics

For information only. The p-values have a Holm correction.

| Metric | Better | A | B | B - A | 95% interval | p | Cases |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `sum.absolute_error` | lower | 0.2822 | 0.2289 | -0.05333 | -0.1111 to +0.004444 | 0.082 | 450 |

## Agreement between scores

There are no judge scores to compare.

## Cost and speed

| System | Calls | Cost | Tokens in / out | Median time | 95th percentile |
| --- | --- | --- | --- | --- | --- |
| A: Fake 70% | 450 | $0.0000 | 0 / 0 | 0.01 s | 0.01 s |
| B: Fake 80% | 450 | $0.0000 | 0 / 0 | 0.01 s | 0.01 s |

Judge: $0.0000. The time is that of the last attempt of each call. Costs of external systems are what they report.

## Failed and excluded cases

0 failed answers (they count against the system), 0 excluded cases (left out for both systems), 0 unfinished cases.

## How to repeat this run

- Case set hash: `e356a8aa65613af5e46a17624a794b039926999e212fdebbc4a1c25fd0bac2e1`
- Seed: 1
- Significance level 0.05, target power 0.8
