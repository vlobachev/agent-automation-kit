#!/usr/bin/env bash
# scripts/wt-new.sh <slug> [-- base-branch]
#
# Bootstrap a git worktree for a feature branch off origin/dev (or another
# base branch) and symlink heavy shared resources from the main checkout:
#   - .env
#   - data/
#   - app/.venv
#   - app/frontend/node_modules
#
# No automatic builds. Drift in requirements.txt / package-lock.json prints
# a warning so you can decide to re-install rather than running a slow
# install on every worktree creation.
#
# Usage:
#   scripts/wt-new.sh foo                # branch feat/foo off origin/dev
#   scripts/wt-new.sh foo dev            # branch feat/foo off origin/dev (explicit)
#   scripts/wt-new.sh foo main           # branch feat/foo off origin/main
#   scripts/wt-new.sh fix/123-bug        # use the slug verbatim as the branch name

set -euo pipefail

SLUG="${1:-}"
BASE_BRANCH="${2:-dev}"

if [[ -z "$SLUG" ]]; then
  echo "usage: scripts/wt-new.sh <slug> [base-branch]" >&2
  echo "  slug is used both as the worktree dir suffix (/tmp/wt-<slug>) and the branch name." >&2
  echo "  base-branch defaults to 'dev'." >&2
  exit 2
fi

# Sanitize slug for the directory name (replace '/' so /tmp path is flat).
DIR_SLUG="${SLUG//\//-}"
BRANCH="$SLUG"
WT_DIR="/tmp/wt-${DIR_SLUG}"

# Locate the *main* worktree (its path is the source for symlinks). The first
# entry of `git worktree list --porcelain` is the main worktree.
MAIN_WT="$(git worktree list --porcelain | awk '/^worktree /{print $2; exit}')"
if [[ -z "$MAIN_WT" ]]; then
  echo "error: could not detect main worktree (are you inside a git repo?)" >&2
  exit 1
fi

color()  { printf '\033[%sm%s\033[0m' "$1" "$2"; }
info()   { echo "$(color 36 "ℹ")  $*"; }
ok()     { echo "$(color 32 "✓")  $*"; }
warn()   { echo "$(color 33 "⚠")  $*" >&2; }
die()    { echo "$(color 31 "✗")  $*" >&2; exit 1; }

info "main checkout: $MAIN_WT"
info "new worktree:  $WT_DIR (branch: $BRANCH off origin/$BASE_BRANCH)"

if [[ -e "$WT_DIR" ]]; then
  die "$WT_DIR already exists — pick a different slug or remove it first (git worktree remove $WT_DIR)"
fi

git -C "$MAIN_WT" fetch origin "$BASE_BRANCH"

# If branch already exists locally, check it out into the worktree instead of -b.
if git -C "$MAIN_WT" show-ref --verify --quiet "refs/heads/$BRANCH"; then
  info "branch $BRANCH already exists locally — checking it out (not recreating)"
  git -C "$MAIN_WT" worktree add "$WT_DIR" "$BRANCH"
else
  git -C "$MAIN_WT" worktree add "$WT_DIR" -b "$BRANCH" "origin/$BASE_BRANCH"
fi

# --- Symlink shared resources ------------------------------------------------

link_if_exists() {
  local rel="$1"        # path relative to repo root
  local src="$MAIN_WT/$rel"
  local dst="$WT_DIR/$rel"

  if [[ ! -e "$src" ]]; then
    warn "skip $rel — not present in main checkout"
    return 0
  fi
  if [[ -e "$dst" || -L "$dst" ]]; then
    # Tracked files (.env is gitignored, but data/ may exist as a tracked dir).
    if [[ -L "$dst" ]]; then
      rm "$dst"
    else
      # If the worktree already has a real file/dir here, don't clobber it —
      # the user (or future tooling) may want that branch's own copy.
      warn "skip $rel — already exists in worktree (not a symlink)"
      return 0
    fi
  fi
  mkdir -p "$(dirname "$dst")"
  ln -s "$src" "$dst"
  ok "linked $rel"
}

link_if_exists ".env"
link_if_exists "app/.venv"
link_if_exists "app/frontend/node_modules"
# data/ itself is tracked (eval datasets live in it). Only the runtime cache
# file is heavy/regenerable, so symlink that specific file rather than the dir.
link_if_exists "data/app_cache.db"

# --- Drift checks ------------------------------------------------------------

drift_warn() {
  local rel="$1"        # path to lockfile, relative to repo root
  local hint="$2"       # remediation hint
  local src="$MAIN_WT/$rel"
  local dst="$WT_DIR/$rel"
  if [[ ! -f "$src" || ! -f "$dst" ]]; then
    return 0
  fi
  if ! cmp -s "$src" "$dst"; then
    warn "$rel differs between main checkout and new worktree — symlinked deps may be stale"
    warn "  → $hint"
  fi
}

drift_warn "app/requirements.txt" \
  "cd $WT_DIR/app && rm .venv && make init  # rebuild venv for this branch"
drift_warn "app/requirements-dev.txt" \
  "cd $WT_DIR/app && rm .venv && make init  # rebuild venv for this branch"
drift_warn "app/frontend/package-lock.json" \
  "cd $WT_DIR/app/frontend && rm node_modules && npm ci  # reinstall for this branch"

# --- Next steps --------------------------------------------------------------

cat <<EOF

$(color 32 "Worktree ready.")  Next steps:

  cd $WT_DIR

  # ... do your work, commit on $BRANCH ...

  git push -u origin $BRANCH
  gh pr create --base $BASE_BRANCH --title "..." --body "..."

When done:
  git worktree remove $WT_DIR
EOF
