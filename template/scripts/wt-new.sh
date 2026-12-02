#!/usr/bin/env bash
# scripts/wt-new.sh <slug> [base-branch]
#
# Manual/CI helper: create a worktree for a feature branch off a fresh
# origin/<base> under .claude/worktrees/<slug>, then symlink SHARED_LINKS
# (.kit/config.env) from the main checkout. The WorktreeCreate hook
# (wt-hook-create.sh) does the same inside Claude Code sessions.
#
# Usage:
#   scripts/wt-new.sh foo          # branch "foo" off origin/<DEFAULT_BRANCH>
#   scripts/wt-new.sh fix/12-bug   # slug used verbatim as the branch name

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=kit-lib.sh
source "$SCRIPT_DIR/kit-lib.sh"

SLUG="${1:-}"
if [[ -z "$SLUG" ]]; then
  echo "usage: scripts/wt-new.sh <slug> [base-branch]" >&2
  exit 2
fi

MAIN_WT="$(kit_main_root .)"
[[ -n "$MAIN_WT" ]] || { echo "error: not inside a git repo" >&2; exit 1; }
BASE_BRANCH="${2:-$(cd "$MAIN_WT" && kit_cfg DEFAULT_BRANCH main)}"

BRANCH="$SLUG"
WT_DIR="$MAIN_WT/.claude/worktrees/${SLUG//\//-}"

[[ ! -e "$WT_DIR" ]] || { echo "error: $WT_DIR already exists" >&2; exit 1; }

git -C "$MAIN_WT" fetch origin "$BASE_BRANCH"
mkdir -p "$(dirname "$WT_DIR")"
if git -C "$MAIN_WT" show-ref --verify --quiet "refs/heads/$BRANCH"; then
  git -C "$MAIN_WT" worktree add "$WT_DIR" "$BRANCH"
else
  git -C "$MAIN_WT" worktree add "$WT_DIR" -b "$BRANCH" "origin/$BASE_BRANCH"
fi

(cd "$MAIN_WT" && kit_link_shared "$MAIN_WT" "$WT_DIR")

cat <<EOF

Worktree ready: $WT_DIR  (branch $BRANCH off origin/$BASE_BRANCH)

  cd $WT_DIR
  git push -u origin $BRANCH
  gh pr create --base $BASE_BRANCH

When merged: scripts/wt-finish.sh $BRANCH
EOF
