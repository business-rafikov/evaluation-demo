# Storage

All files are written by the `storage` module. The fields are defined in
`src/evaluator/records.py`.

    runs/
      .lock              writer lock, always empty
      costs.jsonl        reserved and real costs of all runs
      <run_id>/
        config.yaml      inputs of the run
        calls.jsonl      finished calls
        scores.jsonl     automatic and judge scores
        labels.csv       human labels (format defined in stage 8)
        report.json, report.md

A run id has 1-64 letters, digits, `-` or `_`, and starts with a letter or digit.
Times have a time zone. Money is in whole micro-dollars (1,000,000 = 1 USD).

## Formats

**config.yaml:** `created_at`, `seed`, `case_set_hash`, `prompt_versions` (name:
version), `models` (role: model name), `config` (the exact run config).

**calls.jsonl:** one line per finished call, after all retries.

| Field | Meaning |
| --- | --- |
| `kind` | `system` (tested system), `ai` (AI call of the demo system) or `judge` |
| `system`, `case_id`, `repeat`, `step` | Which call. `repeat` and `step` start at 0 |
| `status` | `ok` or `failed` |
| `attempts` | Number of tries |
| `started_at`, `duration_ms` | Time |
| `model`, `input_tokens`, `output_tokens`, `cost_microusd` | Empty when unknown |
| `response`, `error` | The answer or the reason for the failure |

**scores.jsonl:** `source` (`automatic` or `judge`), `criterion`, `system`,
`case_id`, `repeat`, `value`, `passed` (empty for scores without a threshold).

**costs.jsonl:** `type` (`reserved` or `real`), `reservation_id`, `run_id`, `at`,
`amount_microusd`. A reservation without a real cost counts as fully spent.

## Crash safety

- A line is on disk before the program continues.
- A last line without a line end is ignored when reading, and removed when the next
  writing process starts. A damaged line in any other place is an error.
- `config.yaml` and reports are written to a `.tmp` file and then renamed. Leftover
  `.tmp` files are deleted at the next start.
- A folder without `config.yaml` is not a run. It can be left over from a crash.
- A run is resumed only if everything in `config.yaml` except `created_at` is the
  same.
