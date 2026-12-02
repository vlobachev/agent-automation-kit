import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

KIT = Path(__file__).resolve().parent.parent
ROOT = KIT.parent
sys.path.insert(0, str(KIT))
import render as R  # noqa: E402

MARK1 = "bastion-acme-01"
MARK2 = "zebra-marker-77"
CONFIG = {
    "PROJECT_NAME": "demo-app",
    "PACKS": "ci-tiers,adr,infra-skills",
    "ACCESS_GITHUB": "issues-pr-write",
    "INFRA_SYSTEMS": "%s|jump host|alias %s|%s" % (MARK1, MARK1, MARK2),
    "CRED_STORE": "dotenv-gitignored",
    "CRED_TOKEN_SCOPE": "broad",
    "CRED_STORE_NAME": "credtool-marker-11",
    "CRED_BOT_IDENTITY": "separate-bot",
    "MEMORY_BACKEND": "custom",
    "MEMORY_NOTE": "memnote-marker-22",
    "ACCESS_SECRETS": "env-vars",
    "ACCESS_SECRETS_NAME": "SECRETNAME_MARKER_33",
    "ACCESS_DEPLOY": "agent-command",
    "ACCESS_DEPLOY_CMD": "deploycmd-marker-44",
}
MARKERS = ["credtool-marker-11", "memnote-marker-22", "SECRETNAME_MARKER_33", "deploycmd-marker-44",
           "separate-bot", "broad"]


def run_install(target, config, *extra):
    cfg = Path(target).parent / ("cfg-%s.json" % abs(hash(json.dumps(config, sort_keys=True))))
    cfg.write_text(json.dumps(config))
    return subprocess.run(
        [sys.executable, str(KIT / "init.py"), "--target", str(target), "--config", str(cfg), "--yes", *extra],
        capture_output=True, text=True)


def tracked_files(target):
    out = []
    for dp, dn, fn in os.walk(str(target)):
        rel = os.path.relpath(dp, str(target))
        if rel == "private" or rel.startswith("private" + os.sep) or ".git" in rel.split(os.sep):
            continue
        for f in fn:
            p = os.path.join(rel, f) if rel != "." else f
            if p in (".claude/settings.local.json", ".kit/kit.config.json"):
                continue
            out.append(p)
    return out


