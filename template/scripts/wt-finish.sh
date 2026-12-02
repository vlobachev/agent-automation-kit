#!/usr/bin/env bash
# scripts/wt-finish.sh <branch-or-worktree> [--dry-run] [--force] [--base <branch>]
# scripts/wt-finish.sh --all [--dry-run] [--base <branch>]
#
# Tear down a worktree + branch once its PR has merged: removes the
# worktree, deletes the local and remote branch, and prunes. Companion to
# scripts/wt-new.sh (which creates the worktree in the first place).
#
# Safety gates (all skippable with --force, except "refuses the main
# checkout" and "refuses the current worktree", which --force does NOT
# override — see below):
#   - Refuses to touch the main checkout (there's nothing to remove there).
#   - Refuses a worktree with uncommitted changes.
#   - Refuses a branch that isn't merged into origin/<base> (default: DEFAULT_BRANCH,
#     from .kit/config.env). A squash/rebase merge won't register
#     as an ancestor — that's exactly when --force (after you've confirmed
#     the PR merged) is appropriate.
#   - Refuses the worktree the session is currently standing in — git
#     cannot remove a worktree it is inside of; leave it first (e.g. the
#     `/finish` skill's ExitWorktree step), then re-run this script from
#     the main checkout.
#
# --dry-run prints what would happen without doing it. Always dry-run
# --all before running it for real.
#
# Examples:
#   scripts/wt-finish.sh feat/42-foo
#   scripts/wt-finish.sh feat/42-foo --base main
#   scripts/wt-finish.sh /tmp/wt-42-foo --dry-run
#   scripts/wt-finish.sh feat/42-foo --force   # branch not merged, but you know better
#   scripts/wt-finish.sh --all --dry-run

set -euo pipefail

color() { printf '\033[%sm%s\033[0m' "$1" "$2"; }
info()  { echo "$(color 36 "ℹ")  $*"; }
ok()    { echo "$(color 32 "✓")  $*"; }
warn()  { echo "$(color 33 "⚠")  $*" >&2; }
die()   { echo "$(color 31 "✗")  $*" >&2; exit 1; }

usage() {
  cat <<'EOF' >&2
usage:
  scripts/wt-finish.sh <branch-or-worktree> [--dry-run] [--force] [--base <branch>]
  scripts/wt-finish.sh --all [--dry-run] [--base <branch>]

  Removes a worktree + deletes its local/remote branch once its PR merged.
  --base defaults to DEFAULT_BRANCH from .kit/config.env. --force skips the "is it
  merged" and "is it dirty" checks; it does NOT let you remove the main
  checkout or the worktree the session is currently in.
EOF
  exit 2
}

TARGET=""
DRY_RUN=0
FORCE=0
ALL=0
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=kit-lib.sh
source "$SCRIPT_DIR/kit-lib.sh"
BASE_BRANCH="$(kit_cfg DEFAULT_BRANCH main)"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --dry-run) DRY_RUN=1; shift ;;
    --force) FORCE=1; shift ;;
    --all) ALL=1; shift ;;
    --base)
      [[ $# -ge 2 ]] || die "--base requires an argument"
      BASE_BRANCH="$2"; shift 2 ;;
    -h|--help) usage ;;
    -*) die "unknown flag: $1" ;;
    *)
      [[ -z "$TARGET" ]] || die "unexpected extra argument: $1"
      TARGET="$1"; shift ;;
  esac
done

if [[ $ALL -eq 0 && -z "$TARGET" ]]; then
  usage
fi
if [[ $ALL -eq 1 && -n "$TARGET" ]]; then
  die "--all does not take a target argument"
fi

MAIN_WT="$(git worktree list --porcelain | awk '/^worktree /{print $2; exit}')"
[[ -n "$MAIN_WT" ]] || die "could not detect main worktree (are you inside a git repo?)"

CURRENT_WT="$(git rev-parse --show-toplevel 2>/dev/null || true)"

git fetch origin "$BASE_BRANCH" --quiet

is_merged() {
  local branch="$1"
  git merge-base --is-ancestor "$branch" "origin/$BASE_BRANCH" 2>/dev/null
}

is_dirty() {
  local wt_path="$1"
  [[ -n "$(git -C "$wt_path" status --porcelain 2>/dev/null)" ]]
}

