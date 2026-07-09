#!/usr/bin/env bash
# scripts/safe-merge.sh <PR#> [--force] [gh-pr-merge flags...]
#
# Soft merge gate. Refuses to call `gh pr merge` until all checks on the PR
# have finished and passed. We're on a GitHub free plan with a private repo,
# so platform-level branch protection isn't available — this wrapper guards
# against honest accidents (it does NOT prevent a determined bypass via raw
# `gh pr merge` or the API).
#
# Behaviour:
#   - Waits for in-flight checks via `gh pr checks --watch --fail-fast`.
#   - Exits non-zero (refuses to merge) if any check failed or was cancelled.
#   - Otherwise calls `gh pr merge <PR>` with the remaining args (default: --merge).
#   - `--force` skips the gate entirely and prints a loud warning.
#
# Examples:
#   scripts/safe-merge.sh 201
#   scripts/safe-merge.sh 201 --squash
#   scripts/safe-merge.sh 201 --force      # emergency bypass

set -euo pipefail

PR="${1:-}"
shift || true

if [[ -z "$PR" || "$PR" == "-h" || "$PR" == "--help" ]]; then
  cat <<'EOF' >&2
usage: scripts/safe-merge.sh <PR#> [--force] [gh pr merge flags...]

  Gates `gh pr merge` on all PR checks passing.
  --force bypasses the gate (use only for genuine emergencies).
EOF
  exit 2
fi

FORCE=0
GH_MERGE_ARGS=()
for arg in "$@"; do
  case "$arg" in
    --force) FORCE=1 ;;
    *) GH_MERGE_ARGS+=("$arg") ;;
  esac
done

# Default merge mode if none specified.
if [[ ${#GH_MERGE_ARGS[@]} -eq 0 ]]; then
  GH_MERGE_ARGS=(--merge)
else
  # If user passed extra flags but no merge-mode flag, append --merge.
  has_mode=0
  for arg in "${GH_MERGE_ARGS[@]}"; do
    case "$arg" in
      --merge|--squash|--rebase) has_mode=1 ;;
    esac
  done
  [[ $has_mode -eq 0 ]] && GH_MERGE_ARGS+=(--merge)
fi

color() { printf '\033[%sm%s\033[0m' "$1" "$2"; }
info()  { echo "$(color 36 "ℹ")  $*"; }
ok()    { echo "$(color 32 "✓")  $*"; }
warn()  { echo "$(color 33 "⚠")  $*" >&2; }
die()   { echo "$(color 31 "✗")  $*" >&2; exit 1; }

if [[ $FORCE -eq 1 ]]; then
  warn "[FORCE] Skipping check gate — merging PR #$PR without verifying CI."
  exec gh pr merge "$PR" "${GH_MERGE_ARGS[@]}"
fi

info "Gating merge on PR #$PR — watching checks…"

# `gh pr checks --watch --fail-fast` exits:
#   0  → all checks passed
#   1  → at least one check failed/cancelled
#   8  → checks pending (shouldn't happen with --watch, but be defensive)
set +e
gh pr checks "$PR" --watch --fail-fast
rc=$?
set -e

case $rc in
  0)
    ok "All checks green on PR #$PR — merging."
    ;;
  8)
    die "Checks still pending on PR #$PR after watch — refusing to merge. Re-run when finished, or use --force."
    ;;
  *)
    warn "One or more checks failed on PR #$PR — refusing to merge."
    warn "Inspect: gh pr checks $PR    or    gh pr view $PR --web"
    exit 1
    ;;
esac

exec gh pr merge "$PR" "${GH_MERGE_ARGS[@]}"
