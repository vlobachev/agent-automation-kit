#!/usr/bin/env bash
# Poll a health endpoint until it reports the expected commit sha; non-zero on timeout.
# Usage: verify_version.sh <expected-sha>
# Env:   HEALTH_ENDPOINT (required, e.g. https://app.example.com/healthz)
#        VERIFY_TIMEOUT seconds (600)  VERIFY_INTERVAL seconds (15)
# The endpoint body must contain the sha, e.g. {"version":"<sha>"}.
set -uo pipefail

expected="${1:-}"
[[ "${expected}" =~ ^[0-9a-f]{40}$ ]] || { echo "usage: verify_version.sh <40-hex sha>" >&2; exit 2; }
: "${HEALTH_ENDPOINT:?HEALTH_ENDPOINT is required}"
case "${HEALTH_ENDPOINT}" in https://* | http://*) ;; *) echo "HEALTH_ENDPOINT must be an http(s) URL" >&2; exit 2 ;; esac

timeout="${VERIFY_TIMEOUT:-600}"
interval="${VERIFY_INTERVAL:-15}"
deadline=$((SECONDS + timeout))
while [ "${SECONDS}" -lt "${deadline}" ]; do
  body="$(curl -fsS --max-time 10 "${HEALTH_ENDPOINT}" 2> /dev/null || true)"
  echo "health: ${body:0:200}"
  case "${body}" in *"${expected}"*) echo "live version is ${expected}"; exit 0 ;; esac
  sleep "${interval}"
done
echo "::error::${HEALTH_ENDPOINT} did not report ${expected} within ${timeout}s" >&2
exit 1
