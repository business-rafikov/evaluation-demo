# Evaluation demo

A service that compares two AI-based systems on the same test cases. It reports whether
one is really better, or whether the data is not enough to decide.

## The problem

System B passes 77% of test cases and system A passes 72%. Is B better, or was it luck?
A simple comparison of two numbers can't tell. This service fixes the test and the number
of cases before the run, treats both systems the same, and gives one of five verdicts:

| Verdict | Meaning |
| --- | --- |
| A BETTER, B BETTER | The difference is real |
| EQUIVALENT | Any difference is too small to matter |
| NOT ENOUGH DATA | No decision possible. The report says how many cases are needed |
| INVALID | The run is incomplete, or too many cases were excluded |

## Quick start

Needs only Docker with Compose. It costs nothing: without an API key, AI answers are fake.

```bash
docker compose up --build --detach --wait
```

```bash
docker compose exec evaluator python -m evaluator run config/runs/fake-systems.yaml
```

More commands: [demo instructions](claude/main/demo.md). Settings for a real AI model:
[`.env.ai.example`](.env.ai.example), explained in [costs](claude/main/costs.md#turn-on-real-ai-calls).

## How it works

```mermaid
flowchart LR
    cases[(Test cases)] --> evaluator[Evaluation service]
    evaluator <-->|same case| a[System A]
    evaluator <-->|same case| b[System B]
    evaluator <-->|blind scoring| judge[AI judge]
    keys[(Answer keys)] --> evaluator
    evaluator --> report[Report with verdict]
```

In the demo, system A is a baseline without AI and system B is a small
[AI agent](claude/main/ai.md#ai-agent). Tested systems run in separate containers and never see the answer keys. Details:
[architecture](claude/main/architecture.md), [diagrams](claude/main/diagram-list.md),
[security](claude/main/security.md), [protection against overspending](claude/main/costs.md).

## Example config

```yaml
name: Fake systems with known accuracy
system_a: { name: Fake 70%, url: "http://fake-a:8000/answer" }
system_b: { name: Fake 80%, url: "http://fake-b:8000/answer" }
case_set: sums/demo # simple additions, only for the fake systems
criteria:
  - { name: sum, type: number, field: sum, tolerance: 0 }
primary_metric: sum.passed
mid: 0.10 # 10 percentage points
repeats: 1
seed: 1
```

All fields: [run config](claude/main/run-config.md). Other programs can
control the service through its [REST API](claude/main/api.md). To test your own system, see
[development](claude/dev/setup.md).

## Example report

The report of this config, shortened. [Full report](claude/data/example-report.md).

> **Verdict: NOT ENOUGH DATA**
>
> | | Pass rate | 95% confidence interval |
> | --- | --- | --- |
> | A: Fake 70% | 71.8% | 67.4% to 75.7% |
> | B: Fake 80% | 77.1% | 73.0% to 80.8% |
>
> Difference (B - A): +5.3 points, 95% confidence interval -0.4 to +11.1, p-value 0.086

B really is 10 points better, but in these 450 cases it had bad luck. The service doesn't
claim more than the data shows.

## Statistics in short

- Both systems answer the same cases, so each case is compared with itself.
- Repeats of a case are averaged. They are not extra data.
- The test and the smallest difference that matters are fixed in the config before the run.
- In 2,000 simulated runs per setting, two equally good systems got a wrong "better" verdict
  in at most 5.0% of runs, and a real 10-point difference was found in at least 79%.

Methods, simulations and when not to use them: [statistics](claude/main/statistics.md).

## Results

**There is no result about real AI yet.** The comparisons so far only test the service:

| Comparison | What it checks | What it says about real AI |
| --- | --- | --- |
| Fake system (70% correct) and fake system (80% correct) | The statistics, because the true difference is known. See the [example report](claude/data/example-report.md) | Nothing |
| Baseline and AI system with fake AI answers | The whole process, from questions to report. The fake answers have a valid form, but no meaning | Nothing |

The baseline uses no AI. It calculates its answers with fixed rules and classic statistics,
and never sees the correct ones. On development cases, it passes 68% of the anomaly cases
and 52% of the forecast cases. These numbers are real.

**Next step:** compare the baseline with the AI system using a real model, on 450 final cases
per scenario. This will show whether AI is worth its cost.

## Known limitations

- Nothing was tested with a real AI model yet, only with fake answers.
- All data is generated. Results may differ for real companies.
- An AI judge can be wrong. Its agreement with human scores is not measured yet.
- Only two systems per run, and one run at a time.
- Costs inside external tested systems can't be controlled, only the number of calls.

Current state and open problems: [progress](claude/main/progress.md).

## Project status

- **May be incomplete:** the project is developed without external financing and for demonstration purposes, so parts of
  the code may be missing or unfinished.
- **Legal status not verified:** parts of the code were written with AI tools. The subscription plans used for this do not
  include indemnification, and the code has not been checked with external scanners, for example for its origin or
  licences.

## Licence

This software is proprietary, not open source. See [`LICENSE`](LICENSE) for what reviewers may do with it.
