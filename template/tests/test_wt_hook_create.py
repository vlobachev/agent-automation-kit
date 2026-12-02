#!/usr/bin/env python3
"""Tests for scripts/wt-hook-create.sh against a temp repo with a bare origin."""

from __future__ import annotations

import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

HOOK = Path(__file__).resolve().parents[1] / "scripts" / "wt-hook-create.sh"
GIT_ENV = {
    "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com",
    "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.com",
}


def git(cwd: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=cwd, env={**os.environ, **GIT_ENV}, check=True, capture_output=True)


class WtHookCreate(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name).resolve()
        origin = base / "origin.git"
        self.main = base / "main-checkout"
        git(base, "init", "--bare", "-b", "main", str(origin))
        git(base, "clone", str(origin), str(self.main))
        git(self.main, "checkout", "-b", "main")
        (self.main / "README.md").write_text("hi\n")
        git(self.main, "add", "README.md")
        git(self.main, "commit", "-m", "init")
        git(self.main, "push", "-u", "origin", "main")
        (self.main / ".env").write_text("X=1\n")
        (self.main / ".kit").mkdir()
        (self.main / ".kit" / "config.env").write_text("DEFAULT_BRANCH=main\nSHARED_LINKS=.env,not-there\n")

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def run_hook(self, payload: dict) -> subprocess.CompletedProcess[str]:
        env = {k: v for k, v in os.environ.items() if k != "KIT_CONFIG"}
        return subprocess.run(
            ["bash", str(HOOK)], input=json.dumps(payload), text=True, capture_output=True,
            cwd=self.main, env={**env, **GIT_ENV}, timeout=60, check=False,
        )

    def test_prints_exactly_the_worktree_path_and_links_shared(self) -> None:
        result = self.run_hook({"cwd": str(self.main), "name": "feat-x"})
        self.assertEqual(result.returncode, 0, result.stderr)
        expected = self.main / ".claude" / "worktrees" / "feat-x"
        self.assertEqual(result.stdout.splitlines(), [str(expected)])
        self.assertTrue((expected / "README.md").is_file())
        self.assertTrue((expected / ".env").is_symlink())
        self.assertFalse((expected / "not-there").exists())

    def test_idempotent(self) -> None:
        first = self.run_hook({"cwd": str(self.main), "name": "feat-y"})
        second = self.run_hook({"cwd": str(self.main), "name": "feat-y"})
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertEqual(first.stdout, second.stdout)
        self.assertEqual(len(second.stdout.splitlines()), 1)

    def test_derives_defaults_when_name_absent(self) -> None:
        result = self.run_hook({"cwd": str(self.main)})
        self.assertEqual(result.returncode, 0, result.stderr)
        lines = result.stdout.splitlines()
        self.assertEqual(len(lines), 1)
        self.assertTrue(Path(lines[0]).is_dir())
        self.assertIn("/.claude/worktrees/wt-", lines[0])

    def test_fails_without_cwd(self) -> None:
        result = self.run_hook({"name": "feat-z"})
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stdout, "")

    def test_rejects_path_traversal_name(self) -> None:
        result = self.run_hook({"cwd": str(self.main), "name": "../escape"})
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stdout, "")


if __name__ == "__main__":
    unittest.main()
