#!/usr/bin/env bash
# scripts/wt-hook-create.sh
#
# WorktreeCreate hook. A configured WorktreeCreate hook REPLACES the harness's
# own worktree creation, so this script must create the worktree itself.
#
# Input: hook JSON on stdin. Only "cwd" is guaranteed; "name", "branch" and
# "base_ref" are optional and get defaults:
#   name     -> wt-<epoch>-<4 hex>
#   branch   -> the name
#   base_ref -> origin/<DEFAULT_BRANCH> (fresh-fetched), else HEAD
#
# Output contract: exit 0 and the ONLY line on stdout is the absolute worktree
# path; everything else goes to stderr. Real git failures exit non-zero (an
# empty-stdout success would be read as failure by the harness).
#
# The worktree lives at <main checkout>/.claude/worktrees/<name>. Shared
# dirs/files from SHARED_LINKS in .kit/config.env are symlinked in (missing
# sources are skipped). Idempotent: if the worktree already exists it is
# reused and its path printed again.

set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=kit-lib.sh
source "$SCRIPT_DIR/kit-lib.sh"

log() { printf '[wt-hook-create] %s\n' "$*" >&2; }
die() { printf '[wt-hook-create] ERROR: %s\n' "$*" >&2; exit 1; }

HOOK_JSON="$(cat || true)"
[[ -n "$HOOK_JSON" ]] || die "no JSON received on stdin"

json_field() {
  printf '%s' "$HOOK_JSON" | python3 -c '
import json, sys
try:
    value = json.load(sys.stdin).get(sys.argv[1]) or ""
except Exception:
    value = ""
print(value if isinstance(value, str) else "")
' "$1" 2>/dev/null || true
}

PROJECT_DIR="$(json_field cwd)"
NAME="$(json_field name)"
BASE_REF="$(json_field base_ref)"
BRANCH="$(json_field branch)"

[[ -n "$PROJECT_DIR" && -d "$PROJECT_DIR" ]] || die "stdin JSON missing a usable .cwd"
# Names become a path component: keep them flat and safe.
if [[ -n "$NAME" && ! "$NAME" =~ ^[A-Za-z0-9._-]+$ ]]; then
  die "unsafe worktree name '$NAME' (allowed: letters, digits, dot, underscore, dash)"
fi
if [[ -z "$NAME" ]]; then
  NAME="wt-$(date +%s)-$(printf '%04x' "$((RANDOM % 65536))")"
  log "no .name in payload; generated $NAME"
fi
[[ -n "$BRANCH" ]] || BRANCH="$NAME"

MAIN_WT="$(kit_main_root "$PROJECT_DIR")"
[[ -n "$MAIN_WT" ]] || die "could not locate main checkout from cwd=$PROJECT_DIR"

cd "$MAIN_WT" || die "cannot enter $MAIN_WT"
DEFAULT_BRANCH="$(kit_cfg DEFAULT_BRANCH main)"
WT_DIR="$MAIN_WT/.claude/worktrees/$NAME"

# Idempotent: a registered worktree at this path is reused.
if [[ -e "$WT_DIR" ]]; then
  if git -C "$MAIN_WT" worktree list --porcelain | grep -Fxq "worktree $WT_DIR"; then
    log "worktree already exists: $WT_DIR (reusing)"
    kit_link_shared "$MAIN_WT" "$WT_DIR"
    echo "$WT_DIR"
    exit 0
  fi
  die "path exists but is not a registered worktree: $WT_DIR"
fi

git -C "$MAIN_WT" fetch origin "$DEFAULT_BRANCH" --quiet >/dev/null 2>&1 || log "fetch of origin/$DEFAULT_BRANCH failed; using the local ref"
if [[ -z "$BASE_REF" ]]; then
  if git -C "$MAIN_WT" rev-parse --verify --quiet "origin/$DEFAULT_BRANCH" >/dev/null; then
    BASE_REF="origin/$DEFAULT_BRANCH"
  else
    BASE_REF="HEAD"
  fi
  log "no .base_ref in payload; using $BASE_REF"
fi

mkdir -p "$(dirname "$WT_DIR")" || die "could not create parent of $WT_DIR"

if git -C "$MAIN_WT" show-ref --verify --quiet "refs/heads/$BRANCH"; then
  log "branch $BRANCH exists locally; checking it out"
  git -C "$MAIN_WT" worktree add "$WT_DIR" "$BRANCH" 1>&2 || die "git worktree add failed for existing branch $BRANCH"
else
  git -C "$MAIN_WT" worktree add "$WT_DIR" -b "$BRANCH" "$BASE_REF" 1>&2 || die "git worktree add failed (branch=$BRANCH base=$BASE_REF)"
fi
log "created $WT_DIR (branch=$BRANCH base=$BASE_REF)"

# Best effort: a worktree without links is degraded but usable.
kit_link_shared "$MAIN_WT" "$WT_DIR" || true

echo "$WT_DIR"
exit 0
