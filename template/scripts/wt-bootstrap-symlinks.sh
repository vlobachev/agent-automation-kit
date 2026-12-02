#!/usr/bin/env bash
# scripts/wt-bootstrap-symlinks.sh [worktree-path]
#
# Symlink the shared resources listed in SHARED_LINKS (.kit/config.env) from
# the main checkout into an existing worktree. Used by the
# PostToolUse(EnterWorktree) hook; wt-hook-create.sh and wt-new.sh share the
# same link logic (scripts/kit-lib.sh).
#
# Path resolution order:
#   1. $1
#   2. $CLAUDE_WORKTREE_PATH
#   3. hook JSON on stdin: <cwd>/.claude/worktrees/<name>, then explicit path
#      fields (.tool_response.path / .cwd / .worktree_path, .worktree_path)
#
# There is deliberately NO "newest worktree" fallback: with parallel agents a
# guess can return another agent's worktree, and the harness trusts stdout as
# the session cwd. If nothing resolves, log and exit 0 with empty stdout.
# Always exits 0: a worktree without links is degraded, not broken.

set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=kit-lib.sh
source "$SCRIPT_DIR/kit-lib.sh"

log()  { printf '[wt-bootstrap] %s\n' "$*" >&2; }

WT_DIR="${1:-${CLAUDE_WORKTREE_PATH:-}}"

if [[ -z "$WT_DIR" && ! -t 0 ]]; then
  HOOK_JSON="$(cat || true)"
  if [[ -n "$HOOK_JSON" ]]; then
    WT_DIR="$(printf '%s' "$HOOK_JSON" | python3 -c '
import json, os, sys
try:
    d = json.load(sys.stdin)
except Exception:
    sys.exit(0)
tr = d.get("tool_response") if isinstance(d.get("tool_response"), dict) else {}
ti = d.get("tool_input") if isinstance(d.get("tool_input"), dict) else {}
name = d.get("name") or ti.get("name")
if d.get("cwd") and name:
    print(os.path.join(d["cwd"], ".claude", "worktrees", name))
    sys.exit(0)
for cand in (tr.get("path"), tr.get("cwd"), tr.get("worktree_path"), d.get("worktree_path")):
    if cand and os.path.isdir(cand):
        print(cand)
        sys.exit(0)
' 2>/dev/null || true)"
  fi
fi

if [[ -z "$WT_DIR" ]]; then
  log "could not determine worktree path; refusing to guess"
  exit 0
fi
if [[ ! -d "$WT_DIR" ]]; then
  log "worktree path does not exist: $WT_DIR"
  exit 0
fi

MAIN_WT="$(kit_main_root "$WT_DIR")"
if [[ -z "$MAIN_WT" ]]; then
  log "not a git worktree: $WT_DIR"
  exit 0
fi
if [[ "$MAIN_WT" == "$WT_DIR" ]]; then
  log "skip: $WT_DIR is the main checkout"
  exit 0
fi

(cd "$MAIN_WT" && kit_link_shared "$MAIN_WT" "$WT_DIR") || true

# Contract: the resolved path, and nothing else, on stdout.
echo "$WT_DIR"
exit 0
