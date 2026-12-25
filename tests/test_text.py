"""The commands stay short, point to things that exist, and carry nothing private."""
import re
import subprocess
import sys
import unittest

from helpers import KIT, Repo, sh

TEXTS = sorted(KIT.glob("skills/*/*.md")) + sorted(KIT.glob("agents/*.md"))


class Text(unittest.TestCase):
    def test_size(self):
        for f in TEXTS:
            with self.subTest(f.name):
                self.assertLess(len(f.read_bytes()), 5500 if f.parent.name == "implement" else 4500)

    def test_references_exist(self):
        names = {p.parent.name for p in KIT.glob("skills/*/SKILL.md")} | {p.stem for p in KIT.glob("agents/*.md")}
        for f in TEXTS + [KIT / "hooks/context.py", KIT / "hooks/lib/phase.py"]:
            text = f.read_text(encoding="utf-8")
            with self.subTest(str(f)):
                self.assertLessEqual(set(re.findall(r"harness:([a-z-]+)", text)), names)
                for s in re.findall(r"scripts/(\w+\.py)", text):
                    self.assertTrue((KIT / "scripts" / s).is_file(), s)

    def test_session_commands_give_way_to_an_existing_work_log(self):
        for name, n in (("start-session", 1), ("start-area", 1), ("end-session", 1), ("end-worktree", 2)):
            text = (KIT / "skills" / name / "SKILL.md").read_text(encoding="utf-8")
            with self.subTest(name):
                self.assertEqual(text.count("**Work log:**"), n)
        self.assertLess(text.index("**Work log:**"), text.index("\n1. "))
        self.assertGreater(text.rindex("**Work log:**"), text.index("delivered PR"))

    def test_closing_writes_the_pages_before_anyone_reads_the_code_and_says_what_comes_after(self):
        for name in ("end-phase", "end-worktree"):
            text = (KIT / "skills" / name / "SKILL.md").read_text(encoding="utf-8")
            with self.subTest(name):
                self.assertLess(text.index("**Documentation:**"), text.index("**Review:**"))
        self.assertIn("harness:respond", text[text.index("delivered PR"):])

    def test_the_migration_lane_names_its_tools_and_what_only_a_person_does(self):
        sys.path.insert(0, str(KIT / "scripts"))
        import flow
        rules = flow.lane_rules("migration")
        for words in ("parity.py", "accepted.json", "templates/cutover.md", "do not write another", "nobody writes", "the user turns it",
                      "before the switch", "by hand and run on the old system"):
            with self.subTest(words):
                self.assertIn(words, rules)
        page = (KIT / "skills/map/SKILL.md").read_text(encoding="utf-8")
        self.assertIn("run them on the old system", page)

    def test_read_only_agents_have_no_write_tool(self):
        from guard_scope import READ_ONLY
        for f in KIT.glob("agents/*.md"):
            tools = re.search(r"^tools: (.+)$", f.read_text(encoding="utf-8"), re.M).group(1).split(", ")
            with self.subTest(f.stem):
                self.assertEqual(f.stem in READ_ONLY, "Write" not in tools and "Edit" not in tools)


class Setup(Repo):
    config = None

    def test_copilot_and_existing_log(self):
        (self.root / ".claude/skills/end-session").mkdir(parents=True)
        out = sh(self.root, sys.executable, str(KIT / "scripts/setup_repo.py"), ".", "--copilot", "--record-dir", str(self.dir / "log"))
        self.assertIn("end-session", out)
        text = (self.root / ".github/instructions/harness-sessions.instructions.md").read_text(encoding="utf-8")
        script = re.search(r'python "(.+?session_board\.py)"', text).group(1)
        self.assertIn("feature/x", subprocess.run([sys.executable, script], cwd=self.root, capture_output=True, text=True).stdout)
        self.assertNotIn(".github", sh(self.root, "git", "status", "--porcelain"))
        (self.root / "src/__pycache__").mkdir()
        (self.root / "src/__pycache__/app.pyc").write_text("left by a test run")
        self.assertNotIn("pycache", sh(self.root, "git", "status", "--porcelain", "-uall"))
        sh(self.root, sys.executable, str(KIT / "scripts/work_record.py"), "start", "W")
        self.assertTrue((self.dir / "log/feature-x.md").is_file())
