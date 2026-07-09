#!/usr/bin/env bash
# Setup script for the remote agent environment.
# Paste this into the "Setup script" field of the Claude Code environment
# at https://claude.ai/code/environments
#
# Runs once per routine execution before the agent starts.
# Adapt the repo marker, dependency install, and smoke checks to your stack.

set -euo pipefail

echo "::: dev environment setup :::"

# --- Locate the repo ---
# claude.ai/code remote env doesn't guarantee cwd=repo root; the clone
# target varies (cwd, $HOME, /workspace, /repo, etc). Find the repo by
# a known marker file before doing anything else. Replace REPO_MARKER and
# REPO_NAME with values that identify your project.
REPO_MARKER="app/requirements.txt"   # a file that exists only at your repo root
REPO_NAME="your-repo"                # the cloned directory name
echo "Start cwd: $(pwd) (HOME=$HOME)"

find_repo() {
  # 1) cwd
  [ -f "$REPO_MARKER" ] && { echo "."; return 0; }
  # 2) common env vars that platforms set to the repo dir
  for v in "${CLAUDE_PROJECT_DIR:-}" "${GITHUB_WORKSPACE:-}" "${REPO_DIR:-}" "${WORKSPACE:-}"; do
    [ -n "$v" ] && [ -f "$v/$REPO_MARKER" ] && { echo "$v"; return 0; }
  done
  # 3) common fixed locations, including the cwd's parent (the env starts
  # us in /home/user but clones siblings under /home/*)
  for d in \
      "$HOME/$REPO_NAME" \
      "/home/user/$REPO_NAME" "/home/claude/$REPO_NAME" "/home/ubuntu/$REPO_NAME" \
      "/home/$REPO_NAME" \
      "/workspace/$REPO_NAME" "/workspace" \
      "/repo" "/srv/$REPO_NAME" "/app/$REPO_NAME"; do
    [ -f "$d/$REPO_MARKER" ] && { echo "$d"; return 0; }
  done
  # 4) bounded filesystem search — look anywhere under /, max depth 6,
  # skip noisy paths.
  local hit
  hit=$(find / -maxdepth 6 -type f -path "*/$REPO_MARKER" \
        ! -path '*/node_modules/*' ! -path '*/.venv/*' ! -path '/proc/*' \
        ! -path '/sys/*' 2>/dev/null | head -1)
  [ -n "$hit" ] && { echo "$(dirname "$(dirname "$hit")")"; return 0; }
  return 1
}

if REPO_ROOT=$(find_repo); then
  cd "$REPO_ROOT"
  echo "Working from: $(pwd)"
else
  echo "FATAL: cannot find the repo. Diagnostics:"
  echo "  pwd=$(pwd)"
  echo "  HOME=$HOME"
  echo "  ls /:"; ls -la / 2>/dev/null | head -40
  echo "  ls /home:"; ls -la /home 2>/dev/null | head -30
  echo "  ls /home/user:"; ls -la /home/user 2>/dev/null | head -20
  echo "  ls \$HOME:"; ls -la "$HOME" 2>/dev/null | head -20
  echo "  ls /workspace:"; ls -la /workspace 2>/dev/null | head -20
  echo "  find / -maxdepth 4 -name $REPO_NAME -type d:"
  find / -maxdepth 4 -name "$REPO_NAME" -type d 2>/dev/null | head -10
  exit 1
fi

# --- System sanity ---
node --version
python3 --version
git --version

# --- Node deps (if your repo has any) ---
if [ -f package.json ]; then
  echo "Installing Node deps..."
  npm ci --no-audit --no-fund --prefer-offline
fi

# --- Python deps (adapt the path to your layout) ---
echo "Setting up Python venv..."
cd app
python3 -m venv .venv
.venv/bin/pip install --upgrade pip wheel --quiet
.venv/bin/pip install -r requirements.txt --quiet
cd -

# --- Frontend deps — install but don't build ---
# Comment this block out if the routine never touches UI; saves cold-start time.
if [ -f app/frontend/package.json ]; then
  echo "Installing frontend deps..."
  cd app/frontend
  npm ci --no-audit --no-fund --prefer-offline
  cd -
fi

# --- Smoke checks (matches your pre-commit import/build rule) ---
# Replace these with imports/builds that prove your project is wired up.
echo "Smoke checks..."
app/.venv/bin/python -c "import sys; sys.path.insert(0, 'app'); from server import app as _" \
  && echo "OK: backend imports" \
  || echo "WARN: backend import failed"

# --- Git identity (so commits look right, not from 'root') ---
git config user.name  "your-repo-bot[bot]"
git config user.email "your-repo-bot[bot]@users.noreply.github.com"

# --- GitHub App auth: mint a short-lived installation token ---
# Requires env:
#   GH_APP_ID                — numeric App ID
#   GH_APP_INSTALLATION_ID   — numeric installation ID
#   GH_APP_PRIVATE_KEY_B64   — PEM contents, base64-encoded single line
#                              (claude.ai env vars don't accept multiline,
#                               so we base64 the .pem locally and decode here)
# Token TTL = 1 hour, more than enough for one routine run.
if [ -n "${GH_APP_PRIVATE_KEY_B64:-}" ]; then
  GH_APP_PRIVATE_KEY=$(echo "$GH_APP_PRIVATE_KEY_B64" | base64 -d)
  export GH_APP_PRIVATE_KEY
fi

if [ -n "${GH_APP_ID:-}" ] && [ -n "${GH_APP_PRIVATE_KEY:-}" ] && [ -n "${GH_APP_INSTALLATION_ID:-}" ]; then
  echo "Minting GitHub App installation token..."
  GITHUB_TOKEN=$(python3 - <<'PY'
import os, time, json, base64, urllib.request, sys
try:
    import jwt  # PyJWT
except ImportError:
    import subprocess
    subprocess.check_call([sys.executable, "-m", "pip", "install", "--quiet", "PyJWT", "cryptography"])
    import jwt

app_id   = os.environ["GH_APP_ID"]
inst_id  = os.environ["GH_APP_INSTALLATION_ID"]
pem      = os.environ["GH_APP_PRIVATE_KEY"]

now = int(time.time())
payload = {"iat": now - 60, "exp": now + 540, "iss": app_id}
encoded = jwt.encode(payload, pem, algorithm="RS256")

req = urllib.request.Request(
    f"https://api.github.com/app/installations/{inst_id}/access_tokens",
    method="POST",
    headers={
        "Authorization": f"Bearer {encoded}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    },
)
with urllib.request.urlopen(req) as r:
    print(json.loads(r.read())["token"])
PY
)
  export GITHUB_TOKEN
  # gh CLI auto-reads GITHUB_TOKEN. Verify:
  gh auth status || echo "WARN: gh not authenticated via App token"
  # Also configure git to use the token for HTTPS push
  git config --global url."https://x-access-token:${GITHUB_TOKEN}@github.com/".insteadOf "https://github.com/"
else
  echo "WARN: GH_APP_ID / GH_APP_INSTALLATION_ID / GH_APP_PRIVATE_KEY_B64 not all set"
  echo "WARN: git push and gh commands will fail"
fi

echo "::: setup complete :::"
