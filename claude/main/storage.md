# Storage

All files are read and written by the `storage` package. The fields are defined in
`src/evaluator/records.py` and `src/evaluator/storage/cases.py`.

    runs/
      .lock              writer lock, always empty
      .local_key         random key for the command-line tool on the same machine,
                         only while the service runs, readable only by its user
      costs.jsonl        reserved and real costs of all runs
      <run_id>/
        config.yaml      inputs of the run
        calls.jsonl      finished calls
        scores.jsonl     automatic and judge scores
        labels.csv       human labels, when they exist
        report.json, report.md

A run id has 1-64 letters, digits, `-` or `_`, and starts with a letter or digit.
Times have a time zone. Money is in whole micro-dollars (1,000,000 = 1 USD).

## Formats

**config.yaml:** `created_at`, `seed`, `case_set_hash`, `prompt_versions` (role:
version), `models` (role: model name), `settings` (number of cases, model settings and
technical limits), `fake_ai`, `config` (the exact run config).

**calls.jsonl:** one line per finished call, after all retries. If the same call
appears twice, the later line counts: a failure of this service is tried again on
resume.

| Field | Meaning |
| --- | --- |
| `kind` | `system` (tested system), `ai` (AI call of the demo system) or `judge` |
| `system`, `case_id`, `repeat`, `step` | Which call. `repeat` and `step` start at 0 |
| `status` | `ok` or `failed` |
| `fault` | For a failure: `system` counts as a failed case, `service` excludes the case |
| `attempts` | Number of tries |
| `started_at`, `duration_ms` | Time |
| `model`, `input_tokens`, `output_tokens`, `cost_microusd` | Empty when unknown |
| `response`, `error` | The answer or the reason for the failure |

**scores.jsonl:** `source` (`automatic` or `judge`), `criterion`, `system`,
`case_id`, `repeat`, `metrics` (name: value), `passed`, `error` (why an answer could
not be scored).

**labels.csv:** `label_id`, `criterion`, `question`, `reference`, `answer`,
`explanation`, `score`. A person fills in `score`. The random-looking label id hides the
system. Rows without a score are skipped.

**report.json:** everything in the report, with exact numbers. `report.md` is made
only from it.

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

## Case sets

`python -m generator` writes them. The service only reads them.

    dataset/<scenario>/<split>.jsonl      case_id, data: sent to the tested systems
    evaluation/<scenario>/<split>.jsonl   case_id, company, question, answer, tags

Both files have the same cases in the same order. The hash of a case set covers both
files. The content of `data` and `answer` is described in
[../data/datasets.md](../data/datasets.md).
