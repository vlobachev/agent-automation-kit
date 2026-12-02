#!/bin/sh
# Install the leak-gate git hooks into this repository (works from any worktree).
#
#   tools/install-git-hooks.sh --denylist /path/to/private/leak-denylist.txt
#
# The denylist path is stored in the repo-local git config (`kit.leakDenylist`),
# never in a tracked file. Keep the denylist OUTSIDE this repository.
set -eu

denylist=""
while [ $# -gt 0 ]; do
  case "$1" in
    --denylist) denylist="$2"; shift 2 ;;
    *) echo "usage: $0 --denylist FILE" >&2; exit 2 ;;
  esac
done

[ -n "$denylist" ] && [ -f "$denylist" ] || { echo "denylist file required and must exist" >&2; exit 2; }
case "$denylist" in
  /*) ;;
  *) denylist="$(cd "$(dirname "$denylist")" && pwd)/$(basename "$denylist")" ;;
esac

root=$(git rev-parse --show-toplevel)
case "$denylist" in
  "$root"/*) echo "refusing: denylist must live outside the repository" >&2; exit 2 ;;
esac

hooks=$(git rev-parse --git-path hooks)
mkdir -p "$hooks"
for h in pre-commit commit-msg pre-push; do
  cp "$root/tools/git-hooks/$h" "$hooks/$h"
  chmod +x "$hooks/$h"
done
git config --local kit.leakDenylist "$denylist"
echo "leak-gate hooks installed in $hooks (pre-commit, commit-msg, pre-push)"
