#!/usr/bin/env python3
"""Project-neutral Claude Code policy hooks.

The hook reads Claude Code's JSON payload from stdin. Denials are returned as
structured PreToolUse decisions; malformed input fails closed with exit 2.
Project-specific policy can be added by extending the constants below.
"""

from __future__ import annotations

import json
import os
import re
import shlex
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

PROTECTED_NAMES = {
    ".env",
    ".env.local",
    ".env.production",
    "id_rsa",
    "id_ed25519",
}

HEREDOC_START = re.compile(r"<<-?\s*(['\"]?)([A-Za-z_][A-Za-z0-9_]*)\1")


def read_payload() -> dict[str, Any]:
    try:
        payload = json.load(sys.stdin)
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        print(f"invalid hook input: {exc}", file=sys.stderr)
        raise SystemExit(2) from exc
    if not isinstance(payload, dict):
        print("invalid hook input: expected a JSON object", file=sys.stderr)
        raise SystemExit(2)
    return payload


def write_audit(payload: dict[str, Any], reason: str) -> None:
    destination = os.environ.get("CLAUDE_GUARDRAIL_AUDIT_LOG")
    if not destination:
        return
    record = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "event": "PreToolUse",
        "decision": "deny",
        "tool_name": str(payload.get("tool_name", "")),
        "reason": reason,
    }
    try:
        path = Path(destination).expanduser()
        if not path.is_absolute():
            print("guardrail audit write failed: destination must be an absolute path", file=sys.stderr)
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record, sort_keys=True) + "\n")
    except OSError as exc:
        print(f"guardrail audit write failed: {exc}", file=sys.stderr)


def deny(reason: str, payload: dict[str, Any]) -> None:
    write_audit(payload, reason)
    print(
        json.dumps(
            {
                "hookSpecificOutput": {
                    "hookEventName": "PreToolUse",
                    "permissionDecision": "deny",
                    "permissionDecisionReason": reason,
                }
            }
        )
    )


def protected_path(value: str) -> bool:
    path = Path(value)
    if any(part in PROTECTED_NAMES or part.startswith(".env.") for part in path.parts[:-1]):
        return True
    if path.name.endswith((".example", ".sample", ".template")):
        return False
    return path.name in PROTECTED_NAMES or path.name.startswith(".env.")


def shell_segments(command: str) -> list[list[str]]:
    """Tokenize executable shell lines while excluding comments/heredoc data."""
    segments: list[list[str]] = []
    heredoc_delimiter: str | None = None
    for line in command.splitlines():
        if heredoc_delimiter is not None:
            if line.strip() == heredoc_delimiter:
                heredoc_delimiter = None
            continue

        marker = HEREDOC_START.search(line)
        if marker:
            heredoc_delimiter = marker.group(2)

        try:
            lexer = shlex.shlex(line, posix=True, punctuation_chars=";&|<>")
            lexer.whitespace_split = True
            lexer.commenters = "#"
            tokens = list(lexer)
        except ValueError:
            # Claude Code still receives the shell's own parse error. Do not turn
            # malformed quoting into a policy bypass or an unrelated denial.
            continue

        current: list[str] = []
        for token in tokens:
            if token in {";", "&&", "||", "&", "|"}:
                if current:
                    segments.append(current)
                    current = []
            else:
                current.append(token)
        if current:
            segments.append(current)
    return segments


def command_denial_reason(command: str) -> str | None:
    for tokens in shell_segments(command):
        lowered = [
            "git" if "/" in token and Path(token).name.lower() == "git" else token.lower()
            for token in tokens
        ]
        for index, token in enumerate(lowered):
            tail = lowered[index + 1 :]
            if token == "git" and "push" in tail:
                force_refspec = any(item.startswith("+") and len(item) > 1 for item in tail)
                long_force = any(
                    item in {"--force", "--force-with-lease"}
                    or item.startswith("--force=")
                    or item.startswith("--force-with-lease=")
                    for item in tail
                )
                short_flags = "".join(
                    item[1:] for item in tail if item.startswith("-") and not item.startswith("--")
                ).lower()
                if long_force or "f" in short_flags or force_refspec:
                    return "force-push is forbidden; open a new commit instead"
            if token == "git" and "reset" in tail and "--hard" in tail:
                return "destructive git reset is forbidden; preserve the working tree"
            if token == "git" and "clean" in tail:
                short_flags = "".join(
                    item[1:] for item in tail if item.startswith("-") and not item.startswith("--")
                )
                if "--force" in tail or "f" in short_flags.lower():
                    return "destructive git clean is forbidden; remove only reviewed paths"
            if token == "rm":
                short_flags = "".join(
                    item[1:] for item in tail if item.startswith("-") and not item.startswith("--")
                ).lower()
                forced = "--force" in tail or "f" in short_flags
                recursive = "--recursive" in tail or "r" in short_flags
                if forced and recursive:
                    return "recursive forced deletion is forbidden; remove reviewed paths explicitly"
    return None


