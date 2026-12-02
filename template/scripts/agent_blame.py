#!/usr/bin/env python3
"""Trace a file (or line) to the agent@version that built it.

    python3 scripts/agent_blame.py src/module.py
    python3 scripts/agent_blame.py src/module.py:120

Last commit touching it, then its merged PR (via gh), then the PR's `Built by:` lines.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from agent_stamp import built_by_lines  # noqa: E402


def sh(*args: str) -> str:
    return subprocess.run(args, capture_output=True, text=True, check=True).stdout.strip()


def last_commit(path: str, line: str | None) -> str:
    if line:
        return sh("git", "blame", "-L", f"{line},{line}", "--porcelain", path).split()[0]
    return sh("git", "log", "-1", "--format=%H", "--", path)


def trace(target: str) -> list[str]:
    path, _, line = target.partition(":")
    sha = last_commit(path, line or None)
    if not sha:
        return [f"no commit found for {path}"]
    # gh fills {owner}/{repo} from the current repository.
    pulls = json.loads(sh("gh", "api", f"repos/{{owner}}/{{repo}}/commits/{sha}/pulls") or "[]")
    pulls = [p for p in pulls if p.get("merged_at")]
    if not pulls:
        return [f"no merged PR found for commit {sha[:8]}"]
    pr = pulls[0]
    stamps = built_by_lines(pr.get("body") or "")
    when = pr["merged_at"][:10]
    if not stamps:
        return [f"before provenance, {pr['html_url']}, {when}"]
    return [f"{name}@{version}, {pr['html_url']}, {when}" for name, version in stamps]


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__, file=sys.stderr)
        return 2
    try:
        print("\n".join(trace(sys.argv[1])))
    except (subprocess.CalledProcessError, FileNotFoundError, KeyError, json.JSONDecodeError) as error:
        print(f"blame failed: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
