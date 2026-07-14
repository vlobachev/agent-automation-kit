#!/usr/bin/env python3
"""scripts/validate-frontmatter.py

CI guardrail for the skill/agent scoping convention documented in
docs/skills-and-agents.md. Without this, a malformed `skills:` list, a typo'd
`disable-model-invocation` value, or invalid settings.json would ship
silently and only surface as a confusing runtime failure downstream, in
every repo that copied this kit.

Validates:
  - Every .claude/agents/*.md file has parseable YAML frontmatter (delimited
    by `---` lines) containing a `name` key.
  - Every .claude/skills/*/SKILL.md file has parseable YAML frontmatter
    containing a `name` key.
  - Every skill name listed in an agent's `skills:` frontmatter list
    corresponds to an existing directory under .claude/skills/.
  - No skill listed in an agent's `skills:` preload list has
    `disable-model-invocation: true` in its own SKILL.md. Claude Code
    can't preload a skill that isn't model-invocable — it silently skips
    it and logs a warning to the debug log instead of failing loudly, so
    this is exactly the kind of mistake that needs a guardrail rather
    than relying on someone reading the docs closely. See
    docs/skills-and-agents.md.
  - .claude/settings.json parses as valid JSON.

Exits non-zero with a clear, file-identified error message on any violation.
Requires PyYAML (`pip install pyyaml`) — the CI step installs it inline.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

try:
    import yaml
except ImportError:
    print("error: PyYAML is required — pip install pyyaml", file=sys.stderr)
    sys.exit(2)

REPO_ROOT = Path(__file__).resolve().parent.parent
AGENTS_DIR = REPO_ROOT / ".claude" / "agents"
SKILLS_DIR = REPO_ROOT / ".claude" / "skills"
SETTINGS_FILE = REPO_ROOT / ".claude" / "settings.json"


def parse_frontmatter(path: Path) -> dict:
    """Extract and parse the leading `---`-delimited YAML block of a file.

    Raises ValueError with a message identifying the file on any failure.
    """
    text = path.read_text(encoding="utf-8")
    lines = text.splitlines()

    if not lines or lines[0].strip() != "---":
        raise ValueError(f"{path}: does not start with a '---' frontmatter delimiter")

    end_idx = None
    for i, line in enumerate(lines[1:], start=1):
        if line.strip() == "---":
            end_idx = i
            break

    if end_idx is None:
        raise ValueError(f"{path}: frontmatter block is not closed with a second '---'")

    block = "\n".join(lines[1:end_idx])
    try:
        data = yaml.safe_load(block)
    except yaml.YAMLError as exc:
        raise ValueError(f"{path}: frontmatter is not valid YAML — {exc}") from exc

    if not isinstance(data, dict):
        raise ValueError(f"{path}: frontmatter did not parse to a mapping")

    return data


def main() -> int:
    errors: list[str] = []

    # --- skills/*/SKILL.md ---------------------------------------------
    # Parsed before agents/*.md so the agent loop below can cross-check
    # each preloaded skill's disable-model-invocation flag.
    skill_files = sorted(SKILLS_DIR.glob("*/SKILL.md"))
    if not skill_files:
        errors.append(f"{SKILLS_DIR}: no SKILL.md files found")

    skill_data: dict[str, dict] = {}  # skill directory name -> frontmatter
    for skill_path in skill_files:
        skill_dir_name = skill_path.parent.name
        try:
            data = parse_frontmatter(skill_path)
        except ValueError as exc:
            errors.append(str(exc))
            continue

        if "name" not in data:
            errors.append(f"{skill_path}: frontmatter is missing required 'name' key")

        skill_data[skill_dir_name] = data

    # --- agents/*.md ---------------------------------------------------
    # COWORK-PROMPTS.md is copy-paste prompt material, not an agent definition
    # (no frontmatter expected) — exclude it from this check.
    agent_files = sorted(
        p for p in AGENTS_DIR.glob("*.md") if p.name != "COWORK-PROMPTS.md"
    )
    if not agent_files:
        errors.append(f"{AGENTS_DIR}: no agent .md files found")

    for agent_path in agent_files:
        try:
            data = parse_frontmatter(agent_path)
        except ValueError as exc:
            errors.append(str(exc))
            continue

        if "name" not in data:
            errors.append(f"{agent_path}: frontmatter is missing required 'name' key")

        skills = data.get("skills")
        if skills is None:
            continue
        if not isinstance(skills, list):
            errors.append(
                f"{agent_path}: 'skills' frontmatter field must be a list, got {type(skills).__name__}"
            )
            continue

        for skill_name in skills:
            if not isinstance(skill_name, str) or not (SKILLS_DIR / skill_name).is_dir():
                errors.append(
                    f"{agent_path}: skills entry {skill_name!r} does not match a directory "
                    f"under {SKILLS_DIR.relative_to(REPO_ROOT)}/"
                )
                continue

            preloaded = skill_data.get(skill_name)
            if preloaded is not None and preloaded.get("disable-model-invocation") is True:
                errors.append(
                    f"{agent_path}: preloads skill {skill_name!r} via 'skills:', but "
                    f".claude/skills/{skill_name}/SKILL.md sets "
                    f"'disable-model-invocation: true' — Claude Code cannot preload a "
                    f"skill that isn't model-invocable; it silently skips it and logs "
                    f"a debug warning instead. Remove disable-model-invocation from the "
                    f"skill, or drop it from this agent's skills: list."
                )

    # --- settings.json -----------------------------------------------------
    if not SETTINGS_FILE.is_file():
        errors.append(f"{SETTINGS_FILE}: file not found")
    else:
        try:
            json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            errors.append(f"{SETTINGS_FILE}: invalid JSON — {exc}")

    if errors:
        print("Frontmatter/settings validation FAILED:\n", file=sys.stderr)
        for err in errors:
            print(f"  - {err}", file=sys.stderr)
        print(f"\n{len(errors)} violation(s) found.", file=sys.stderr)
        return 1

    print(
        f"OK — {len(agent_files)} agent(s), {len(skill_files)} skill(s), "
        f"settings.json all valid."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
