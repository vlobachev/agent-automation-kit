#!/usr/bin/env python3
"""Per agent@version scorecard: merged PRs, rework signal, owner corrections.

    python3 scripts/agent_scorecard.py [--since 30d] [--corrections-log PATH]

- PRs: merged PRs whose body carries a `Built by:` line for that agent@version.
- Rework: of those PRs, how many were followed within 7 days by a merged
  `fix`-prefixed PR touching one of the same files (a cheap signal, not proof).
- Corrections (optional): lines in the corrections log (default `docs/corrections.log`,
  or CORRECTIONS_LOG) containing an `agent=<name>@<version>` token.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from agent_stamp import built_by_lines  # noqa: E402

REWORK_WINDOW = timedelta(days=7)
TOKEN = re.compile(r"\bagent=([a-z][a-z0-9-]*@[1-9][0-9]*)\b")
UNSTAMPED = "(before provenance)"
DEFAULT_LOG = Path(__file__).resolve().parent.parent / "docs" / "corrections.log"


def when(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def aggregate(prs: list[dict], corrections: list[str], since: datetime) -> dict[str, dict[str, int]]:
    rows: dict[str, dict[str, int]] = defaultdict(lambda: {"prs": 0, "rework": 0, "corrections": 0})
    merged = [(pr, when(pr["mergedAt"]), {f["path"] for f in pr.get("files", [])}) for pr in prs]
    for pr, at, files in merged:
        if at < since:
            continue
        keys = [f"{n}@{v}" for n, v in built_by_lines(pr.get("body") or "")] or [UNSTAMPED]
        fixed = any(
            other["number"] != pr["number"] and other["title"].lower().startswith("fix")
            and at < other_at <= at + REWORK_WINDOW and files & other_files
            for other, other_at, other_files in merged
        )
        for key in keys:
            rows[key]["prs"] += 1
            rows[key]["rework"] += int(fixed)
    for line in corrections:
        for key in TOKEN.findall(line):
            rows[key]["corrections"] += 1
    return rows


def table(rows: dict[str, dict[str, int]]) -> str:
    out = ["| agent@version | PRs | rework | corrections |", "|---|---|---|---|"]
    for key in sorted(rows):
        out.append(f"| {key} | {rows[key]['prs']} | {rows[key]['rework']} | {rows[key]['corrections']} |")
    return "\n".join(out)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--since", default="30d", help="window such as 30d")
    parser.add_argument("--corrections-log", type=Path, default=Path(os.environ.get("CORRECTIONS_LOG", DEFAULT_LOG)))
    args = parser.parse_args()
    match = re.fullmatch(r"([1-9][0-9]*)d", args.since)
    if not match:
        parser.error("--since must look like 30d")
    since = datetime.now(timezone.utc) - timedelta(days=int(match[1]))
    # Look back a further week so a fix merged after the window still counts against earlier PRs.
    start = (since - REWORK_WINDOW).date().isoformat()
    try:
        listing = subprocess.run(
            ["gh", "pr", "list", "--state", "merged", "--limit", "1000", "--search", f"merged:>={start}",
             "--json", "number,title,body,mergedAt,files"],
            capture_output=True, text=True, check=True,
        ).stdout
    except (subprocess.CalledProcessError, FileNotFoundError) as error:
        print(f"gh pr list failed: {error}", file=sys.stderr)
        return 1
    log = args.corrections_log
    corrections = log.read_text().splitlines() if log.is_file() else []
    print(table(aggregate(json.loads(listing), corrections, since)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
