#!/usr/bin/env python3
"""Static and behavioral tests for scripts/safe-merge.sh (fake `gh` on PATH)."""

from __future__ import annotations

import os
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "safe-merge.sh"
HEAD = "a" * 40
BASE = "b" * 40

# Dispatches on the gh subcommand; output of each call comes from env vars set per test.
FAKE_GH = r"""#!/usr/bin/env bash
echo "gh $*" >> "$GH_LOG"
case "$1 $2" in
  "repo view") echo "acme/example-app" ;;
  "pr view")
    if [[ "$*" == *"--json body"* ]]; then printf '%s\n' "${PR_BODY:-}"
    else printf '%s\t%s\t%s\t%s\t%s\n' "$HEAD_SHA" main "${PR_STATE:-OPEN}" CLEAN MERGEABLE; fi ;;
  "pr checks") printf '%b' "$CHECKS" ;;
  "pr merge") ;;
  "pr update-branch") ;;
  "api --paginate") echo "${PROTECTION-required_status_checks}" ;;
  *)
    case "$*" in
      *git/ref/heads*) echo "$BASE_SHA" ;;
      *compare*) echo ahead ;;
      *) ;;
    esac ;;
esac
exit 0
"""


class SafeMergeStatic(unittest.TestCase):
    text = SCRIPT.read_text()

    def test_no_force_or_bypass(self) -> None:
        self.assertNotIn("--force", self.text.replace("no force or bypass flag", ""))
        self.assertNotRegex(self.text, r"--admin")

    def test_pins_head_commit(self) -> None:
        self.assertIn("--match-head-commit", self.text)

    def test_reads_config(self) -> None:
        for key in ("REQUIRED_CHECKS", "MERGE_METHOD", "PROVENANCE_GATE", "DEFAULT_BRANCH", "POLL_SECONDS", "MAX_POLLS"):
            self.assertRegex(self.text, rf'kit_cfg {key}\b')

    def test_fail_closed_shell_options(self) -> None:
        self.assertIn("set -euo pipefail", self.text)

    def test_no_hardcoded_repo_or_home_paths(self) -> None:
        self.assertIsNone(re.search(r"/Users/|/home/", self.text))


class SafeMergeBehavior(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        bin_dir = self.dir / "bin"
        bin_dir.mkdir()
        gh = bin_dir / "gh"
        gh.write_text(FAKE_GH)
        gh.chmod(0o755)
        self.log = self.dir / "gh.log"
        self.log.write_text("")
        self.config = self.dir / "config.env"
        self.config.write_text("REQUIRED_CHECKS=verify,lint\nPOLL_SECONDS=0\nMAX_POLLS=1\nMERGE_METHOD=squash\n")
        self.env = {
            **os.environ,
            "PATH": f"{bin_dir}:{os.environ['PATH']}",
            "GH_LOG": str(self.log),
            "KIT_CONFIG": str(self.config),
            "HEAD_SHA": HEAD,
            "BASE_SHA": BASE,
            "CHECKS": "verify\tpass\tci\nlint\tpass\tci\n",
        }

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def run_merge(self, *args: str, **env: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["bash", str(SCRIPT), "7", *args], cwd=self.dir, env={**self.env, **env},
            capture_output=True, text=True, timeout=60, check=False,
        )

    def merged(self) -> bool:
        return "gh pr merge" in self.log.read_text()

    def test_all_pass_merges_with_head_pin(self) -> None:
        result = self.run_merge()
        self.assertEqual(result.returncode, 0, result.stderr)
        merge_lines = [ln for ln in self.log.read_text().splitlines() if ln.startswith("gh pr merge")]
        self.assertEqual(len(merge_lines), 1)
        self.assertIn(f"--match-head-commit {HEAD}", merge_lines[0])
        self.assertIn("--squash", merge_lines[0])

    def test_non_open_pr_refused(self) -> None:
        result = self.run_merge(PR_STATE="MERGED")
        self.assertEqual(result.returncode, 1)
        self.assertIn("not an open PR", result.stderr)
        self.assertFalse(self.merged())

    def test_duplicate_check_name_refused(self) -> None:
        result = self.run_merge(CHECKS="verify\tpass\tci\nverify\tpass\tci\nlint\tpass\tci\n")
        self.assertEqual(result.returncode, 1)
        self.assertIn("exactly once", result.stderr)
        self.assertFalse(self.merged())

    def test_missing_required_check_refused(self) -> None:
        result = self.run_merge(CHECKS="verify\tpass\tci\n")
        self.assertEqual(result.returncode, 1)
        self.assertFalse(self.merged())

    def test_failing_check_stops_immediately(self) -> None:
        result = self.run_merge(CHECKS="verify\tfail\tci\nlint\tpending\tci\n")
        self.assertEqual(result.returncode, 1)
        self.assertIn("failing", result.stderr)
        self.assertFalse(self.merged())

    def test_pending_checks_refused_after_polls(self) -> None:
        result = self.run_merge(CHECKS="verify\tpass\tci\nlint\tpending\tci\n")
        self.assertEqual(result.returncode, 1)
        self.assertFalse(self.merged())

    def test_missing_branch_protection_refused_with_hint(self) -> None:
        result = self.run_merge(PROTECTION="")
        self.assertEqual(result.returncode, 1)
        self.assertIn("gh api -X PATCH repos/acme/example-app/branches/main/protection/required_status_checks -F strict=true", result.stderr)
        self.assertFalse(self.merged())

    def test_force_flag_is_rejected(self) -> None:
        result = self.run_merge("--force")
        self.assertEqual(result.returncode, 2)
        self.assertFalse(self.merged())

    def test_dry_run_does_not_merge(self) -> None:
        result = self.run_merge("--dry-run")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("would run: gh pr merge", result.stdout)
        self.assertFalse(self.merged())

    def test_provenance_gate_refuses_missing_stamp(self) -> None:
        self.config.write_text(self.config.read_text() + "PROVENANCE_GATE=yes\n")
        result = self.run_merge(PR_BODY="no stamp")
        self.assertEqual(result.returncode, 1)
        self.assertIn("provenance", result.stderr)
        self.assertFalse(self.merged())


if __name__ == "__main__":
    unittest.main()
