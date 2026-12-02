#!/usr/bin/env python3
"""Behavior tests for the project-neutral Claude Code guardrail hook."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HOOK = ROOT / "scripts" / "hook-policy.py"
# In the kit source tree these files are still `.tmpl`; the tests that read the
# rendered files only mean something inside an installed project.
RENDERED = (ROOT / ".claude" / "settings.json").is_file() and (
    ROOT / "docs" / "agent-task-pool.md"
).is_file()
needs_rendered = unittest.skipUnless(RENDERED, "needs a rendered project, not the kit source tree")


def run_hook(
    event: str, payload: dict, *, env: dict[str, str] | None = None
) -> subprocess.CompletedProcess[str]:
    process_env = os.environ.copy()
    if env:
        process_env.update(env)
    return subprocess.run(
        [sys.executable, str(HOOK), event],
        input=json.dumps(payload),
        text=True,
        capture_output=True,
        cwd=ROOT,
        env=process_env,
        check=False,
    )


class PreToolUsePolicyTests(unittest.TestCase):
    def assert_denied(self, payload: dict, reason_fragment: str) -> None:
        result = run_hook("pre-tool-use", payload)
        self.assertEqual(result.returncode, 0, result.stderr)
        response = json.loads(result.stdout)
        output = response["hookSpecificOutput"]
        self.assertEqual(output["hookEventName"], "PreToolUse")
        self.assertEqual(output["permissionDecision"], "deny")
        self.assertIn(reason_fragment, output["permissionDecisionReason"])

    def test_denies_force_push(self) -> None:
        self.assert_denied(
            {"tool_name": "Bash", "tool_input": {"command": "git push --force origin main"}},
            "force-push",
        )

    def test_denies_force_push_with_absolute_git_path(self) -> None:
        self.assert_denied(
            {"tool_name": "Bash", "tool_input": {"command": "/usr/bin/git push --force origin main"}},
            "force-push",
        )

    def test_denies_force_push_with_combined_short_flags(self) -> None:
        self.assert_denied(
            {"tool_name": "Bash", "tool_input": {"command": "git push -uf origin main"}},
            "force-push",
        )

    def test_denies_force_push_with_equals_long_flags(self) -> None:
        for command in (
            "git push --force=true origin main",
            "git push --force-with-lease=refs/heads/main:refs/heads/main origin",
        ):
            with self.subTest(command=command):
                self.assert_denied(
                    {"tool_name": "Bash", "tool_input": {"command": command}},
                    "force-push",
                )

    def test_denies_force_push_refspec(self) -> None:
        self.assert_denied(
            {"tool_name": "Bash", "tool_input": {"command": "git push origin +main"}},
            "force-push",
        )

    def test_denies_dangerous_command_after_compact_separator(self) -> None:
        self.assert_denied(
            {"tool_name": "Bash", "tool_input": {"command": "pwd&&git -C repo reset --hard"}},
            "destructive git reset",
        )

    def test_denies_bash_redirection_to_protected_path(self) -> None:
        self.assert_denied(
            {"tool_name": "Bash", "tool_input": {"command": "printf x > .env"}},
            "protected path",
        )

    def test_denies_in_place_edit_of_protected_path(self) -> None:
        self.assert_denied(
            {"tool_name": "Bash", "tool_input": {"command": "sed -i s/x/y/ .env.local"}},
            "protected path",
        )

    def test_denies_notebook_edit_for_protected_path(self) -> None:
        self.assert_denied(
            {"tool_name": "NotebookEdit", "tool_input": {"notebook_path": ".env"}},
            "protected path",
        )

    def test_structurally_invalid_payload_fails_closed(self) -> None:
        self.assert_denied({"tool_input": {}}, "invalid hook input")

    def test_allows_git_clean_dry_run(self) -> None:
        result = run_hook(
            "pre-tool-use",
            {"tool_name": "Bash", "tool_input": {"command": "git clean --dry-run file.txt"}},
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "")

    def test_denies_destructive_git_reset(self) -> None:
        self.assert_denied(
            {"tool_name": "Bash", "tool_input": {"command": "git reset --hard HEAD~1"}},
            "destructive git reset",
        )

    def test_denies_writes_to_protected_paths(self) -> None:
        self.assert_denied(
            {"tool_name": "Write", "tool_input": {"file_path": ".env", "content": "x=y"}},
            "protected path",
        )

    def test_denies_recursive_forced_rm_with_split_flags(self) -> None:
        self.assert_denied(
            {"tool_name": "Bash", "tool_input": {"command": "rm -r -f build"}},
            "recursive forced deletion",
        )

    def test_denies_recursive_forced_rm_with_long_flags(self) -> None:
        self.assert_denied(
            {
                "tool_name": "Bash",
                "tool_input": {"command": "rm --recursive --force build"},
            },
            "recursive forced deletion",
        )

    def test_denies_forced_git_clean_with_split_flags(self) -> None:
        self.assert_denied(
            {"tool_name": "Bash", "tool_input": {"command": "git clean -d -f"}},
            "destructive git clean",
        )

    def test_allows_denied_phrase_inside_heredoc_data(self) -> None:
        command = "cat <<'EOF'\ngit reset --hard is forbidden\nEOF"
        result = run_hook(
            "pre-tool-use",
            {"tool_name": "Bash", "tool_input": {"command": command}},
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "")

    def test_allows_placeholder_env_example(self) -> None:
        result = run_hook(
            "pre-tool-use",
            {
                "tool_name": "Write",
                "tool_input": {"file_path": ".env.example", "content": "TOKEN=[REDACTED]"},
            },
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "")

    def test_allows_normal_test_command(self) -> None:
        result = run_hook(
            "pre-tool-use",
            {"tool_name": "Bash", "tool_input": {"command": "python3 -m unittest discover -s tests"}},
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "")

    def test_denial_writes_structured_audit_when_configured(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            audit_path = Path(temp_dir) / "guardrail.jsonl"
            result = run_hook(
                "pre-tool-use",
                {"tool_name": "Bash", "tool_input": {"command": "git reset --hard HEAD"}},
                env={"CLAUDE_GUARDRAIL_AUDIT_LOG": str(audit_path)},
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            record = json.loads(audit_path.read_text(encoding="utf-8"))
        self.assertEqual(record["event"], "PreToolUse")
        self.assertEqual(record["decision"], "deny")
        self.assertEqual(record["tool_name"], "Bash")
        self.assertNotIn("command", record)

    def test_relative_audit_path_is_rejected(self) -> None:
        relative = "relative-guardrail-audit.jsonl"
        path = ROOT / relative
        path.unlink(missing_ok=True)
        result = run_hook(
            "pre-tool-use",
            {"tool_name": "Bash", "tool_input": {"command": "git reset --hard HEAD"}},
            env={"CLAUDE_GUARDRAIL_AUDIT_LOG": relative},
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(path.exists())
        self.assertIn("absolute path", result.stderr)

    def test_invalid_json_fails_closed(self) -> None:
        result = subprocess.run(
            [sys.executable, str(HOOK), "pre-tool-use"],
            input="not-json",
            text=True,
            capture_output=True,
            cwd=ROOT,
            check=False,
        )
        self.assertEqual(result.returncode, 2)
        self.assertIn("invalid hook input", result.stderr)


class PostToolUseValidationTests(unittest.TestCase):
    def test_rejects_invalid_json_after_edit(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "broken.json"
            path.write_text("{broken", encoding="utf-8")
            result = run_hook(
                "post-tool-use",
                {"tool_name": "Write", "tool_input": {"file_path": str(path)}},
            )
        self.assertEqual(result.returncode, 2)
        self.assertIn("focused validation failed", result.stderr)

    def test_rejects_invalid_python_after_edit(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "broken.py"
            path.write_text("def broken(:\n", encoding="utf-8")
            result = run_hook(
                "post-tool-use",
                {"tool_name": "Edit", "tool_input": {"file_path": str(path)}},
            )
        self.assertEqual(result.returncode, 2)
        self.assertIn("focused validation failed", result.stderr)
    def test_valid_python_check_does_not_create_bytecode(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "valid.py"
            path.write_text("value = 1\n", encoding="utf-8")
            result = run_hook(
                "post-tool-use",
                {"tool_name": "Write", "tool_input": {"file_path": str(path)}},
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertFalse((Path(temp_dir) / "__pycache__").exists())

    def test_rejects_invalid_utf8_json_without_traceback(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "broken.json"
            path.write_bytes(b"\xff")
            result = run_hook(
                "post-tool-use",
                {"tool_name": "Write", "tool_input": {"file_path": str(path)}},
            )
        self.assertEqual(result.returncode, 2)
        self.assertIn("focused validation failed", result.stderr)
        self.assertNotIn("Traceback", result.stderr)


@needs_rendered
class SettingsContractTests(unittest.TestCase):
    def test_settings_wire_supported_guardrail_events_and_matchers(self) -> None:
        settings = json.loads((ROOT / ".claude" / "settings.json").read_text(encoding="utf-8"))
        hooks = settings["hooks"]
        self.assertIn("SessionStart", hooks)
        self.assertIn("PreToolUse", hooks)
        self.assertIn("PostToolUse", hooks)
        pre_matchers = {entry.get("matcher") for entry in hooks["PreToolUse"]}
        self.assertIn("Bash|Write|Edit|MultiEdit|NotebookEdit", pre_matchers)
        commands = [
            hook["command"]
            for entries in hooks.values()
            for entry in entries
            for hook in entry["hooks"]
            if "hook-policy.py" in hook.get("command", "")
        ]
        self.assertTrue(any("pre-tool-use" in command for command in commands))
        self.assertTrue(any("post-tool-use" in command for command in commands))
        self.assertTrue(any("session-start" in command for command in commands))


class SessionStartTests(unittest.TestCase):
    def test_reports_repository_diagnostics_without_blocking(self) -> None:
        result = run_hook("session-start", {"cwd": str(ROOT)})
        self.assertEqual(result.returncode, 0, result.stderr)
        response = json.loads(result.stdout)
        self.assertIn("hookSpecificOutput", response)
        self.assertEqual(
            response["hookSpecificOutput"]["hookEventName"], "SessionStart"
        )
        context = response["hookSpecificOutput"]["additionalContext"]
        self.assertIn("Guardrail diagnostics", context)
    @needs_rendered
    def test_finds_repository_root_from_subdirectory(self) -> None:
        result = run_hook("session-start", {"cwd": str(ROOT / "docs")})
        self.assertEqual(result.returncode, 0, result.stderr)
        context = json.loads(result.stdout)["hookSpecificOutput"]["additionalContext"]
        self.assertIn("git repository: yes", context)
        self.assertIn("task-pool protocol: present", context)


if __name__ == "__main__":
    unittest.main()
