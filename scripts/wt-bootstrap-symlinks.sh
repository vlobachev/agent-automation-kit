#!/usr/bin/env bash
# scripts/wt-bootstrap-symlinks.sh [worktree-path]
#
# Symlink shared resources (.env, data/app_cache.db, etc.) from the main
# checkout into a freshly-created worktree. Heavy directories like app/.venv
# and app/frontend/node_modules are handled natively by Claude Code's
# `worktree.symlinkDirectories` setting and are NOT touched here.
#
# Usage:
#   scripts/wt-bootstrap-symlinks.sh /path/to/worktree   # manual / from CI
#   <hook-json>  | scripts/wt-bootstrap-symlinks.sh      # WorktreeCreate hook
#
# Path is resolved in this order:
#   1. $1 argument
#   2. $CLAUDE_WORKTREE_PATH env var
#   3. JSON on stdin: try ($cwd + "/.claude/worktrees/" + $name) — the
#      WorktreeCreate schema — then explicit per-tool path fields
#      (.tool_response.path, .tool_response.cwd, .tool_response.worktree_path,
#      .worktree_path).
#
# If none of those resolve, the script logs a diagnostic and exits 0 WITHOUT
# echoing anything on stdout. There is intentionally NO "newest worktree"
# fallback — when multiple agents have parallel worktrees, guessing the
# newest one can return another agent's worktree, and the harness will
# trust that stdout as the session's cwd. See #332.
#
# Exits 0 even on partial failure — a worktree without symlinks is degraded
# but usable; failing the hook would be more disruptive than helpful.

set -uo pipefail

log()  { printf '[wt-bootstrap] %s\n' "$*" >&2; }
warn() { printf '[wt-bootstrap] WARN: %s\n' "$*" >&2; }

# --- Resolve worktree path ---------------------------------------------------

WT_DIR=""

# 1. Explicit argument.
if [[ -n "${1:-}" ]]; then
  WT_DIR="$1"
fi

# 2. Env var.
if [[ -z "$WT_DIR" && -n "${CLAUDE_WORKTREE_PATH:-}" ]]; then
  WT_DIR="$CLAUDE_WORKTREE_PATH"
fi

# 3. JSON on stdin (only if stdin is not a TTY).
#
# Priority order, picked to disambiguate WorktreeCreate vs PostToolUse payloads:
#   a. Combine .cwd + .name → "$cwd/.claude/worktrees/$name" (WorktreeCreate schema)
#   b. Explicit per-tool path fields (.tool_response.cwd / .path / .worktree_path)
#
# Bare .cwd is intentionally NOT trusted on its own — for WorktreeCreate it is
# the project root, not the new worktree.
HOOK_JSON=""
if [[ -z "$WT_DIR" && ! -t 0 ]] && command -v jq >/dev/null 2>&1; then
  HOOK_JSON="$(cat || true)"
  if [[ -n "$HOOK_JSON" ]]; then
    # a. WorktreeCreate: cwd + name. Do NOT require the candidate to exist
    # yet — for WorktreeCreate the hook may run before the directory is
    # materialized; the existence check at the bottom of this block will
    # still bail out cleanly if so.
    project_root="$(printf '%s' "$HOOK_JSON" | jq -r '.cwd // empty' 2>/dev/null || true)"
    name="$(printf '%s' "$HOOK_JSON" | jq -r '.name // .tool_input.name // empty' 2>/dev/null || true)"
    if [[ -n "$project_root" && -n "$name" ]]; then
      WT_DIR="$project_root/.claude/worktrees/$name"
    fi
    # b. PostToolUse and similar — explicit path fields.
    if [[ -z "$WT_DIR" ]]; then
      for field in '.tool_response.path' '.tool_response.cwd' '.tool_response.worktree_path' '.worktree_path'; do
        candidate="$(printf '%s' "$HOOK_JSON" | jq -r "$field // empty" 2>/dev/null || true)"
        # Require directory existence here because these fields claim to
        # point at an already-created worktree.
        if [[ -n "$candidate" && -d "$candidate" ]]; then
          WT_DIR="$candidate"
          break
        fi
      done
    fi
  fi
fi

# Intentionally NO fallback to "git worktree list | tail -1" — see header.
# When the path can't be resolved, refuse to guess. Outputting another
# agent's worktree path on stdout would cause the harness to chdir the
# session into that worktree (see #332).

if [[ -z "$WT_DIR" ]]; then
  warn "could not determine worktree path — refusing to guess (see #332)"
  if [[ -n "$HOOK_JSON" ]] && command -v jq >/dev/null 2>&1; then
    keys="$(printf '%s' "$HOOK_JSON" | jq -r '[paths(scalars)] | map(join(".")) | .[]' 2>/dev/null | tr '\n' ' ' || true)"
    [[ -n "$keys" ]] && warn "stdin JSON had scalar fields: $keys"
  fi
  exit 0
fi
if [[ ! -d "$WT_DIR" ]]; then
  warn "worktree path does not exist: $WT_DIR"
  exit 0
fi

# --- Locate the main checkout (source of symlinks) ---------------------------

MAIN_WT="$(git -C "$WT_DIR" worktree list --porcelain 2>/dev/null \
  | awk '/^worktree /{print $2; exit}' || true)"
if [[ -z "$MAIN_WT" ]]; then
  warn "could not locate main worktree from $WT_DIR — not a git worktree?"
  exit 0
fi
if [[ "$MAIN_WT" == "$WT_DIR" ]]; then
  log "skip: $WT_DIR IS the main checkout"
  exit 0
fi

log "main=$MAIN_WT"
log "new =$WT_DIR"

# --- Symlink helper ----------------------------------------------------------

link_file() {
  local rel="$1"
  local src="$MAIN_WT/$rel"
  local dst="$WT_DIR/$rel"

  if [[ ! -e "$src" ]]; then
    log "skip $rel — not in main checkout"
    return 0
  fi
  if [[ -L "$dst" ]]; then
    rm -f "$dst"
  elif [[ -e "$dst" ]]; then
    warn "skip $rel — real file/dir exists in worktree (not clobbering)"
    return 0
  fi
  mkdir -p "$(dirname "$dst")"
  ln -s "$src" "$dst"
  log "linked $rel"
}

# Files only — directories like app/.venv and app/frontend/node_modules are
# handled by `worktree.symlinkDirectories` in .claude/settings.json.
link_file ".env"
link_file "data/app_cache.db"

# Echo the resolved worktree path on stdout so Claude Code's WorktreeCreate
# hook contract is satisfied (the harness reads stdout to set the session's
# cwd). All diagnostic output above is on stderr. Only echo a path we
# actually resolved from explicit signal — never a guess (see #332).
echo "$WT_DIR"
exit 0
