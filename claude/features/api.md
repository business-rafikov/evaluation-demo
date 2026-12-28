# REST API of the evaluation service

With this API, other programs can control the evaluation service over HTTP: start a
comparison of two systems, follow it and get the report. For work by hand, the
[command-line tool](../main/demo.md) does the same and is easier.

The project has two other APIs, which are not described here:

| API | Who calls whom | Description |
| --- | --- | --- |
| **This API** | Your program calls the evaluation service | This page |
| API of a tested system | The evaluation service calls system A and system B | [`contract/openapi.yaml`](../../contract/openapi.yaml) |
| API of the AI provider | The evaluation service calls the AI model, such as Claude | [ai.md](../main/ai.md) |

## Access

- Address: `http://127.0.0.1:8000`, reachable only from the same computer.
- Set your own key in `EVALUATOR_API_KEYS` in `.env`, run
  `docker compose up --detach --wait` to apply it, and send the key in the `X-API-Key`
  header. Without a key in `.env`, only the health check and the
  command-line tool work.
- Errors look like `{"error": "..."}`.

Example: list all runs.

```bash
curl -H "X-API-Key: YOUR_KEY" http://127.0.0.1:8000/v1/runs
```

## Requests

| Request | Result |
| --- | --- |
| `GET /health` | Works without a key |
| `POST /v1/runs/plan` | Dry run: number of calls and highest cost |
| `POST /v1/runs` | Start a run. The body is the [run config](run-config.md) as JSON |
| `GET /v1/runs` | All run ids |
| `GET /v1/runs/{id}` | State, progress, cost and config |
| `POST /v1/runs/{id}/pause`, `/resume` | Stop and continue |
| `GET /v1/runs/{id}/report?format=json` or `md` | The report |
| `GET /v1/runs/{id}/calls?offset=0&limit=100` | Log of finished calls |
| `POST /v1/runs/{id}/labels?answers=60` | Create the file for human labels |
| `PUT /v1/runs/{id}/labels` | `{"csv": "..."}`: save the filled file |

One run at a time. A second one gets status 409. `/internal/ai` is only for the AI demo
system.
