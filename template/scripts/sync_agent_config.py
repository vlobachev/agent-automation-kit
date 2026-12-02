#!/usr/bin/env python3
"""Maintain the agent version lock `.claude/agents/versions.lock.json`.

    python3 scripts/sync_agent_config.py --write        # create / refresh the lock
    python3 scripts/sync_agent_config.py --check        # exit 1 on drift (CI)
    python3 scripts/sync_agent_config.py --bump coder   # version + 1, rewrite lock

Agents are `.claude/agents/*.md` with a restricted frontmatter: `name`,
`version` (positive int), `description`, `model`, `effort`, and `skills` as a
one-level list. The lock (schema 1) records per agent: version, model, effort,
skills, a content digest, and the digest of every past version (so an old
version stays verifiable in PR provenance). The digest is the sha256 of the
agent file minus its `version:` line plus the bytes of each preloaded skill
file. A changed digest needs a higher version; `--check` fails otherwise.

The main session may also carry a manually bumped `orchestrator` entry
(`--bump orchestrator`).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

DEFAULT_ROOT = Path(__file__).resolve().parent.parent
EFFORTS = {"low", "medium", "high", "xhigh", "max"}
ORCHESTRATOR = "orchestrator"
VERSION_LINE = re.compile(r"^version: \d+\n", re.MULTILINE)
SKILL_ITEM = re.compile(r"  - ([a-z0-9]+(?:-[a-z0-9]+)*)")


def agents_dir(root: Path) -> Path:
    return root / ".claude" / "agents"


def skills_dir(root: Path) -> Path:
    return root / ".claude" / "skills"


def lock_path(root: Path) -> Path:
    return agents_dir(root) / "versions.lock.json"


def parse_agent(path: Path) -> dict:
    text = path.read_text()
    if not text.startswith("---\n") or "\n---\n" not in text[4:]:
        raise ValueError(f"{path.name}: missing frontmatter")
    header = text[4:].split("\n---\n", 1)[0]
    meta: dict[str, str] = {}
    skills: list[str] = []
    reading = False
    for line in header.splitlines():
        if line.startswith("skills:"):
            if line.strip() != "skills:":
                raise ValueError(f"{path.name}: skills must be a one-level indented list")
            reading = True
        elif reading and line.startswith(" "):
            match = SKILL_ITEM.fullmatch(line)
            if not match:
                raise ValueError(f"{path.name}: invalid skills entry {line!r}")
            skills.append(match[1])
        elif line and not line.startswith(" ") and ":" in line:
            reading = False
            key, value = line.split(":", 1)
            meta[key.strip()] = value.strip()
    for key in ("name", "version", "effort"):
        if not meta.get(key):
            raise ValueError(f"{path.name}: frontmatter lacks {key}")
    if meta["name"] != path.stem:
        raise ValueError(f"{path.name}: name {meta['name']!r} differs from the file name")
    if not re.fullmatch(r"[1-9][0-9]*", meta["version"]):
        raise ValueError(f"{path.name}: version must be a positive integer")
    if meta["effort"] not in EFFORTS:
        raise ValueError(f"{path.name}: effort must be one of {sorted(EFFORTS)}")
    if len(set(skills)) != len(skills):
        raise ValueError(f"{path.name}: duplicate skills")
    return {"text": text, "version": int(meta["version"]), "model": meta.get("model", ""),
            "effort": meta["effort"], "skills": skills}


def digest(parts: list[bytes]) -> str:
    return hashlib.sha256(b"".join(hashlib.sha256(p).digest() for p in parts)).hexdigest()


def read_lock(root: Path) -> dict:
    path = lock_path(root)
    return json.loads(path.read_text())["agents"] if path.is_file() else {}


def grown_history(prior: dict | None, entry: dict) -> dict:
    """Version -> digest (null when unknown) for every version that ever existed; only grows."""
    history = dict((prior or {}).get("history") or {})
    for version in range(1, entry["version"] + 1):
        history.setdefault(str(version), None)
    history[str(entry["version"])] = entry.get("digest")
    return dict(sorted(history.items(), key=lambda item: int(item[0])))


def computed_lock(root: Path, old: dict, orchestrator_version: int | None = None) -> dict:
    entries: dict[str, dict] = {}
    for path in sorted(agents_dir(root).glob("*.md")):
        agent = parse_agent(path)
        parts = [VERSION_LINE.sub("", agent["text"], count=1).encode()]
        for name in agent["skills"]:
            skill = skills_dir(root) / name / "SKILL.md"
            parts.append(skill.read_bytes() if skill.is_file() else name.encode())
        entry = {"version": agent["version"], "model": agent["model"], "effort": agent["effort"],
                 "skills": agent["skills"], "digest": digest(parts)}
        entry["history"] = grown_history(old.get(path.stem), entry)
        entries[path.stem] = entry
    version = orchestrator_version or old.get(ORCHESTRATOR, {}).get("version", 1)
    orch = {"version": version, "model": old.get(ORCHESTRATOR, {}).get("model", ""), "skills": []}
    orch["history"] = grown_history(old.get(ORCHESTRATOR), orch)
    entries[ORCHESTRATOR] = orch
    return entries


def unbumped(old: dict, new: dict) -> list[str]:
    problems = []
    for name, entry in new.items():
        prior = old.get(name)
        if not prior:
            continue
        if entry["version"] < prior["version"]:
            problems.append(f"{name}: version went down ({prior['version']} -> {entry['version']})")
        elif entry.get("digest") != prior.get("digest") and entry["version"] == prior["version"]:
            problems.append(
                f"{name}: prompt, model or skills changed but version {prior['version']} did not "
                f"increase; run: python3 scripts/sync_agent_config.py --bump {name}"
            )
    return problems


def lock_bytes(entries: dict) -> bytes:
    return (json.dumps({"schema": 1, "agents": entries}, indent=2, sort_keys=True) + "\n").encode()


def drift(root: Path) -> list[str]:
    old = read_lock(root)
    new = computed_lock(root, old)
    problems = unbumped(old, new)
    path = lock_path(root)
    if not path.is_file():
        problems.append("missing: .claude/agents/versions.lock.json")
    elif path.read_bytes() != lock_bytes(new):
        problems.append("stale: .claude/agents/versions.lock.json")
    return problems


def write(root: Path, orchestrator_version: int | None = None) -> None:
    old = read_lock(root)
    new = computed_lock(root, old, orchestrator_version)
    problems = unbumped(old, new)
    if problems:
        raise ValueError("\n".join(problems))
    lock_path(root).parent.mkdir(parents=True, exist_ok=True)
    lock_path(root).write_bytes(lock_bytes(new))


def bump(root: Path, name: str) -> None:
    if name == ORCHESTRATOR:
        write(root, read_lock(root).get(ORCHESTRATOR, {}).get("version", 1) + 1)
        return
    path = agents_dir(root) / f"{name}.md"
    if not path.is_file():
        raise ValueError(f"unknown agent {name!r}")
    version = parse_agent(path)["version"]
    path.write_text(path.read_text().replace(f"version: {version}\n", f"version: {version + 1}\n", 1))
    write(root)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--check", action="store_true", help="exit 1 on drift")
    parser.add_argument("--write", action="store_true", help="create or refresh the lock (default)")
    parser.add_argument("--bump", metavar="AGENT", help="increment the agent version and rewrite the lock")
    parser.add_argument("--root", type=Path, default=DEFAULT_ROOT, help="project root (default: this repo)")
    args = parser.parse_args(argv)
    root = args.root.resolve()
    try:
        if args.bump:
            bump(root, args.bump)
        elif args.check:
            problems = drift(root)
            for problem in problems:
                print(problem, file=sys.stderr)
            if problems:
                print("run: python3 scripts/sync_agent_config.py --write", file=sys.stderr)
            return 1 if problems else 0
        else:
            write(root)
    except (ValueError, OSError, json.JSONDecodeError) as error:
        print(error, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
