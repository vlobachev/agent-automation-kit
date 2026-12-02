#!/usr/bin/env python3
"""Tests for the agent version lock (scripts/sync_agent_config.py)."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
import sync_agent_config as sac  # noqa: E402

AGENT = """---
name: coder
version: 1
description: Implements scoped changes.
model: model-mid
effort: medium
skills:
  - tdd
---

# Coder

Write code.
"""


class LockTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / ".claude" / "agents").mkdir(parents=True)
        (self.root / ".claude" / "skills" / "tdd").mkdir(parents=True)
        (self.root / ".claude" / "skills" / "tdd" / "SKILL.md").write_text("red green refactor\n")
        self.agent = self.root / ".claude" / "agents" / "coder.md"
        self.agent.write_text(AGENT)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def run_cli(self, *args: str) -> int:
        return sac.main(["--root", str(self.root), *args])

    def lock(self) -> dict:
        return json.loads(sac.lock_path(self.root).read_text())["agents"]

    def test_write_creates_lock_with_schema(self) -> None:
        self.assertEqual(self.run_cli("--write"), 0)
        data = json.loads(sac.lock_path(self.root).read_text())
        self.assertEqual(data["schema"], 1)
        coder = data["agents"]["coder"]
        self.assertEqual((coder["version"], coder["model"], coder["effort"]), (1, "model-mid", "medium"))
        self.assertEqual(coder["skills"], ["tdd"])
        self.assertEqual(coder["history"]["1"], coder["digest"])
        self.assertIn("orchestrator", data["agents"])

    def test_check_passes_after_write_and_fails_without_lock(self) -> None:
        self.assertEqual(self.run_cli("--check"), 1)
        self.run_cli("--write")
        self.assertEqual(self.run_cli("--check"), 0)

    def test_prompt_change_without_bump_is_drift(self) -> None:
        self.run_cli("--write")
        self.agent.write_text(AGENT + "\nExtra rule.\n")
        self.assertEqual(self.run_cli("--check"), 1)
        self.assertEqual(self.run_cli("--write"), 1)  # refuses to bless unbumped drift

    def test_skill_change_without_bump_is_drift(self) -> None:
        self.run_cli("--write")
        (self.root / ".claude" / "skills" / "tdd" / "SKILL.md").write_text("changed\n")
        self.assertEqual(self.run_cli("--check"), 1)

    def test_bump_increments_and_keeps_history(self) -> None:
        self.run_cli("--write")
        first = self.lock()["coder"]["digest"]
        self.agent.write_text(AGENT + "\nExtra rule.\n")
        self.assertEqual(self.run_cli("--bump", "coder"), 0)
        coder = self.lock()["coder"]
        self.assertEqual(coder["version"], 2)
        self.assertIn("version: 2\n", self.agent.read_text())
        self.assertEqual(coder["history"]["1"], first)
        self.assertEqual(coder["history"]["2"], coder["digest"])
        self.assertNotEqual(first, coder["digest"])
        self.assertEqual(self.run_cli("--check"), 0)

    def test_version_line_alone_does_not_change_digest(self) -> None:
        self.run_cli("--write")
        before = self.lock()["coder"]["digest"]
        self.run_cli("--bump", "coder")
        self.assertEqual(self.lock()["coder"]["digest"], before)

    def test_version_going_down_is_rejected(self) -> None:
        self.run_cli("--write")
        self.run_cli("--bump", "coder")
        self.agent.write_text(AGENT)
        self.assertEqual(self.run_cli("--check"), 1)

    def test_bump_unknown_agent_fails(self) -> None:
        self.assertEqual(self.run_cli("--bump", "ghost"), 1)

    def test_bump_orchestrator(self) -> None:
        self.run_cli("--write")
        self.assertEqual(self.run_cli("--bump", "orchestrator"), 0)
        self.assertEqual(self.lock()["orchestrator"]["version"], 2)

    def test_invalid_frontmatter_is_an_error(self) -> None:
        self.agent.write_text(AGENT.replace("effort: medium", "effort: wild"))
        self.assertEqual(self.run_cli("--write"), 1)


if __name__ == "__main__":
    unittest.main()
