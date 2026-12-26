# Workflow

## Cloud environment

Checked on 2026-12-26.

| Item | Result |
| --- | --- |
| Machine | 4 CPUs, 15 GB memory, about 60 GB disk. Temporary |
| Python, planned libraries | Work |
| Docker Compose | Works: build, volumes, internal network. Start the Docker daemon in each session |
| Docker builds | Need the environment's proxy and certificate |
| Push to `main` | Works |
| PyPI, Docker Hub | Reachable |
| `deb.debian.org` | Blocked. Images must not install system packages |
| `api.openai.com` | Blocked. The OpenAI-compatible adapter is tested with fake responses only |
| Claude API | Reachable, but see below |

## GitHub Actions in stage 8

**Probably needed.** The cloud documentation says that sessions refuse Claude
Console keys by default, even the owner's own. A setting can allow them, but it
turns off a security protection and isn't recommended. This wasn't tested, because
there is no key.

GitHub Actions also keeps the run folder as an artifact, while the cloud machine
and its `runs/` folder are temporary. The reason is confirmed again before any
workflow is created.

## Working rules

- Before every commit, run `scripts/check.sh`. It needs Docker and `uv`. In the cloud
  environment, start the Docker daemon first with `dockerd`. The checks run at the
  same time and take about three minutes.
- If Docker can't run, use `SKIP_DOCKER=1 scripts/check.sh` and report that it was
  skipped.
- After changing `contract.py`, run `uv run python -m scripts.write_contract`.
- After changing a dependency, update `claude/legal/licenses.md`.
- To build behind a proxy, set `BUILD_NETWORK=host` and `BUILD_CA_FILE`, and pass
  `--build-arg HTTPS_PROXY`. `scripts/check_docker.sh` does this automatically.
- Paid results must be saved outside the cloud machine before the session ends.
