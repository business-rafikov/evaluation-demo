# Datasets

All companies, accounts and amounts are invented. `uv run python -m generator` writes
the same files again from a fixed seed. The code in `generator/` holds the text of each
question next to the rules for its data, because both must match. Systems and the service
use only the generated files: inputs in `dataset/`, questions and answer keys in
`evaluation/`. The files hold only our own generated data.

| Case set | Cases | Use |
| --- | --- | --- |
| `anomalies/development`, `forecasts/development` | 200 each | Tuning prompts and thresholds |
| `anomalies/final`, `forecasts/final` | 450 each | Final evaluation only |
| `sums/demo` | 450 | Simple additions for the fake systems, [see below](#sums). Not a financial scenario |

Every case is about another company, and no company is in two sets. Money in the
balances always follows: closing = opening + incoming - outgoing, except where an
error is planted.

## Anomalies

`data`: six months of `transactions` (id, date, direction, counterparty, account,
amount, reference), monthly `balances` and `notes`. The question explains each
anomaly type. `answer.anomalies` is a list of `id` (transaction or month) and `type`:

| Type | Meaning |
| --- | --- |
| `duplicate_payment` | The same invoice was paid twice |
| `unusual_amount` | Far above the usual amount for this counterparty |
| `unusual_timing` | Outgoing payment at a weekend |
| `changed_account` | The counterparty's account changed without a confirmation |
| `missing_payment` | A regular monthly payment is missing |
| `balance_mismatch` | The balances of a month don't add up |

About 35% of cases are clean. Many cases have unusual but legitimate events that a
note or a second invoice explains.

## Forecasts

`data`: 36 months of `history` (opening, incoming, outgoing, closing) and `notes`.
The answer has six monthly values for `incoming`, `outgoing` and `balance`.
Companies have a trend, seasonality, noise and sudden changes.

How the task is read:
- "1, 3 and 6 months" are the first one, three and six months of one monthly forecast.
- WAPE for incoming and outgoing covers all months up to that horizon.
- The balance error is measured at the end of month 1, 3 and 6, and divided by the
  average monthly outgoing amount of the last 12 known months.

## Sums

450 very simple tasks for the fake systems. They have nothing to do with finance or AI.
`data` has three `numbers`, for example 57, 67 and 94. The question is "Add the numbers",
and the correct answer is `sum`: 218.

**Why it exists:** the fake systems test our statistics, so we must know how often they are
right. Adding three numbers is so easy that a program never makes a mistake by accident.
A fake system is wrong only when it is told to be, for example in 30% of cases. Then we
can check that the service reports what we already know.

**Where it is used:** in the free demo, `config/runs/fake-systems.yaml`, and in the
[example report](example-report.md).
