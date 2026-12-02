#!/usr/bin/env bash
# Idempotently record an image digest for a commit in the pin file and push it.
# The puller (your deploy tooling) watches the pin file; this script never deploys.
# Env (required): PIN_FILE  SHA (40 hex)  DIGEST (sha256:<64 hex>)
#      (required): RELEASE_BOT_NAME  RELEASE_BOT_EMAIL   git identity of the commit
# Env (optional): REMOTE (origin)  BRANCH (main)  PROMOTION_GUARD (executable re-checked before every write)
# Outputs (GITHUB_OUTPUT when set): outcome=released|already_pinned|superseded, sha, digest
set -euo pipefail

REMOTE="${REMOTE:-origin}"
BRANCH="${BRANCH:-main}"
: "${PIN_FILE:?PIN_FILE is required}"
: "${SHA:?SHA is required}"
: "${DIGEST:?DIGEST is required}"
: "${RELEASE_BOT_NAME:?RELEASE_BOT_NAME is required}"
: "${RELEASE_BOT_EMAIL:?RELEASE_BOT_EMAIL is required}"
OUT="${GITHUB_OUTPUT:-/dev/null}"
SUMMARY="${GITHUB_STEP_SUMMARY:-/dev/null}"

case "${PIN_FILE}" in /* | *..* | "") echo "invalid pin file path" >&2; exit 1 ;; esac
[[ "${SHA}" =~ ^[0-9a-f]{40}$ ]] && [[ "${DIGEST}" =~ ^sha256:[0-9a-f]{64}$ ]] || {
  echo "invalid sha or digest" >&2; exit 1
}

git config user.name "${RELEASE_BOT_NAME}"
git config user.email "${RELEASE_BOT_EMAIL}"

# Pin file format (3 lines after the header comment): image: / tag: "<sha>" / digest: "<digest>"
read_pin() {
  [ -f "${PIN_FILE}" ] || { echo "pin file ${PIN_FILE} missing on ${REMOTE}/${BRANCH}" >&2; exit 1; }
  current="$(sed -n 's/^  tag: "\([0-9a-f]\{40\}\)"$/\1/p' "${PIN_FILE}")"
  current_digest="$(sed -n 's/^  digest: "\(sha256:[0-9a-f]\{64\}\)"$/\1/p' "${PIN_FILE}")"
  [[ "${current}" =~ ^[0-9a-f]{40}$ ]] && [[ "${current_digest}" =~ ^sha256:[0-9a-f]{64}$ ]] || {
    echo "invalid pin file contents" >&2; exit 1
  }
  git cat-file -e "${current}^{commit}"
  git cat-file -e "${SHA}^{commit}"
}
record() {
  printf 'outcome=%s\nsha=%s\ndigest=%s\n' "$1" "${current}" "${current_digest}" >> "${OUT}"
  printf 'Release outcome: %s\nEffective source: %s\nEffective digest: %s\n' "$1" "${current}" "${current_digest}" >> "${SUMMARY}"
}

pushed=false
# Always reconcile with the remote, including after an uncertain push result.
for attempt in 1 2 3 4; do
  git fetch --quiet "${REMOTE}" "${BRANCH}"
  git reset --quiet --hard "${REMOTE}/${BRANCH}"
  read_pin
  if [ "${current}" = "${SHA}" ]; then
    [ "${current_digest}" = "${DIGEST}" ] || { echo "same commit pinned with a different digest" >&2; exit 1; }
    if [ "${pushed}" = true ]; then record released; else record already_pinned; fi
    exit 0
  fi
  # A newer pin already landed (queued runs overtake each other): never roll back.
  if git merge-base --is-ancestor "${SHA}" "${current}"; then
    echo "::notice::${current} is newer than ${SHA}; superseded"
    record superseded
    exit 0
  fi
  git merge-base --is-ancestor "${current}" "${SHA}" || { echo "pins have unrelated ancestry" >&2; exit 1; }
  [ "${attempt}" -lt 4 ] || break
  if [ -n "${PROMOTION_GUARD:-}" ]; then "${PROMOTION_GUARD}"; fi
  printf '%s\nimage:\n  tag: "%s"\n  digest: "%s"\n' \
    '# Written by the release workflow. Do not edit by hand.' "${SHA}" "${DIGEST}" > "${PIN_FILE}"
  git add "${PIN_FILE}"
  git commit --quiet -m "chore(release): pin ${PIN_FILE##*/} ${SHA:0:7}"
  if git push "${REMOTE}" "HEAD:${BRANCH}"; then
    pushed=true
  else
    echo "push failed or uncertain (attempt ${attempt}), reconciling"
    sleep 5
  fi
done
echo "pin push failed after 3 attempts" >&2
exit 1
