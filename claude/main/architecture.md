# Architecture

Picture: [diagram.md](diagram.md).

## Containers

| Container | Job | Can read | Network |
| --- | --- | --- | --- |
| `evaluator` | API, run engine, scoring, judge, statistics, reports, AI connector | `dataset/`, `evaluation/`, `runs/` | internal and outside |
| `baseline` | Demo system without AI | nothing | internal only |
| `ai-system` | Demo system with AI | nothing | internal only |
| `fake-a`, `fake-b` | Fake systems with a known accuracy | nothing | internal only |

Tested systems have no volumes. They get all case data in the request. The
provider key exists only in `evaluator`.

## Modules

| Module | Job |
| --- | --- |
| `config` | Load and validate the settings from `.env` |
| `run_config` | The config of one run and all checks before the first call |
| `service` | Connects all parts |
| `contract` | The HTTP contract for tested systems. `contract/openapi.yaml` is generated from it |
| `records` | Models of all stored records |
| `storage` | The only module that reads or writes files. Holds the writer lock |
| `ai` | Provider interface, adapters, retries, AI off switch |
| `gateway` | Internal AI endpoint: open calls and the step limit |
| `budget` | Reservations, real costs and money limits |
| `systems` | HTTP client for tested systems, contract validation |
| `engine` | Call order, exclusions, pause and resume |
| `analysis` | From finished calls to scores, comparison and verdict |
| `labels` | File for human labels |
| `scoring` | Automatic scores |
| `judge` | Rubric scores |
| `stats` | Tests, intervals, verdict. No file or network access |
| `report` | JSON and Markdown reports |
| `api`, `cli` | Thin layers over the modules above |
| `access` | API keys and request limit |

A retry of a tested system starts its AI steps again. When this service or the judge
fails on more than 5% of cases, the run pauses instead of wasting money. A resume then
tries those cases again.

`demo/` holds the demo and fake systems. They don't import the evaluator.
Fake systems can answer without an answer
key because their task is trivial: adding numbers. `generator/` creates `dataset/` and `evaluation/`.

## Main decisions

1. **One writer.** Only the service process writes to `runs/`. Writing commands
   of the command-line tool call the service API. Reading commands read files
   directly and work without the service. The lock is an operating system file
   lock (`flock`), so it disappears if the process crashes.
2. **Internal AI endpoint.** The AI demo system asks `evaluator` for AI answers,
   using its own internal key. Every call to a system carries a random id in the
   `X-Call-Id` header, and the system sends it back with its AI requests. A request
   is accepted only while `evaluator` waits for the answer to that call. This stops
   spending outside a run and lets the service count agent steps. The contract
   stays unchanged.
3. **One scenario per run.** Each scenario is a separate run with its own primary
   metric and verdict. There is no combined verdict.
4. **Primary metric.** The case pass rate in both demo scenarios.
5. **Judge.** It scores only the `explanation` text, and only the first repeat of
   each case. It never decides the verdict of the demo scenarios.
6. **Few dependencies.** Standard library for the command line and the lock,
   the official Anthropic client, and `httpx2` for all other HTTP calls.