# Resolve a worktree entry (path + branch) for a given target, which may be
# a worktree path or a branch name.
resolve_worktree() {
  local target="$1"
  git worktree list --porcelain | awk -v t="$target" '
    /^worktree / { path=$2 }
    /^branch /   { branch=$2; sub("refs/heads/", "", branch) }
    /^$/         { if (path == t || branch == t) print path"\t"branch; path=""; branch="" }
    END          { if (path == t || branch == t) print path"\t"branch }
  '
}

finish_one() {
  local wt_path="$1" branch="$2"

  if [[ "$wt_path" == "$MAIN_WT" ]]; then
    die "refusing to touch the main checkout ($wt_path)"
  fi
  if [[ -n "$CURRENT_WT" && "$wt_path" == "$CURRENT_WT" ]]; then
    die "refusing to remove the worktree the session is currently in ($wt_path) — leave it first (see the /finish skill's ExitWorktree step), then re-run"
  fi

  info "target: $wt_path (branch: $branch)"

  if is_dirty "$wt_path"; then
    if [[ $FORCE -eq 1 ]]; then
      warn "[FORCE] $wt_path has uncommitted changes — removing anyway."
    else
      die "$wt_path has uncommitted changes — commit/stash first, or pass --force"
    fi
  fi

  if is_merged "$branch"; then
    ok "$branch is merged into origin/$BASE_BRANCH"
  else
    if [[ $FORCE -eq 1 ]]; then
      warn "[FORCE] $branch is not (detectably) merged into origin/$BASE_BRANCH — removing anyway."
    else
      die "$branch is not merged into origin/$BASE_BRANCH (a squash/rebase merge may not register — confirm the PR merged, then pass --force)"
    fi
  fi

  if [[ $DRY_RUN -eq 1 ]]; then
    info "[dry-run] would: git worktree remove $wt_path"
    info "[dry-run] would: git branch -D $branch"
    if git ls-remote --exit-code --heads origin "$branch" >/dev/null 2>&1; then
      info "[dry-run] would: git push origin --delete $branch"
    else
      info "[dry-run] remote branch already gone — nothing to delete"
    fi
    return 0
  fi

  git worktree remove "$wt_path" --force
  ok "removed worktree $wt_path"

  git branch -D "$branch" 2>/dev/null || warn "local branch $branch already gone"
  ok "deleted local branch $branch"

  if git ls-remote --exit-code --heads origin "$branch" >/dev/null 2>&1; then
    git push origin --delete "$branch"
    ok "deleted remote branch $branch"
  else
    info "remote branch $branch already gone — nothing to delete"
  fi

  git worktree prune
}

if [[ $ALL -eq 1 ]]; then
  info "sweeping all worktrees merged into origin/${BASE_BRANCH}…"
  found_any=0
  while IFS=$'\t' read -r wt_path branch; do
    [[ -n "$wt_path" ]] || continue
    [[ "$wt_path" == "$MAIN_WT" ]] && continue
    [[ -n "$CURRENT_WT" && "$wt_path" == "$CURRENT_WT" ]] && continue
    [[ -z "$branch" ]] && continue
    [[ "$wt_path" == "$MAIN_WT/.claude/worktrees/"* ]] || continue

    if is_dirty "$wt_path"; then
      warn "skip $wt_path — has uncommitted changes"
      continue
    fi
    if ! is_merged "$branch"; then
      warn "skip $wt_path ($branch) — not merged into origin/$BASE_BRANCH"
      continue
    fi

    found_any=1
    finish_one "$wt_path" "$branch"
  done < <(git worktree list --porcelain | awk '
    /^worktree / { path=$2 }
    /^branch /   { branch=$2; sub("refs/heads/", "", branch); print path"\t"branch; path=""; branch="" }
  ')

  [[ $found_any -eq 1 ]] || info "nothing to do — no merged, clean, non-current worktrees found"
  exit 0
fi

MATCH="$(resolve_worktree "$TARGET")"
[[ -n "$MATCH" ]] || die "no worktree found matching '$TARGET' (checked both worktree paths and branch names)"

WT_PATH="$(cut -f1 <<<"$MATCH")"
BRANCH="$(cut -f2 <<<"$MATCH")"
[[ -n "$BRANCH" ]] || die "$WT_PATH has no branch checked out (detached HEAD?) — cannot determine merge status"

finish_one "$WT_PATH" "$BRANCH"
