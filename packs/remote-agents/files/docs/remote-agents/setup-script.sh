#!/usr/bin/env bash
# Setup script template for a scheduled / remote agent environment.
# Paste it into your platform's "setup script" field and adapt the placeholders.
# It runs before the agent starts, in a fresh sandbox each time.
#
# Credentials are NOT handled here: inject them through your platform's secret
# mechanism (see docs/credentials.md). Never write key material into this file.

set -euo pipefail

# --- Placeholders: replace with your project's values ---
REPO_MARKER="AGENTS.md"        # a file that exists only at your repo root
REPO_NAME="<REPO_NAME>"        # the cloned directory name
INSTALL_CMD='<INSTALL_CMD>'    # e.g. the command that installs dependencies
TEST_CMD='<TEST_CMD>'          # a fast smoke check proving the project is wired up

echo "::: agent environment setup :::"
echo "Start cwd: $(pwd)"

# --- Locate the repo ---
# The sandbox does not guarantee cwd = repo root; find it by a marker file.
find_repo() {
  [ -f "$REPO_MARKER" ] && { echo "."; return 0; }
  for v in "${CLAUDE_PROJECT_DIR:-}" "${GITHUB_WORKSPACE:-}" "${REPO_DIR:-}" "${WORKSPACE:-}"; do
    [ -n "$v" ] && [ -f "$v/$REPO_MARKER" ] && { echo "$v"; return 0; }
  done
  for d in "$HOME/$REPO_NAME" "/workspace/$REPO_NAME" "/workspace" "/repo"; do
    [ -f "$d/$REPO_MARKER" ] && { echo "$d"; return 0; }
  done
  local hit
  hit=$(find / -maxdepth 6 -type f -name "$REPO_MARKER" \
        ! -path '*/node_modules/*' ! -path '/proc/*' ! -path '/sys/*' 2>/dev/null | head -1)
  [ -n "$hit" ] && { dirname "$hit"; return 0; }
  return 1
}

if REPO_ROOT=$(find_repo); then
  cd "$REPO_ROOT"
  echo "Working from: $(pwd)"
else
  echo "FATAL: cannot find the repo (marker: $REPO_MARKER)"
  exit 1
fi

# --- Install dependencies ---
case "$INSTALL_CMD" in
  *"<"*) echo "SKIP: INSTALL_CMD is still a placeholder" ;;
  *) echo "Installing dependencies..."; bash -c "$INSTALL_CMD" ;;
esac

# --- Smoke check ---
case "$TEST_CMD" in
  *"<"*) echo "SKIP: TEST_CMD is still a placeholder" ;;
  *) bash -c "$TEST_CMD" && echo "OK: smoke check" || echo "WARN: smoke check failed" ;;
esac

# --- Git identity (so commits are not authored by 'root') ---
git config user.name  "agent-bot"
git config user.email "agent-bot@users.noreply.github.com"

# --- Credentials check (presence only, never print values) ---
if [ -z "${GITHUB_TOKEN:-}" ] && [ -z "${GH_TOKEN:-}" ]; then
  echo "WARN: no GitHub token injected; git push and gh commands will fail"
fi

echo "::: setup complete :::"
