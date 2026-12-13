#!/usr/bin/env bash
# Usage: deploy/smoke.sh [base_url]   (default http://127.0.0.1:5005)
set -euo pipefail
BASE="${1:-http://127.0.0.1:5005}"

health=$(curl -fsS --max-time 10 "$BASE/healthz")
echo "healthz: $health"
[[ "$health" == *'"ok"'* ]]

code=$(curl -s -o /dev/null -w '%{http_code}' --max-time 10 "$BASE/login")
echo "login: $code"
[[ "$code" == "200" ]]

code=$(curl -s -o /dev/null -w '%{http_code}' --max-time 10 "$BASE/")
echo "dashboard (logged out): $code"
[[ "$code" == "302" ]]

echo "SMOKE OK"
