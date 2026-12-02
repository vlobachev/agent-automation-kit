#!/usr/bin/env python3
"""Tests for provenance stamps (scripts/agent_stamp.py)."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import agent_stamp as stamp  # noqa: E402

AGENTS = {
    "coder": {"version": 3, "model": "model-mid", "skills": ["tdd"], "history": {"1": "a", "2": "b", "3": "c"}},
    "reviewer": {"version": 1, "model": "model-top", "skills": [], "history": {"1": "d"}},
}


class StampTests(unittest.TestCase):
    def test_stamp_line(self) -> None:
        self.assertEqual(stamp.stamp(AGENTS, "coder"), "Built by: coder@3 · model-mid · tdd")
        self.assertEqual(stamp.stamp(AGENTS, "reviewer"), "Built by: reviewer@1 · model-top · none")

    def test_stamp_model_override(self) -> None:
        self.assertIn("· other-model ·", stamp.stamp(AGENTS, "coder", "other-model"))

    def test_unknown_agent(self) -> None:
        with self.assertRaises(ValueError):
            stamp.stamp(AGENTS, "ghost")

    def test_parse_accepts_short_and_full_lines(self) -> None:
        body = "Summary\n\nBuilt by: coder@3\nBuilt by: reviewer@1 · model-top · none\n"
        self.assertEqual(stamp.built_by_lines(body), [("coder", 3), ("reviewer", 1)])

    def test_verify_accepts_current_and_past(self) -> None:
        self.assertIsNone(stamp.verify_body("Built by: coder@3", [AGENTS]))
        self.assertIsNone(stamp.verify_body("Built by: coder@2", [AGENTS]))

    def test_verify_refuses_future_unknown_and_missing(self) -> None:
        self.assertIsNotNone(stamp.verify_body("Built by: coder@4", [AGENTS]))
        self.assertIsNotNone(stamp.verify_body("Built by: ghost@1", [AGENTS]))
        self.assertIsNotNone(stamp.verify_body("no stamp here", [AGENTS]))

    def test_verify_accepts_version_known_in_either_lock(self) -> None:
        head = {"coder": {"version": 4, "history": {"4": "x"}}}
        self.assertIsNone(stamp.verify_body("Built by: coder@4", [AGENTS, head]))

    def test_cli_prints_stamp(self) -> None:
        import json
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            lock = Path(tmp) / "lock.json"
            lock.write_text(json.dumps({"schema": 1, "agents": AGENTS}))
            self.assertEqual(stamp.main(["coder", "--lock", str(lock)]), 0)
            self.assertEqual(stamp.main(["ghost", "--lock", str(lock)]), 1)


if __name__ == "__main__":
    unittest.main()
