"""The step of the pipeline repeats what can be repeated. It never takes the word of the machine that opened the pull request."""
import sys

from helpers import KIT, Repo, sh

import subprocess

TEST = "import sys; sys.path.insert(0, 'src'); import app; assert app.x == 2, 'x should be 2'\n"
SAME = "import sys; sys.path.insert(0, 'src'); import app; assert app.x in (1, 2)\n"
BLOCK = "<!-- harness-evidence\nlane: fix\ntest-first: seen failing\nreview: ok\nrisk: none\nhuman-read: not needed\n-->\n"


class Ci(Repo):
    config = {"deny_paths": [], "test_paths": ["tests/**"]}

    def change(self, test=TEST, code="x = 2\n", extra=None):
        if test:
            (self.root / "tests/test_x.py").write_text(test, encoding="utf-8")
        if code:
            (self.root / "src/app.py").write_text(code, encoding="utf-8")
        for name, text in (extra or {}).items():
            (self.root / name).parent.mkdir(parents=True, exist_ok=True)
            (self.root / name).write_text(text, encoding="utf-8")
        sh(self.root, "git", "add", "-A")
        sh(self.root, "git", "commit", "-qm", "the change")

    def check(self, *args, text=None):
        if text is not None:
            (self.dir / "pr.md").write_text(text, encoding="utf-8")
            args += ("--pr-text", str(self.dir / "pr.md"))
        r = subprocess.run([sys.executable, str(KIT / "scripts/ci_check.py"), "check", "--base", "main", "--head", "HEAD",
                            *args, "--", sys.executable, "-B"], cwd=self.root, capture_output=True, text=True, encoding="utf-8")
        return r.returncode, r.stdout + r.stderr

    def test_a_test_that_fails_on_the_base_and_passes_on_the_change_is_proven_here(self):
        self.change()
        code, out = self.check(text="Fix x.\n" + BLOCK)
        self.assertEqual(code, 0, out)
        self.assertIn("fail on the base: yes", out)
        self.assertIn("pass on the change: yes", out)
        self.assertNotIn("NOT TRUE", out)
        self.assertEqual(sh(self.root, "git", "worktree", "list").count("\n"), 1)      # nothing left behind
        self.assertEqual(sh(self.root, "git", "status", "--porcelain"), "")

    def test_false_evidence_is_called_out(self):
        self.change(test=SAME)                                       # passes with the old code too: it proves nothing
        code, out = self.check(text=BLOCK)
        self.assertEqual(code, 0, out)                               # it informs; the team decides when it blocks
        self.assertIn("fail on the base: no", out)
        self.assertIn("NOT TRUE", out)
        self.assertEqual(self.check("--strict", text=BLOCK)[0], 1)

    def test_a_refactor_says_so_and_is_green_on_both_sides(self):
        self.change(test=SAME)
        code, out = self.check("--strict", text=BLOCK.replace("lane: fix", "lane: refactor").replace("test-first: seen failing", "test-first: green before and after"))
        self.assertEqual(code, 0, out)
        self.assertNotIn("NOT TRUE", out)

    def test_the_risk_is_read_from_the_difference_not_from_the_text(self):
        self.change(extra={"db/payment_rules.sql": "select 1\n"})
        code, out = self.check("--strict", text=BLOCK)
        self.assertIn("db/payment_rules.sql", out)
        self.assertIn("NOT TRUE", out)                               # it said risk none
        self.assertEqual(code, 1)
        code, out = self.check("--strict", text=BLOCK.replace("risk: none", "risk: money").replace("human-read: not needed", "human-read: yes"))
        self.assertEqual(code, 0, out)
        self.assertIn("declared, not checked here", out)             # nobody can repeat a person's reading

    def test_a_declared_risk_is_not_denied_by_a_list_of_names(self):
        self.change()                                                # no file name says money, and the plan said security
        risk = BLOCK.replace("risk: none", "risk: security")
        code, out = self.check(text=risk.replace("human-read: not needed", "human-read: yes"))
        self.assertNotIn("no file of money", out)
        self.assertIn("declared risk: security", out)
        self.assertNotIn("NOT TRUE", out)
        self.assertIn("no reading by a person", self.check(text=risk)[1])      # a risk with nobody reading

    def test_code_without_a_test_and_a_text_without_evidence_are_said(self):
        self.change(test=None)
        code, out = self.check(text="Fix x.")
        self.assertEqual(code, 0, out)
        self.assertIn("no test changed", out)
        self.assertIn("no evidence block", out)
        self.assertEqual(self.check("--strict", text="Fix x.")[0], 1)

    def test_a_change_of_text_only_has_nothing_to_prove(self):
        self.change(test=None, code=None, extra={"docs/design.md": "# design\n\nmore\n"})
        code, out = self.check("--strict")
        self.assertEqual(code, 0, out)
        self.assertIn("no code changed", out)
