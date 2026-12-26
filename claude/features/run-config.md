# Run config

A YAML or JSON file. Unknown fields are errors, and everything is checked before the first
call. Examples: [`config/runs/`](../../config/runs).

| Field | Meaning | Default |
| --- | --- | --- |
| `name` | Title of the report | |
| `system_a`, `system_b` | `name`, `url`. Optional: `api_key_env` (name of a `SYSTEM_KEY_...` variable), `model_family`, `internal_ai` (only for the AI demo system) | |
| `judge` | `model` from `config/models.yaml`, or `url` of an external judge | none |
| `case_set` | For example `anomalies/development` | |
| `criteria` | See below | |
| `primary_metric` | `<criterion>.passed` or `<criterion>.<metric>` | |
| `mid` | Minimum important difference. For pass rates 0.1 = 10 points | 0.1 for pass rates |
| `failed_value` | Value of a failed case, only for a primary metric where lower is better | |
| `repeats`, `significance_level`, `power` | | 3, 0.05, 0.80 |
| `seed` | For the call order and the statistics | 1 |
| `limits` | `budget_usd`, `timeout_seconds`, `parallel_calls` | 0, 120, 4 |

## Criteria

| `type` | Fields | Metrics besides `passed` |
| --- | --- | --- |
| `exact` | `field` | |
| `number` | `field`, `tolerance`, `relative` | `absolute_error` |
| `set` | `field`, `keys`, `min_f1` | `precision`, `recall`, `f1` |
| `forecast` | `max_wape`, `max_balance_error`, each for "1", "3" and "6" months | WAPE, MAE and balance errors, interval coverage |
| `rubric` | `instructions`, `scale`, `min_score` | `score` |

- The judge scores only the first repeat of each case.
- Precision, recall and F1 leave out clean cases, where they are not defined.
- For a secondary metric where lower is better, cases with a failed answer are left out.
  The column "Cases" in the report shows how many remain.
