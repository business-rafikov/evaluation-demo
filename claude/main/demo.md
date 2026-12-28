# Demo

Needs Docker with Compose. No API key and no money are needed: AI answers are fake, and
every report says so.

## Start

```bash
docker compose up --build --detach --wait
```

## Compare two fake systems with a known accuracy

```bash
docker compose exec evaluator python -m evaluator run config/runs/fake-systems.yaml
```

System A is right in 70% of cases, B in 80%. The cases are [simple additions](../data/datasets.md#sums),
so that a fake system is wrong only on purpose. Try other values:

```bash
FAKE_A_ACCURACY=0.8 FAKE_B_ACCURACY=0.95 docker compose up --detach --wait
```

## Compare the baseline with the AI system

```bash
docker compose exec evaluator python -m evaluator run config/runs/anomalies-development.yaml
```

```bash
docker compose exec evaluator python -m evaluator run config/runs/forecasts-development.yaml
```

With fake AI, the numbers of the AI system mean nothing. The baseline's numbers are real.
Don't run the `-final` configs before tuning is finished.

## Other commands

`docker compose exec evaluator python -m evaluator ...`

| Command | Result |
| --- | --- |
| `run CONFIG --dry-run` | Number of calls and highest cost, without calls |
| `runs`, `report RUN`, `logs RUN` | Read results. They also work without the service |
| `status RUN`, `pause RUN`, `resume RUN` | Control a run |
| `labels-create RUN FILE --answers 60` | File for human scores. `-` prints it |
| `labels-import RUN FILE` | Add the human scores to the report |

To copy the label file out of the container and in again, use `-` and `exec -T`:

```bash
docker compose exec -T evaluator python -m evaluator labels-create RUN - > labels.csv
```

```bash
docker compose exec -T evaluator python -m evaluator labels-import RUN - < labels.csv
```

## Demo systems

- **Baseline:** fixed rules for anomalies, and the Holt-Winters method for forecasts.
  It ignores notes, so it gives false alarms for explained events.
- **AI system:** a small AI agent. The model can ask for simple calculations before it
  answers, in up to 4 steps. More: [AI agent](ai.md#ai-agent).
- **Fake systems:** add numbers and are wrong on purpose in a known share of cases.

## Thresholds

Chosen only on development cases, with the baseline, so that it passes a middle share of
cases and a difference in both directions can be seen.

| Scenario | Threshold | Baseline passes |
| --- | --- | --- |
| Anomalies | F1 of at least 0.8 | 68% |
| Forecasts | WAPE at most 20%, 15%, 15% and balance error at most 0.2, 0.4, 0.6 for 1, 3, 6 months | 52% |