def protected_bash_write(command: str) -> bool:
    mutating_commands = {"cp", "dd", "install", "mv", "sed", "tee", "touch", "truncate"}
    for tokens in shell_segments(command):
        lowered = [token.lower() for token in tokens]
        for index, token in enumerate(tokens[:-1]):
            if token in {">", ">>", ">|"} and protected_path(tokens[index + 1]):
                return True
        if not any(protected_path(token) for token in tokens):
            continue
        commands = {Path(token).name.lower() for token in lowered}
        if commands & mutating_commands:
            if "sed" not in commands or any(
                option == "--in-place" or option.startswith("-i") for option in lowered
            ):
                return True
    return False


def pre_tool_use(payload: dict[str, Any]) -> int:
    tool_name = payload.get("tool_name")
    tool_input = payload.get("tool_input")
    if not isinstance(tool_name, str) or not tool_name or not isinstance(tool_input, dict):
        deny("invalid hook input: tool_name and tool_input are required", payload)
        return 0

    if tool_name in {"Bash", "Shell", "Terminal"}:
        command = str(tool_input.get("command", ""))
        reason = command_denial_reason(command)
        if reason:
            deny(reason, payload)
            return 0
        if protected_bash_write(command):
            deny("protected path cannot be modified by an agent", payload)
            return 0

    if tool_name in {"Write", "Edit", "MultiEdit", "NotebookEdit"}:
        candidate = (
            tool_input.get("file_path")
            or tool_input.get("notebook_path")
            or tool_input.get("path")
            or ""
        )
        if candidate and protected_path(str(candidate)):
            deny("protected path cannot be modified by an agent", payload)
            return 0

    return 0


def post_tool_use(payload: dict[str, Any]) -> int:
    """Run focused syntax checks after edits; CI remains authoritative."""
    tool_name = str(payload.get("tool_name", ""))
    tool_input = payload.get("tool_input") or {}
    if tool_name not in {"Write", "Edit", "MultiEdit"} or not isinstance(tool_input, dict):
        return 0
    raw_path = tool_input.get("file_path") or tool_input.get("path")
    if not raw_path:
        return 0
    path = Path(str(raw_path))
    if not path.is_absolute():
        path = Path(os.environ.get("CLAUDE_PROJECT_DIR", os.getcwd())) / path
    if not path.is_file():
        return 0

    if path.suffix == ".py":
        try:
            source = path.read_text(encoding="utf-8")
            compile(source, str(path), "exec")
        except (OSError, UnicodeDecodeError, SyntaxError) as exc:
            print(f"focused validation failed for {path}: {exc}", file=sys.stderr)
            return 2
    elif path.suffix == ".json":
        try:
            json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            print(f"focused validation failed for {path}: {exc}", file=sys.stderr)
            return 2
    return 0


def session_start(payload: dict[str, Any]) -> int:
    cwd = Path(str(payload.get("cwd") or os.getcwd()))
    project_root = next(
        (candidate for candidate in (cwd, *cwd.parents) if (candidate / ".git").exists()),
        None,
    )
    diagnostics = ["Guardrail diagnostics:"]
    diagnostics.append(f"- project directory: {cwd}")
    diagnostics.append(f"- git repository: {'yes' if project_root else 'no'}")
    diagnostics.append(
        f"- task-pool protocol: {'present' if project_root and (project_root / 'docs' / 'agent-task-pool.md').is_file() else 'not found'}"
    )
    print(
        json.dumps(
            {
                "hookSpecificOutput": {
                    "hookEventName": "SessionStart",
                    "additionalContext": "\n".join(diagnostics),
                }
            }
        )
    )
    return 0


def main() -> int:
    if len(sys.argv) != 2:
        print("usage: hook-policy.py {pre-tool-use|post-tool-use|session-start}", file=sys.stderr)
        return 2
    event = sys.argv[1]
    payload = read_payload()
    if event == "pre-tool-use":
        return pre_tool_use(payload)
    if event == "post-tool-use":
        return post_tool_use(payload)
    if event == "session-start":
        return session_start(payload)
    print(f"unsupported hook event: {event}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
