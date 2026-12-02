#!/bin/sh
# Agent Automation Kit installer: checks python3 >= 3.9, then runs kit/init.py.
# Usage: ./install.sh [TARGET_DIR] [--config FILE] [--yes] [--overwrite] [--dry-run] [--packs a,b]
set -eu

here=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)

if ! command -v python3 >/dev/null 2>&1; then
  echo "error: python3 (3.9 or newer) is required" >&2
  exit 1
fi
if ! python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)'; then
  echo "error: python3 3.9 or newer is required" >&2
  exit 1
fi

exec python3 "$here/kit/init.py" "$@"
