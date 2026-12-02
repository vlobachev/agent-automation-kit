#!/usr/bin/env python3
"""Print an agent's PR provenance line from the version lock.

    python3 scripts/agent_stamp.py coder
    python3 scripts/agent_stamp.py orchestrator --model <model-id>
    python3 scripts/agent_stamp.py --verify-body BODY.md LOCK.json [LOCK.json ...]

The line is role provenance (`Built by: agent@version`), independent of any
AI co-author attribution in commits.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

LOCK = Path(__file__).resolve().parent.parent / ".claude" / "agents" / "versions.lock.json"
# The agent@version part is the contract; the trailing " · model · skills" is informational.
BUILT_BY = re.compile(r"^Built by: ([a-z][a-z0-9-]*)@([1-9][0-9]*)(?: · .*)?\s*$", re.MULTILINE)


def stamp(agents: dict, name: str, model: str | None = None) -> str:
    entry = agents.get(name)
    if not entry:
        raise ValueError(f"unknown agent {name!r}; known: {', '.join(sorted(agents))}")
    skills = ", ".join(entry.get("skills") or []) or "none"
    return f"Built by: {name}@{entry['version']} · {model or entry.get('model') or 'unknown'} · {skills}"


def built_by_lines(body: str) -> list[tuple[str, int]]:
    return [(m[1], int(m[2])) for m in BUILT_BY.finditer(body or "")]


def known_version(entry: dict, version: int) -> bool:
    """Current or recorded in history; never a future version."""
    current = entry.get("version", 0)
    if version == current:
        return True
    return version < current and str(version) in (entry.get("history") or {})


def verify_body(body: str, locks: list[dict]) -> str | None:
    """Return a refusal reason, or None when every Built by line is a locked agent@version."""
    lines = built_by_lines(body)
    if not lines:
        return "the PR body has no 'Built by: <agent>@<version>' line"
    for name, version in lines:
        if not any(known_version(agents.get(name, {}), version) for agents in locks):
            return f"'{name}@{version}' is not in .claude/agents/versions.lock.json on the base or the PR branch"
    return None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("agent", nargs="?")
    parser.add_argument("--model")
    parser.add_argument("--lock", type=Path, default=LOCK)
    parser.add_argument("--verify-body", nargs="+", metavar=("BODY", "LOCK"))
    args = parser.parse_args(argv)
    try:
        if args.verify_body:
            body, *lock_files = args.verify_body
            locks = [json.loads(Path(f).read_text() or "{}").get("agents", {}) for f in lock_files]
            reason = verify_body(Path(body).read_text(), locks)
            if reason:
                print(reason, file=sys.stderr)
            return 1 if reason else 0
        if not args.agent:
            parser.error("agent name required")
        print(stamp(json.loads(args.lock.read_text())["agents"], args.agent, args.model))
        return 0
    except (ValueError, OSError, json.JSONDecodeError) as error:
        print(error, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
