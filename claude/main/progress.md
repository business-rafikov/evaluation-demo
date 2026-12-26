# Progress

- **Current stage:** 2, finished.
- **Next step:** stage 3: statistics module with simulations.

## Finished

- Stage 1: architecture, power calculation, limits, coding rules. Approved.
- Stage 2:
  - file storage with writer lock, crash safety and resume ([storage.md](storage.md))
  - service with health check, API keys, request limit, list of runs and reports
  - command-line tool: `serve`, `runs`, `report`
  - contract for tested systems: `contract/openapi.yaml`
  - fake systems with a known accuracy
  - Docker Compose with separated containers
  - local checks: `scripts/check.sh`

## What doesn't work yet

- No evaluation can be started. `docker compose up` starts the service and two fake
  systems, but nothing calls them yet.
- The limits are read and validated, but only the request limit is enforced.
- Without an API key in `.env`, only the health check is available.
- The simulation part of the local checks comes with stage 3.
- `dataset/` and `evaluation/` don't exist yet.

## Open problems

- The real model can probably not be used from the cloud environment.
- Paid results can be lost with the cloud machine, unless they are saved elsewhere.
- Expected costs are estimates until real token numbers are measured.
- `httpx` or `httpx2`: the web framework's test client now requires `httpx2`, the
  successor of `httpx`. It is used only in tests. Before stage 6, the owner decides
  which one the service uses.
