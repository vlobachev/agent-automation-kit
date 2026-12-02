#!/usr/bin/env bash
# scripts/safe-merge.sh <PR#> [--dry-run] [--delete-branch]
#
# Fail-closed merge gate. There is no force or bypass flag: if a gate cannot
# be verified, the merge is refused.
#
# Config (.kit/config.env, all optional; see scripts/kit-lib.sh):
#   REQUIRED_CHECKS  comma list; each name must appear EXACTLY once and pass
#   WORKFLOW_NAME    if set, required checks are matched inside this workflow
#   MERGE_METHOD     merge|squash|rebase            (default: squash)
#   PROVENANCE_GATE  yes|no                         (default: no)
#   DEFAULT_BRANCH   used only when the PR base is unknown (default: main)
#   POLL_SECONDS / MAX_POLLS                        (default: 30 / 120)
#
# Gates, in order: PR open -> no conflicts -> head contains base (else
# `gh pr update-branch`, then CI re-waits) -> provenance (optional) -> all
# checks finished, none failed -> required checks present once and green ->
# branch protection has strict checks or a merge queue -> head and base
# re-read right before `gh pr merge --match-head-commit`.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=kit-lib.sh
source "$SCRIPT_DIR/kit-lib.sh"

die()  { echo "refused: $*" >&2; exit 1; }
info() { echo "safe-merge: $*"; }

PR="${1:-}"
shift || true
if [[ ! "$PR" =~ ^[0-9]+$ ]]; then
  echo "usage: scripts/safe-merge.sh <PR#> [--dry-run] [--delete-branch]" >&2
  exit 2
fi

DRY_RUN=0
DELETE_BRANCH=0
for arg in "$@"; do
  case "$arg" in
    --dry-run) DRY_RUN=1 ;;
    --delete-branch) DELETE_BRANCH=1 ;;
    *) echo "unsupported option: $arg (there is no bypass flag)" >&2; exit 2 ;;
  esac
done

REQUIRED_CHECKS="$(kit_cfg REQUIRED_CHECKS "")"
WORKFLOW_NAME="$(kit_cfg WORKFLOW_NAME "")"
MERGE_METHOD="$(kit_cfg MERGE_METHOD squash)"
PROVENANCE_GATE="$(kit_cfg PROVENANCE_GATE no)"
DEFAULT_BRANCH="$(kit_cfg DEFAULT_BRANCH main)"
POLL_SECONDS="$(kit_cfg POLL_SECONDS 30)"
MAX_POLLS="$(kit_cfg MAX_POLLS 120)"
case "$MERGE_METHOD" in merge|squash|rebase) ;; *) die "MERGE_METHOD must be merge, squash or rebase (got '$MERGE_METHOD')" ;; esac
[[ "$MAX_POLLS" =~ ^[0-9]+$ && "$MAX_POLLS" -ge 1 ]] || die "MAX_POLLS must be a positive integer"
[[ "$POLL_SECONDS" =~ ^[0-9]+$ ]] || die "POLL_SECONDS must be a non-negative integer"
if (( DRY_RUN )); then MAX_POLLS=1; fi

# --repo keeps gh off local git state, which matters inside worktrees.
REPO="$(gh repo view --json nameWithOwner --jq .nameWithOwner)"
[[ -n "$REPO" ]] || die "could not resolve the repository"

snapshot() {
  gh pr view "$PR" --repo "$REPO" --json headRefOid,baseRefName,state,mergeStateStatus,mergeable \
    --jq '[.headRefOid, .baseRefName, .state, .mergeStateStatus, .mergeable] | @tsv'
}

base_tip() {
  gh api "repos/$REPO/git/ref/heads/$BASE_REF" --jq '.object.sha'
}

check_conflicts() {
  if [[ "$1" == "DIRTY" || "$2" == "CONFLICTING" ]]; then
    die "PR #$PR has merge conflicts with $BASE_REF; resolve them and rerun"
  fi
}

base_relation() {
  gh api "repos/$REPO/compare/$BASE_SHA...$1" --jq '.status'
}

