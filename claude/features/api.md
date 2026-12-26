# REST API

Send the key in `X-API-Key`. Errors look like `{"error": "..."}`.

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
