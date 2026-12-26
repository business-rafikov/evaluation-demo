#!/usr/bin/env bash
# All local checks. Run before every commit. They cost nothing and make no AI calls.
# SKIP_DOCKER=1 skips the Docker part. Say so when you report the result.
set -euo pipefail
cd "$(dirname "$0")/.."

step() { echo; echo "== $1"; }

step "Lock file and packages"
uv sync --locked --quiet
step "Linting"
uv run --no-sync ruff format --check .
uv run --no-sync ruff check .
step "Types"
uv run --no-sync mypy
step "Tests"
uv run --no-sync pytest
step "Licenses"
uv run --no-sync python -m scripts.check_licenses
step "Statistical simulations, short version"
OPENBLAS_NUM_THREADS=1 uv run --no-sync python -m scripts.simulate --short
step "Docker"
if [ "${SKIP_DOCKER:-0}" = 1 ]; then
  echo "SKIPPED: SKIP_DOCKER=1"
else
  scripts/check_docker.sh
fi

echo
if [ "${SKIP_DOCKER:-0}" = 1 ]; then echo "Passed, but Docker was SKIPPED"; else echo "All checks passed"; fi