IFS=$'\t' read -r HEAD_SHA BASE_REF STATE MERGE_STATE MERGEABLE <<< "$(snapshot)"
[[ -n "$HEAD_SHA" && "$STATE" == "OPEN" ]] || die "PR #$PR is not an open PR with a resolvable head (state: ${STATE:-unknown})"
BASE_REF="${BASE_REF:-$DEFAULT_BRANCH}"
check_conflicts "$MERGE_STATE" "$MERGEABLE"

BASE_SHA="$(base_tip)"
[[ "$BASE_SHA" =~ ^[0-9a-f]{40}$ ]] || die "could not resolve the current $BASE_REF commit"

TMP_DIR="$(mktemp -d)"
trap 'rm -rf "$TMP_DIR"' EXIT

verify_provenance() {
  local lock_path=".claude/agents/versions.lock.json" reason
  [[ "$PROVENANCE_GATE" == "yes" ]] || return 0
  gh api -H "Accept: application/vnd.github.raw" "repos/$REPO/contents/$lock_path?ref=$BASE_SHA" > "$TMP_DIR/lock-base" 2>/dev/null || : > "$TMP_DIR/lock-base"
  gh api -H "Accept: application/vnd.github.raw" "repos/$REPO/contents/$lock_path?ref=$HEAD_SHA" > "$TMP_DIR/lock-head" 2>/dev/null || : > "$TMP_DIR/lock-head"
  gh pr view "$PR" --repo "$REPO" --json body --jq .body > "$TMP_DIR/body"
  if ! reason="$(python3 "$SCRIPT_DIR/agent_stamp.py" --verify-body "$TMP_DIR/body" "$TMP_DIR/lock-base" "$TMP_DIR/lock-head" 2>&1)"; then
    die "provenance: $reason. Add the output of 'python3 scripts/agent_stamp.py <agent>' to the PR body"
  fi
  info "provenance ok"
}

refresh_head() {
  local new_head new_base new_state merge_state mergeable relation poll
  if (( DRY_RUN )); then
    info "[dry-run] PR is behind $BASE_REF; would run: gh pr update-branch $PR, then re-wait for CI"
    return 0
  fi
  info "updating PR #$PR with $BASE_REF, then waiting for CI on the new head"
  if ! gh pr update-branch "$PR" --repo "$REPO" </dev/null; then
    IFS=$'\t' read -r _ _ _ merge_state mergeable <<< "$(snapshot)"
    check_conflicts "$merge_state" "$mergeable"
    die "could not update PR #$PR with $BASE_REF"
  fi
  for ((poll = 1; poll <= MAX_POLLS; poll++)); do
    IFS=$'\t' read -r new_head new_base new_state merge_state mergeable <<< "$(snapshot)"
    [[ -n "$new_head" && "$new_base" == "$BASE_REF" && "$new_state" == "OPEN" ]] || die "PR base or state changed during the branch update"
    check_conflicts "$merge_state" "$mergeable"
    if [[ "$new_head" != "$HEAD_SHA" && "$merge_state" != "BEHIND" ]]; then
      relation="$(base_relation "$new_head")"
      if [[ "$relation" == "ahead" || "$relation" == "identical" ]]; then
        HEAD_SHA="$new_head"
        return 0
      fi
    fi
    if (( poll < MAX_POLLS )); then sleep "$POLL_SECONDS"; fi
  done
  die "no updated head containing $BASE_REF appeared after $MAX_POLLS polls"
}

RELATION="$(base_relation "$HEAD_SHA")"
if [[ "$MERGE_STATE" == "BEHIND" || "$RELATION" == "behind" || "$RELATION" == "diverged" ]]; then
  refresh_head
elif [[ "$RELATION" != "ahead" && "$RELATION" != "identical" ]]; then
  die "could not verify that the PR contains $BASE_REF"
fi

verify_provenance

info "gating PR #$PR at $HEAD_SHA against $BASE_REF at $BASE_SHA"

