> **Note, not part of the report:** this example compares two fake systems that are wrong on
> purpose in a known share of cases. It shows what a report looks like and says nothing
> about real AI. More: [results](../../README.md#results).

# Fake systems with known accuracy

**A:** Fake 70%, **B:** Fake 80%. Run `20261228-195725-e150`, case set `sums/demo`, finished.

## Verdict: NOT ENOUGH DATA

**Rule:** The data shows neither a clear winner nor that the systems are equivalent.

**Cases:** This run had 450 cases. The calculated number was 341, which gives a chance of about 80% for a decision if the real difference is 0 or 10.0 points. This run still gave no decision, which can happen by chance or when the real difference is between 0 and 10.0 points.

**For a clearer answer:** start a new run with 1250 cases, fixed in advance. That is enough to detect a difference of 5.0 points, half of the MID. Don't add cases to this run.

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

These metrics show in more detail where the systems differ. They never change the verdict: only the primary metric decides it.

- **Better:** whether a higher or a lower value is good.
- **B - A:** the difference between the systems. The 95% interval is its likely range.
- **p:** how likely a difference at least this large would be if both systems were equal. At 0.05 or below, luck alone is an unlikely explanation.
- **Correction of p:** the more metrics are compared, the more likely one of them looks different only by luck. The Holm correction raises the p-values to allow for this. The intervals are not corrected, so trust p if the two disagree.
- **Cases:** how many cases could be compared for this metric.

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
