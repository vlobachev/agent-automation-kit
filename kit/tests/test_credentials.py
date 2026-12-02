import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import guard  # noqa: E402
import init as I  # noqa: E402
import policy  # noqa: E402

QUESTIONS = I.load_questions()


def base_answers(**over):
    a = {q["key"]: I.normalize(q, q["default"]) for q in QUESTIONS}
    a.update(over)
    return a


class Guard(unittest.TestCase):
    def test_detects_secret_shapes(self):
        samples = {
            "github-token": "ghp_" + "a1B2" * 9,
            "aws-access-key": "AKIA" + "A1B2C3D4E5F6G7H8",
            "slack-token": "xoxb-" + "1234567890-abcdef",
            "api-key": "sk-" + "abcdefghijklmnopqrstuvwxyz",
            "private-key": "-----BEGIN " + "RSA PRIVATE KEY-----",
            "secret-assignment": "password=" + "Zx9qLm3vTq8wRk2pAb",
        }
        for rule, text in samples.items():
            self.assertIn(rule, guard.secret_findings(text), rule)

    def test_names_are_fine(self):
        for ok in ("APP_API_TOKEN", "my-secrets-cli", "prod-readonly", "make deploy"):
            self.assertEqual(guard.secret_findings(ok), [], ok)

    def test_validate_rejects_and_message_has_no_value(self):
        q = next(x for x in QUESTIONS if x["key"] == "ACCESS_SECRETS_NAME")
        val = "ghp_" + "a1B2" * 9
        msg = I.validate(q, val)
        self.assertIn("NAME", msg)
        self.assertNotIn(val, msg)

    def test_interactive_reasks_after_secret(self):
        q = next(x for x in QUESTIONS if x["key"] == "CRED_STORE_NAME")
        answers = iter(["ghp_" + "a1B2" * 9, "my-secrets-cli"])
        shown = []
        got = I.ask(q, "", inp=lambda p: next(answers), out=shown.append)
        self.assertEqual(got, "my-secrets-cli")
        self.assertTrue(any("looks like a secret" in s for s in shown))

    def test_config_with_secret_is_hard_error(self):
        with self.assertRaises(I.InstallError):
            I.collect(QUESTIONS, {"ACCESS_SECRETS": "env-vars",
                                  "ACCESS_SECRETS_NAME": "token=" + "Zx9qLm3vTq8wRk2pAb"}, False, None)


class Policy(unittest.TestCase):
    def test_not_sure_recommends_dotenv_and_ci(self):
        text = policy.recommendations_text(base_answers(CRED_STORE="not-sure"))
        self.assertIn("dotenv", text)
        self.assertIn("CI secret store", text)
        self.assertIn("separate bot", text)

    def test_broad_and_all_warn(self):
        recs = policy.recommendations(base_answers(CRED_TOKEN_SCOPE="broad", CRED_AGENT_VISIBILITY="all"))
        warns = [t for lvl, t in recs if lvl == "WARN"]
        self.assertEqual(len(warns), 2)
        self.assertEqual(recs[0][0], "WARN")
        self.assertTrue(any("least-privilege" in t for t in warns))
        self.assertTrue(any("never" in t for t in warns))

    def test_recommendations_name_no_vendor(self):
        text = policy.recommendations_text(base_answers()).lower()
        for word in ("vault", "doppler", "1password", "aws", "github secrets"):
            self.assertNotIn(word, text)

    def test_settings_always_deny_secret_reads(self):
        for a in (base_answers(), base_answers(ACCESS_GITHUB="merge-release")):
            perm = policy.build_settings_local(a)["permissions"]
            for d in ("Read(./.env)", "Read(**/*.pem)", "Read(**/*secret*)", "Read(./.kit/secrets*)",
                      "Bash(printenv:*)", "Bash(env:*)"):
                self.assertIn(d, perm["deny"])
            self.assertTrue(perm["ask"])

    def test_no_secret_manager_allow_without_wrapper_and_name(self):
        for over in ({"CRED_INJECTION": "wrapper-command"},
                     {"CRED_STORE_NAME": "secretscli"},
                     {"CRED_INJECTION": "pre-exported-env", "CRED_STORE_NAME": "secretscli"}):
            allow = policy.build_settings_local(base_answers(**over))["permissions"]["allow"]
            self.assertFalse([x for x in allow if "secretscli" in x], over)
        allow = policy.build_settings_local(
            base_answers(CRED_INJECTION="wrapper-command", CRED_STORE_NAME="secretscli"))["permissions"]["allow"]
        self.assertIn("Bash(secretscli run:*)", allow)

    def test_rotation_forced_human_only(self):
        a = I.collect(QUESTIONS, {}, False, None)
        self.assertEqual(a["CRED_ROTATION"], "human-only")
        with self.assertRaises(I.InstallError):
            I.collect(QUESTIONS, {"CRED_ROTATION": "agent"}, False, None)

    def test_questions_shape(self):
        keys = [q["key"] for q in QUESTIONS]
        self.assertEqual(len(keys), len(set(keys)))
        for q in QUESTIONS:
            for f in ("key", "section", "prompt", "default", "help", "secret"):
                self.assertIn(f, q)
            self.assertFalse(q["secret"])
        d = {q["key"]: q["default"] for q in QUESTIONS}
        self.assertEqual(d["DEFAULT_MODE"], "NORMAL")
        self.assertEqual(d["AI_ATTRIBUTION"], "none")
        self.assertEqual(d["DEPLOY_TARGET"], "none")
        for k in ("ACCESS_SECRETS", "ACCESS_PROD_READ", "ACCESS_DEPLOY", "ACCESS_BROWSER", "ACCESS_MCP"):
            self.assertEqual(d[k], "none")
        self.assertEqual(d["ACCESS_GITHUB"], "read-only")
        self.assertEqual(d["CRED_AGENT_VISIBILITY"], "never")
        sections = {q["section"] for q in QUESTIONS}
        self.assertTrue({"Credentials", "Access", "Packs"} <= sections)
        warn = [q for q in QUESTIONS if q["section"] == "Access" and "git-ignored private/" in q["help"]]
        self.assertTrue(warn)


if __name__ == "__main__":
    unittest.main()
