#!/usr/bin/env bash
# Builds the images, starts the demo in a separate project and checks the protection rules.
set -euo pipefail
cd "$(dirname "$0")/.."

export COMPOSE_PROJECT_NAME=evaluation-demo-check
export EVALUATOR_PORT_ON_HOST=18000
if [ -n "${HTTPS_PROXY:-}" ]; then
  # Builds need the proxy and its certificate, for example in the Claude Code environment.
  export BUILD_NETWORK=host BUILD_CA_FILE="${BUILD_CA_FILE:-${SSL_CERT_FILE:-/dev/null}}"
  proxy=(--build-arg HTTPS_PROXY)
fi

fail() { echo "FAILED: $1" >&2; exit 1; }
trap 'docker compose down --volumes --timeout 2 >/dev/null 2>&1' EXIT

docker compose build --quiet ${proxy[@]+"${proxy[@]}"}
docker compose up --detach --wait --quiet-pull >/dev/null 2>&1 || { docker compose logs; fail "start"; }

base=http://127.0.0.1:$EVALUATOR_PORT_ON_HOST
status() { curl --noproxy '*' -s -o /dev/null -w '%{http_code}' "$1"; }
[ "$(status $base/health)" = 200 ] || fail "health check"
[ "$(status $base/v1/runs)" = 401 ] || fail "API without a key must be refused"

in_evaluator() { docker compose exec -T evaluator python "$@"; }
for system in fake-a fake-b baseline ai-system; do
  in_evaluator -c "import urllib.request as r; r.urlopen('http://$system:8000/health', timeout=5)" \
    || fail "evaluator can't reach $system"
  docker compose exec -T "$system" python -c "
import os, socket, sys
for path in ('/data', '/app/src', '/app/evaluation', '/app/dataset', '/app/config'):
    if os.path.exists(path): sys.exit(path + ' is visible')
if 'ANTHROPIC_API_KEY' in os.environ: sys.exit('the provider key is visible')
try:
    socket.create_connection(('1.1.1.1', 443), timeout=3)
except OSError:
    sys.exit(0)
sys.exit('the internet is reachable')" || fail "$system is not isolated"
  mounts=$(docker inspect --format '{{len .Mounts}}' "$(docker compose ps -q "$system")")
  [ "$mounts" = 0 ] || fail "$system has a volume"
  # Checked directly too, because this machine itself may have no internet access.
  networks=$(docker inspect --format '{{range $name, $_ := .NetworkSettings.Networks}}{{$name}} {{end}}' \
    "$(docker compose ps -q "$system")")
  [ "$networks" = "${COMPOSE_PROJECT_NAME}_systems " ] || fail "$system has other networks: $networks"
done

[ "$(docker network inspect --format '{{.Internal}}' "${COMPOSE_PROJECT_NAME}_systems")" = true ] \
  || fail "the network of tested systems is not internal"

second=$(in_evaluator -m evaluator serve --port 9000 2>&1) && fail "a second writer must be refused"
[[ "$second" == *"already writing"* ]] || fail "unclear message for a second writer: $second"
in_evaluator -m evaluator runs || fail "reading must work while the service runs"

# Complete runs: fake systems with a known accuracy, and the demo systems with fake AI.
# The second scenario has the same path and is covered by the tests.
report=$(in_evaluator -m evaluator run config/runs/fake-systems.yaml 2>/dev/null) || fail "run of the fake systems"
[[ "$report" == *"## Verdict: "* && "$report" != *INVALID* ]] || fail "unexpected report: $report"

# A crash in the middle of a run must not lose or repeat finished calls.
run_id=$(in_evaluator -m evaluator run config/runs/anomalies-development.yaml --no-wait | awk '{print $2}')
sleep 2
docker compose kill --signal KILL evaluator >/dev/null 2>&1
docker compose up --detach --wait evaluator >/dev/null 2>&1 || fail "restart after a crash"
[[ "$(in_evaluator -m evaluator status "$run_id")" == *interrupted* ]] || fail "the crash was not in the middle of the run"
report=$(in_evaluator -m evaluator resume "$run_id" 2>/dev/null) || fail "resume"
[[ "$report" == *"FAKE AI"* && "$report" == *" 0 excluded cases"* && "$report" == *" 0 unfinished"* ]] \
  || fail "unexpected report: $report"
in_evaluator -c "
import json, sys
calls = [json.loads(line) for line in open('/data/runs/$run_id/calls.jsonl')]
keys = [(c['system'], c['case_id'], c['repeat']) for c in calls if c['kind'] == 'system']
sys.exit(len(keys) != 1200 or len(set(keys)) != 1200)" || fail "calls were lost or repeated"

# The runs folder must survive a new container.
docker compose up --detach --wait --force-recreate evaluator >/dev/null 2>&1 || fail "new container"
[[ "$(in_evaluator -m evaluator runs)" == *"$run_id"* ]] || fail "the runs folder was lost"

echo "Docker: all checks passed"
