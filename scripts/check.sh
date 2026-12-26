#!/usr/bin/env bash
# All local checks. Run before every commit. They cost nothing and make no AI calls.
# SKIP_DOCKER=1 skips the Docker part. Say so when you report the result.
set -euo pipefail
cd "$(dirname "$0")/.."

logs=$(mktemp -d)
trap 'rm -rf "$logs"' EXIT
names=() pids=()

# Independent checks run at the same time. The output is shown at the end, check by check.
start() {
  local name=$1; shift
  names+=("$name")
  "$@" >"$logs/${#names[@]}" 2>&1 &
  pids+=($!)
}
run() { uv run --no-sync "$@"; }
lint() { run ruff format --check . && run ruff check .; }

uv sync --locked --quiet
export OPENBLAS_NUM_THREADS=1

start "Linting" lint
start "Types" run mypy
start "Tests: demo systems" run pytest tests/test_demo_systems.py
start "Tests: all others" run pytest --ignore tests/test_demo_systems.py
start "Licenses" run python -m scripts.check_licenses
start "Statistical simulations, short version" run python -m scripts.simulate --short
if [ "${SKIP_DOCKER:-0}" != 1 ]; then start "Docker" scripts/check_docker.sh; fi

failed=0
for i in "${!pids[@]}"; do
  result=passed
  wait "${pids[$i]}" || { result=FAILED; failed=1; }
  echo; echo "== ${names[$i]}: $result"
  cat "$logs/$((i + 1))"
done

echo
if [ "$failed" = 1 ]; then echo "Some checks FAILED"; exit 1; fi
if [ "${SKIP_DOCKER:-0}" = 1 ]; then echo "Passed, but Docker was SKIPPED"; else echo "All checks passed"; fi
