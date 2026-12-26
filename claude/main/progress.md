# Progress

- **Current stage:** none. Stage 1 has not started.
- **Next step:** stage 1, after the owner's instruction to start.

## Finished

- 2026-12-26: preparatory check of the repository and the cloud environment.
- 2026-12-26: owner's answers recorded in [approvals.md](approvals.md).

## Findings of the preparatory check

- The repository has no workflows, and `main` is not protected.
- Python 3.12 and the planned libraries install. The machine has 4 CPUs and
  15 GB of memory.
- Docker Compose works: build, volumes and separation between containers. The
  Docker daemon must be started in each session, and builds need the
  environment's proxy and certificate.
- `api.openai.com` and `deb.debian.org` are blocked by the network settings.
- The default model is `claude-haiku-5-5`: $0.10 per million input tokens and
  $0.50 per million output tokens, for prompts up to 100,000 tokens. Checked in
  the official documentation on 2026-12-26.

## Open problems

- **Real model in stage 8:** the Claude API is reachable, but the cloud
  documentation says that sessions refuse Claude Console keys by default. Not
  tested, because there is no key. GitHub Actions will probably be needed.
- **Lost runs:** the cloud machine is temporary and `runs/` is not committed, so
  paid results need another place, such as workflow artifacts.
- **Reproducibility:** a seed reproduces the data, case order and statistics,
  but not the AI answers.
- **Number of cases:** 200 final cases may be too few. A rough estimate for one
  repeat, a 10-point difference and 80% power gives about 170 cases if the
  systems differ on 20% of cases, and about 330 if they differ on 40%. Stage 1
  must calculate the final number.
- **Budget:** not set yet. No real AI calls until the owner sets it.
