#!/usr/bin/env bash
# Load test at several levels at once, each against its own server with the production limits
# (infra/main.bicep: 0.5 CPU, 1 GB). Linux with systemd. Usage: loadtest/run_all.sh OUT_DIR [PYTHON] [FIRST_PORT]
set -eu
cd "$(dirname "$0")/.."
out=$1; py=${2:-python}; base=${3:-8000}; mkdir -p "$out"; tmp=$(mktemp -d)
trap 'kill $(jobs -p) 2>/dev/null; rm -rf "$tmp"' EXIT
one() {
  local users=$1 port=$2 seconds=$3 mock server
  "$py" -m uvicorn loadtest.mock_provider:app --port $((port + 1000)) --log-level error & mock=$!
  mkdir -p "$tmp/$users"
  MOCK_URL="http://127.0.0.1:$((port + 1000))" COPILOT_CACHE_DIR="$tmp/$users" COPILOT_BUDGET_DB="$tmp/$users/budget.json" \
    systemd-run --user --scope -q -p CPUQuota=50% -p MemoryMax=1G \
    "$py" -m uvicorn loadtest.server:app --port "$port" --proxy-headers --log-level warning 2> "$out/server_$users.log" & server=$!
  "$py" -m loadtest.run --url "http://127.0.0.1:$port" --users "$users" --seconds "$seconds" --out "$out/users_$users.json" --reference "$out/reference_$users.json"
  kill $server $mock 2>/dev/null || true
}
one 1 $((base + 1)) 60 & one 10 $((base + 10)) 30 & one 25 $((base + 25)) 30 & one 50 $((base + 50)) 30 &
wait $(jobs -p)