# CHECKS rows: name <TAB> bucket <TAB> workflow
required_ok() {
  local name matches count status
  [[ -n "$REQUIRED_CHECKS" ]] || return 0
  local IFS=,
  for name in $REQUIRED_CHECKS; do
    name="${name## }"; name="${name%% }"
    [[ -n "$name" ]] || continue
    matches="$(awk -F '\t' -v n="$name" -v w="$WORKFLOW_NAME" '$1 == n && (w == "" || $3 == w)' <<< "$CHECKS")"
    count="$(printf '%s' "$matches" | grep -c . || true)"
    if (( count > 1 )); then
      die "required check '$name' appears $count times (must be exactly once); fix the workflow or REQUIRED_CHECKS"
    fi
    if (( count == 0 )); then
      return 1
    fi
    status="$(cut -f2 <<< "$matches")"
    if [[ "$status" != "pass" ]]; then
      die "required check '$name' did not pass ($status)"
    fi
  done
  return 0
}

poll=0
while true; do
  poll=$((poll + 1))
  CHECKS="$(gh pr checks "$PR" --repo "$REPO" --json name,bucket,workflow --jq '.[] | [.name, .bucket, .workflow] | @tsv' || true)"
  FAILING="$(awk -F '\t' '$2 == "fail" || $2 == "cancel" { print $1 }' <<< "$CHECKS")"
  [[ -z "$FAILING" ]] || die "failing check(s): $(tr '\n' ',' <<< "$FAILING")"
  PENDING="$(awk -F '\t' '$2 == "pending" { print $1 }' <<< "$CHECKS")"
  if [[ -n "$CHECKS" && -z "$PENDING" ]] && required_ok; then
    break
  fi
  if (( poll >= MAX_POLLS )); then
    if (( DRY_RUN )); then
      info "[dry-run] checks are still pending or required checks are absent; would keep polling every ${POLL_SECONDS}s"
      exit 0
    fi
    die "checks still pending or required checks absent after $poll polls"
  fi
  sleep "$POLL_SECONDS"
done
info "required checks green"

# --match-head-commit cannot protect the base between our check and GitHub's merge,
# so GitHub itself must enforce freshness.
PROTECTION="$(gh api --paginate "repos/$REPO/rules/branches/$BASE_REF" --jq '
  .[] | select(.type == "merge_queue" or
    (.type == "required_status_checks" and .parameters.strict_required_status_checks_policy))
  | .type' 2>/dev/null || true)"
if [[ -z "$PROTECTION" ]]; then
  PROTECTION="$(gh api "repos/$REPO/branches/$BASE_REF/protection/required_status_checks" --jq 'select(.strict == true) | "strict"' 2>/dev/null || true)"
fi
if [[ -z "$PROTECTION" ]]; then
  cat >&2 <<HINT
refused: $BASE_REF has neither strict required status checks nor a merge queue, so the base could move after this gate.
Fix (existing branch protection):
  gh api -X PATCH repos/$REPO/branches/$BASE_REF/protection/required_status_checks -F strict=true
or enable a merge queue in a branch ruleset for $BASE_REF.
HINT
  exit 1
fi

IFS=$'\t' read -r NOW_HEAD NOW_BASE NOW_STATE NOW_MERGE_STATE NOW_MERGEABLE <<< "$(snapshot)"
if [[ "$NOW_HEAD" != "$HEAD_SHA" || "$NOW_BASE" != "$BASE_REF" || "$NOW_STATE" != "OPEN" ]]; then
  die "PR head or base moved during the gate; rerun after CI on the new state"
fi
check_conflicts "$NOW_MERGE_STATE" "$NOW_MERGEABLE"
if [[ "$(base_tip)" != "$BASE_SHA" || "$NOW_MERGE_STATE" == "BEHIND" ]]; then
  die "$BASE_REF moved during the gate; rerun to update the PR and check it again"
fi

MERGE_ARGS=("--$MERGE_METHOD" --match-head-commit "$HEAD_SHA")
if (( DELETE_BRANCH )); then MERGE_ARGS+=(--delete-branch); fi
if (( DRY_RUN )); then
  info "[dry-run] all gates passed; would run: gh pr merge $PR --repo $REPO ${MERGE_ARGS[*]}"
  exit 0
fi
gh pr merge "$PR" --repo "$REPO" "${MERGE_ARGS[@]}" </dev/null
info "PR #$PR merge submitted"
