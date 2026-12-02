#!/usr/bin/env bash
# scripts/wt-gc.sh [--apply] [--days N] [--base BRANCH]
#
# Garbage-collect stale worktrees under .claude/worktrees/. Dry-run by default.
#
# WHY: creating worktrees is effortless (wt-hook-create.sh) but nothing
# removes finished ones, and subagents must not remove their own pinned
# worktree. Left alone the directory grows without bound.
#
# THE ZERO-COMMIT TRAP ("merged != dead"): a worktree created a minute ago has
# no commits on its branch, so that branch is trivially an ancestor of the
# default branch. "Merged into origin/<default>" alone would therefore select
# exactly the newest, most alive worktrees. Liveness is decided by the idle
# guard (mtime), never by merged-ness.
#
# A worktree is collected only if ALL hold:
#   1. idle: newest file mtime is older than --days (default 7)
#   2. clean: `git status --porcelain` is empty
#   3. merged: branch is an ancestor of origin/<base> (after a fetch)
#   4. not the worktree you are standing in
# Anything else is KEPT and the reason is printed. Only directories directly
# under .claude/worktrees/ are ever considered; the main checkout is never
# touched. Fail-soft: errors are logged, the run continues, exit code is 0
# (safe to wire into a SessionStart hook).

set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=kit-lib.sh
source "$SCRIPT_DIR/kit-lib.sh"

say()  { echo "wt-gc: $*"; }
warn() { echo "wt-gc: WARN: $*" >&2; }

APPLY=0
DAYS=7
BASE=""
while [[ $# -gt 0 ]]; do
  case "$1" in
    --apply) APPLY=1 ;;
    --dry-run) APPLY=0 ;;
    --days) shift; DAYS="${1:-7}" ;;
    --base) shift; BASE="${1:-}" ;;
    -h|--help) sed -n '2,28p' "$0"; exit 0 ;;
    *) warn "unknown flag: $1 (ignored)" ;;
  esac
  shift || true
done
[[ "$DAYS" =~ ^[0-9]+$ ]] || { warn "--days must be an integer; using 7"; DAYS=7; }

MAIN_WT="$(kit_main_root .)"
if [[ -z "$MAIN_WT" || ! -d "$MAIN_WT" ]]; then
  warn "could not resolve the main checkout; skipping (fail-soft)"
  exit 0
fi
[[ -n "$BASE" ]] || BASE="$(cd "$MAIN_WT" && kit_cfg DEFAULT_BRANCH main)"

WT_ROOT="$MAIN_WT/.claude/worktrees"
if [[ ! -d "$WT_ROOT" ]]; then
  say "no $WT_ROOT; nothing to do"
  exit 0
fi
CUR_WT="$(git rev-parse --show-toplevel 2>/dev/null || true)"

say "mode: $([[ $APPLY -eq 1 ]] && echo APPLY || echo 'dry-run (pass --apply to delete)'); idle > ${DAYS}d; base origin/$BASE"

if ! git -C "$MAIN_WT" fetch origin "$BASE" --quiet 2>/dev/null; then
  warn "fetch origin/$BASE failed; cannot judge merge status, skipping (fail-soft)"
  exit 0
fi

branch_of() {
  git -C "$MAIN_WT" worktree list --porcelain 2>/dev/null \
    | awk -v w="$1" '$1=="worktree"{cur=$2} $1=="branch" && cur==w {sub("refs/heads/","",$2); print $2}'
}

# Newest mtime among the directory and its files, excluding .git internals noise.
last_touched() {
  local newest
  newest="$(find "$1" -path "$1/.git" -prune -o -type f -exec stat -f '%m' {} + 2>/dev/null | sort -rn | head -1)"
  [[ -n "$newest" ]] || newest="$(find "$1" -path "$1/.git" -prune -o -type f -exec stat -c '%Y' {} + 2>/dev/null | sort -rn | head -1)"
  [[ -n "$newest" ]] || newest="$(stat -f %m "$1" 2>/dev/null || stat -c %Y "$1" 2>/dev/null || echo 0)"
  echo "$newest"
}

NOW="$(date +%s)"
LIMIT=$((DAYS * 86400))
removed=0
kept=0

keep() { say "KEEP $1 :: $2"; kept=$((kept + 1)); }

for wt in "$WT_ROOT"/*/; do
  wt="${wt%/}"
  [[ -d "$wt" ]] || continue
  if [[ -n "$CUR_WT" && "$wt" == "$CUR_WT" ]]; then keep "$wt" "current worktree"; continue; fi
  br="$(branch_of "$wt")"
  if [[ -z "$br" ]]; then keep "$wt" "no branch resolved (detached or unregistered)"; continue; fi
  age=$((NOW - $(last_touched "$wt")))
  if (( age < LIMIT )); then keep "$wt [$br]" "touched $((age / 3600))h ago (idle window ${DAYS}d)"; continue; fi
  if [[ -n "$(git -C "$wt" status --porcelain 2>/dev/null)" ]]; then keep "$wt [$br]" "uncommitted changes"; continue; fi
  if ! git -C "$MAIN_WT" merge-base --is-ancestor "$br" "origin/$BASE" 2>/dev/null; then
    keep "$wt [$br]" "branch not merged into origin/$BASE"
    continue
  fi
  if (( APPLY )); then
    if git -C "$MAIN_WT" worktree remove "$wt" 2>/dev/null; then
      say "REMOVED $wt [$br] :: idle, clean, merged"
      git -C "$MAIN_WT" branch -d "$br" >/dev/null 2>&1 || warn "left branch $br in place (inspect manually)"
      removed=$((removed + 1))
    else
      warn "could not remove $wt; leaving it"
      kept=$((kept + 1))
    fi
  else
    say "WOULD REMOVE $wt [$br] :: idle > ${DAYS}d, clean, merged"
    removed=$((removed + 1))
  fi
done

if (( APPLY )); then git -C "$MAIN_WT" worktree prune 2>/dev/null || true; fi
say "$([[ $APPLY -eq 1 ]] && echo removed || echo 'would remove') $removed, kept $kept"
exit 0