class InstallE2E(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.target = Path(cls.tmp.name) / "proj"
        cls.proc = run_install(cls.target, CONFIG)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_exit_ok(self):
        self.assertEqual(self.proc.returncode, 0, self.proc.stderr + self.proc.stdout)

    def test_no_unrendered_markers(self):
        for rel in tracked_files(self.target):
            data = (self.target / rel).read_bytes()
            if b"\0" in data:
                continue
            if rel.endswith(".tmpl"):
                self.fail("tmpl suffix left: " + rel)
            text = data.decode("utf-8", "replace")
            if "{{" in text and rel.startswith((".kit/", "AGENTS", "CLAUDE")):
                self.fail("{{ left in " + rel)
        # rendered docs never keep a stray template tag
        for rel in tracked_files(self.target):
            if rel.endswith(".md") and rel.startswith(("docs/", "AGENTS")):
                t = (self.target / rel).read_text(encoding="utf-8", errors="replace")
                self.assertIsNone(re.search(r"\{\{#?/?(if|unless|else)", t), rel)

    def test_gitignore(self):
        gi = (self.target / ".gitignore").read_text()
        for line in ("private/", ".claude/settings.local.json", ".kit/secrets*", ".claude/worktrees/"):
            self.assertIn(line, gi.splitlines())

    def test_private_files_exist_and_hold_names_only(self):
        infra = (self.target / "private" / "infra.md").read_text()
        access = (self.target / "private" / "access.md").read_text()
        self.assertIn(MARK1, infra)
        self.assertIn("No secret values are stored here", access)
        self.assertIn("WARNING", access)  # broad token warning
        self.assertIn("Recommended credential setup", access)
        self.assertFalse((self.target / "private-templates").exists())

    def test_no_infra_answer_in_tracked_files(self):
        for rel in tracked_files(self.target):
            data = (self.target / rel).read_bytes()
            self.assertNotIn(MARK1.encode(), data, rel)
            self.assertNotIn(MARK2.encode(), data, rel)
        self.assertNotIn(MARK1, self.proc.stdout + self.proc.stderr)
        self.assertNotIn(MARK2, self.proc.stdout + self.proc.stderr)

    def test_answers_only_in_git_ignored_files(self):
        gi = (self.target / ".gitignore").read_text().splitlines()
        for ignored in ("private/", ".claude/settings.local.json", ".kit/kit.config.json"):
            self.assertIn(ignored, gi)
        for rel in tracked_files(self.target):  # excludes the ignored paths
            data = (self.target / rel).read_text(encoding="utf-8", errors="replace")
            for m in MARKERS[:4]:
                self.assertNotIn(m, data, "%s leaks %s" % (rel, m))
        cfg = (self.target / ".kit" / "kit.config.json").read_text()
        for key in ("ACCESS_", "CRED_", "MEMORY_NOTE", "INFRA_"):
            self.assertNotIn(key, cfg)

    def test_config_env_has_process_keys_only(self):
        env = (self.target / ".kit" / "config.env").read_text()
        keys = [ln.split("=", 1)[0] for ln in env.splitlines() if ln and not ln.startswith("#")]
        self.assertEqual(set(keys), {"REQUIRED_CHECKS", "MERGE_METHOD", "PROVENANCE_GATE", "DEFAULT_BRANCH",
                                     "SHARED_LINKS", "POLL_SECONDS", "MAX_POLLS", "WORKFLOW_NAME"})
        for bad in ("ACCESS_", "CRED_", "MEMORY_NOTE", "INFRA_"):
            self.assertNotIn(bad, env)

    def test_kit_config_and_env(self):
        cfg = json.loads((self.target / ".kit" / "kit.config.json").read_text())
        self.assertNotIn("INFRA_SYSTEMS", cfg)
        self.assertEqual(cfg["PROJECT_NAME"], "demo-app")
        env = (self.target / ".kit" / "config.env").read_text()
        for k in ("WORKFLOW_NAME", "REQUIRED_CHECKS", "MERGE_METHOD", "PROVENANCE_GATE",
                  "DEFAULT_BRANCH", "POLL_SECONDS", "MAX_POLLS", "SHARED_LINKS"):
            self.assertRegex(env, r"(?m)^%s=" % k)

    def test_settings_local_deny_by_default(self):
        s = json.loads((self.target / ".claude" / "settings.local.json").read_text())
        allow = " ".join(s["permissions"]["allow"])
        for word in ("ssh", "kubectl", "aws"):
            self.assertNotIn(word, allow)
        self.assertIn("deploycmd-marker-44", allow)  # granted in CONFIG
        with tempfile.TemporaryDirectory() as d:
            run_install(Path(d) / "p", {})
            dflt = (Path(d) / "p" / ".claude" / "settings.local.json").read_text()
            allow_dflt = " ".join(json.loads(dflt)["permissions"]["allow"])
            for word in ("ssh", "kubectl", "deploy", "aws"):
                self.assertNotIn(word, allow_dflt)
        self.assertIn("Bash(gh pr create:*)", s["permissions"]["allow"])
        self.assertNotIn("Bash(gh pr merge:*)", s["permissions"]["allow"])
        self.assertIn("Read(./.env)", s["permissions"]["deny"])

    def test_rerun_idempotent_and_keeps_existing(self):
        before = {r: (self.target / r).read_bytes() for r in tracked_files(self.target)}
        again = run_install(self.target, CONFIG)
        self.assertEqual(again.returncode, 0, again.stderr)
        self.assertIn("written 0", again.stdout)
        after = {r: (self.target / r).read_bytes() for r in tracked_files(self.target)}
        self.assertEqual(before, after)
        gi = (self.target / ".gitignore").read_text().splitlines()
        self.assertEqual(gi.count("private/"), 1)

    def test_changed_answers_need_overwrite(self):
        with tempfile.TemporaryDirectory() as d:
            t = Path(d) / "p"
            run_install(t, {"PROJECT_NAME": "one"})
            r = run_install(t, {"PROJECT_NAME": "two"})
            self.assertIn("kept existing", r.stdout)
            self.assertEqual(json.loads((t / ".kit" / "kit.config.json").read_text())["PROJECT_NAME"], "one")
            run_install(t, {"PROJECT_NAME": "two"}, "--overwrite")
            self.assertEqual(json.loads((t / ".kit" / "kit.config.json").read_text())["PROJECT_NAME"], "two")

    def test_granted_access_appears_in_settings_only(self):
        with tempfile.TemporaryDirectory() as d:
            t = Path(d) / "p"
            r = run_install(t, {"ACCESS_PROD_READ": "ssh-logs", "ACCESS_PROD_READ_NAME": "prodro-acme"})
            self.assertEqual(r.returncode, 0, r.stderr)
            s = (t / ".claude" / "settings.local.json").read_text()
            self.assertIn("ssh prodro-acme journalctl", s)
            for rel in tracked_files(t):
                self.assertNotIn(b"prodro-acme", (t / rel).read_bytes(), rel)

    def test_secret_in_config_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            r = run_install(Path(d) / "p", {"ACCESS_SECRETS": "env-vars",
                                            "ACCESS_SECRETS_NAME": "ghp_" + "a1B2" * 9})
            self.assertEqual(r.returncode, 1)
            self.assertIn("NAME", r.stderr)
            self.assertNotIn("a1B2", r.stderr)

    def test_dry_run_writes_nothing(self):
        with tempfile.TemporaryDirectory() as d:
            t = Path(d) / "p"
            r = run_install(t, {}, "--dry-run")
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertFalse(t.exists())

    def test_all_template_keys_are_known_questions(self):
        keys = {q["key"] for q in json.loads((KIT / "questions.json").read_text())}
        qs = json.loads((KIT / "questions.json").read_text())
        infra = {q["key"] for q in qs if q.get("infra")}
        self.assertTrue({"ACCESS_DEPLOY", "CRED_STORE", "MEMORY_NOTE"} <= infra)
        self.assertNotIn("MEMORY_BACKEND", infra)
        self.assertNotIn("REGISTRY_HOST", infra)
        derived = {"INFRA_TABLE", "ACCESS_MATRIX", "CRED_RECOMMENDATIONS"}
        for base in (ROOT / "template", *sorted((ROOT / "packs").glob("*/files"))):
            for p in base.rglob("*.tmpl"):
                if "private-templates" in p.parts:
                    allowed = keys | derived
                else:
                    allowed = keys - infra
                used = R.template_keys(p.read_text(encoding="utf-8"), str(p))
                self.assertFalse(used - allowed, "%s uses unknown keys %s" % (p, sorted(used - allowed)))

    def test_pack_json_valid(self):
        keys = {q["key"] for q in json.loads((KIT / "questions.json").read_text())}
        packs = sorted((ROOT / "packs").glob("*/pack.json"))
        self.assertEqual(len(packs), 8)
        for pj in packs:
            d = json.loads(pj.read_text())
            self.assertEqual(d["id"], pj.parent.name)
            self.assertTrue(set(d["asks"]) <= keys, pj)


if __name__ == "__main__":
    unittest.main()
