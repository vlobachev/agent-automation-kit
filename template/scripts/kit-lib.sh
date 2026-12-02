#!/usr/bin/env bash
# Shared helpers for kit scripts. Source it; do not execute it.
#
# Config lives in `.kit/config.env` (KEY=VALUE lines, written by the installer,
# never executed: it is parsed, not sourced). Lookup order: $KIT_CONFIG,
# ./.kit/config.env, the current checkout, the main checkout (worktrees do not
# carry git-ignored files).

kit_main_root() {
  git -C "${1:-.}" worktree list --porcelain 2>/dev/null | awk '/^worktree /{print $2; exit}'
}

kit_config_file() {
  local cand top main
  top="$(git rev-parse --show-toplevel 2>/dev/null || true)"
  main="$(kit_main_root . || true)"
  for cand in "${KIT_CONFIG:-}" "./.kit/config.env" "${top:+$top/.kit/config.env}" "${main:+$main/.kit/config.env}"; do
    if [[ -n "$cand" && -f "$cand" ]]; then
      printf '%s\n' "$cand"
      return 0
    fi
  done
  return 1
}

# kit_cfg KEY [DEFAULT]: last assignment wins; surrounding quotes are stripped.
kit_cfg() {
  local key="$1" default="${2:-}" file value
  if file="$(kit_config_file)"; then
    value="$(grep -E "^${key}=" "$file" | tail -n 1 | cut -d= -f2- || true)"
    value="${value%\"}"; value="${value#\"}"
    value="${value%\'}"; value="${value#\'}"
    if [[ -n "$value" ]]; then
      printf '%s\n' "$value"
      return 0
    fi
  fi
  printf '%s\n' "$default"
}

# kit_link_shared MAIN_CHECKOUT WORKTREE: symlink every SHARED_LINKS entry
# (comma list of paths relative to the repo root) from the main checkout.
# Missing sources are skipped; a real file already in the worktree is never clobbered.
kit_link_shared() {
  local main="$1" wt="$2" list rel src dst
  list="$(kit_cfg SHARED_LINKS "")"
  [[ -n "$list" ]] || return 0
  local IFS=,
  for rel in $list; do
    rel="${rel## }"; rel="${rel%% }"
    [[ -n "$rel" ]] || continue
    src="$main/$rel"
    dst="$wt/$rel"
    if [[ ! -e "$src" ]]; then
      printf '[kit] skip %s: not in main checkout\n' "$rel" >&2
      continue
    fi
    if [[ -L "$dst" ]]; then
      rm -f "$dst"
    elif [[ -e "$dst" ]]; then
      printf '[kit] skip %s: real file exists in worktree\n' "$rel" >&2
      continue
    fi
    mkdir -p "$(dirname "$dst")"
    ln -s "$src" "$dst"
    printf '[kit] linked %s\n' "$rel" >&2
  done
}
