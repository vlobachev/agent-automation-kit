import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import render as R  # noqa: E402


class RenderSyntax(unittest.TestCase):
    A = {"NAME": "demo", "ON": "yes", "OFF": "no", "EMPTY": "", "MODE": "ci", "ZERO": "0", "NONE": "None"}

    def r(self, text, answers=None):
        return R.render(text, answers or self.A, "t.tmpl")

    def test_substitute(self):
        self.assertEqual(self.r("hi {{NAME}}!"), "hi demo!")

    def test_unknown_key_names_file_and_key(self):
        with self.assertRaises(R.RenderError) as cm:
            self.r("a\n{{MISSING}}")
        self.assertIn("t.tmpl:2", str(cm.exception))
        self.assertIn("MISSING", str(cm.exception))

    def test_unknown_key_in_if(self):
        with self.assertRaises(R.RenderError):
            self.r("{{#if NOPE}}x{{/if}}")

    def test_if_else(self):
        self.assertEqual(self.r("{{#if ON}}a{{else}}b{{/if}}"), "a")
        self.assertEqual(self.r("{{#if OFF}}a{{else}}b{{/if}}"), "b")

    def test_truthiness(self):
        for k in ("OFF", "EMPTY", "ZERO", "NONE"):
            self.assertEqual(self.r("{{#if %s}}t{{else}}f{{/if}}" % k), "f", k)

    def test_unless(self):
        self.assertEqual(self.r("{{#unless OFF}}x{{/unless}}"), "x")
        self.assertEqual(self.r("{{#unless ON}}x{{/unless}}"), "")

    def test_equality(self):
        self.assertEqual(self.r("{{#if MODE=ci}}y{{else}}n{{/if}}"), "y")
        self.assertEqual(self.r("{{#if MODE=cd}}y{{else}}n{{/if}}"), "n")

    def test_nesting(self):
        t = "{{#if ON}}A{{#if OFF}}B{{else}}C{{#unless OFF}}D{{/unless}}{{/if}}E{{/if}}"
        self.assertEqual(self.r(t), "ACDE")

    def test_escape(self):
        self.assertEqual(self.r('x {{"{{"}} NAME }}'), "x {{ NAME }}")

    def test_malformed(self):
        for bad in ("{{#if ON}}x", "{{/if}}", "{{else}}", "{{ not a key }}", "{{#if ON}}{{/unless}}"):
            with self.assertRaises(R.RenderError, msg=bad):
                self.r(bad)

    def test_lists_and_bools(self):
        self.assertEqual(self.r("{{X}}", {"X": ["a", "b"]}), "a, b")
        self.assertEqual(self.r("{{X}}", {"X": True}), "yes")


class RenderTree(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.src = Path(self.tmp.name) / "src"
        self.dst = Path(self.tmp.name) / "dst"
        self.src.mkdir()
        self.dst.mkdir()

    def test_render_copy_and_modes(self):
        (self.src / "a.md.tmpl").write_text("hello {{N}}")
        (self.src / "bin.dat").write_bytes(b"\x00\x01{{N}}\xff")
        sh = self.src / "run.sh"
        sh.write_text("echo ${HOME}\n")
        os.chmod(str(sh), 0o755)
        (self.src / "sub").mkdir()
        (self.src / "sub" / "x.txt").write_text("{{N}}")
        rep = R.render_tree(self.src, self.dst, {"N": "v"})
        self.assertEqual((self.dst / "a.md").read_text(), "hello v")
        self.assertEqual((self.dst / "bin.dat").read_bytes(), b"\x00\x01{{N}}\xff")
        self.assertEqual((self.dst / "sub" / "x.txt").read_text(), "{{N}}")
        self.assertTrue(os.access(str(self.dst / "run.sh"), os.X_OK))
        self.assertFalse((self.dst / "a.md.tmpl").exists())
        self.assertEqual(len(rep.written), 4)

    def test_existing_skipped_unless_overwrite(self):
        (self.src / "a.txt").write_text("new")
        (self.dst / "a.txt").write_text("old")
        rep = R.render_tree(self.src, self.dst, {})
        self.assertEqual((self.dst / "a.txt").read_text(), "old")
        self.assertEqual(rep.skipped_existing, ["a.txt"])
        rep = R.render_tree(self.src, self.dst, {}, overwrite=True)
        self.assertEqual((self.dst / "a.txt").read_text(), "new")
        self.assertEqual(rep.overwritten, ["a.txt"])
        rep = R.render_tree(self.src, self.dst, {})
        self.assertEqual(rep.unchanged, ["a.txt"])

    def test_symlinks_not_followed(self):
        secret = Path(self.tmp.name) / "outside.txt"
        secret.write_text("outside")
        os.symlink(str(secret), str(self.src / "link.txt"))
        rep = R.render_tree(self.src, self.dst, {})
        self.assertFalse((self.dst / "link.txt").exists())
        self.assertEqual(rep.skipped_symlinks, ["link.txt"])

    def test_unknown_key_error_names_file(self):
        (self.src / "bad.tmpl").write_text("{{NOPE}}")
        with self.assertRaises(R.RenderError) as cm:
            R.render_tree(self.src, self.dst, {})
        self.assertIn("bad.tmpl", str(cm.exception))

    def test_exclude_and_dry_run(self):
        (self.src / "priv").mkdir()
        (self.src / "priv" / "x").write_text("x")
        (self.src / "ok.txt").write_text("ok")
        rep = R.render_tree(self.src, self.dst, {}, exclude=["priv"], dry_run=True)
        self.assertEqual(rep.written, ["ok.txt"])
        self.assertFalse((self.dst / "ok.txt").exists())

    def test_path_traversal_refused(self):
        for bad in ("../evil", "/abs/evil", "a/../../evil"):
            with self.assertRaises(R.RenderError, msg=bad):
                R.safe_dest(self.dst, bad)

    def test_write_through_symlinked_dir_refused(self):
        outside = Path(self.tmp.name) / "outside"
        outside.mkdir()
        os.symlink(str(outside), str(self.dst / "d"))
        (self.src / "d").mkdir()
        (self.src / "d" / "f.txt").write_text("x")
        with self.assertRaises(R.RenderError):
            R.render_tree(self.src, self.dst, {})
        self.assertFalse((outside / "f.txt").exists())


if __name__ == "__main__":
    unittest.main()
