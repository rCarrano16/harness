"""The last lock is in git itself: it holds whatever tool pushes, and with no tool at all."""
import os
import subprocess
import sys
import unittest

from helpers import KIT, hook, sh
from test_board import Two

T = "import sys; sys.path.insert(0, 'src'); import app; assert app.x == 2, 'x should be 2'"


class PushHook(Two):
    def setUp(self):
        super().setUp()
        self.remote = self.dir / "remote.git"
        sh(self.dir, "git", "init", "-q", "--bare", str(self.remote))
        sh(self.root, "git", "remote", "add", "origin", str(self.remote))
        self.hooks = self.root / ".git/hooks"

    def flow(self, *a, cwd=None):
        return self.ok("flow.py", *a, cwd=cwd)

    def review(self):
        base = {"agent_id": "r1", "agent_type": "harness:reviewer", "session_id": "s", "cwd": str(self.root)}
        hook("subagent.py", dict(base, hook_event_name="SubagentStart"))
        hook("subagent.py", dict(base, hook_event_name="SubagentStop", last_assistant_message="RISK: none\nVERDICT: ok"))

    def install(self, cwd=None):
        return self.ok("git_hook.py", "install", cwd=cwd)

    def push(self, *refs, cwd=None):
        env = {k: v for k, v in os.environ.items() if k != "CLAUDECODE"}
        r = subprocess.run(["git", "push", "-q", "origin", *(refs or ["HEAD"])], cwd=cwd or self.root, capture_output=True,
                           text=True, encoding="utf-8", env=env)
        return r.returncode, r.stderr

    def open_phase(self, cwd=None):
        root = cwd or self.root
        self.ok("work_record.py", "start", "Fix x", "--what", "x becomes 2", cwd=cwd)
        self.flow("explore", "Fix x", "--lane", "fix", cwd=cwd)
        self.flow("approve", "x becomes 2", "--risk", "none", cwd=cwd)
        self.flow("start", "x is 2", cwd=cwd)
        (root / "tests/test_app.py").write_text(T, encoding="utf-8")
        self.flow("red", "--expect", "x should be 2", "--", sys.executable, "-B", "tests/test_app.py", cwd=cwd)
        (root / "src/app.py").write_text("x = 2\n", encoding="utf-8")
        self.flow("green", "--", sys.executable, "-B", "tests/test_app.py", cwd=cwd)
        sh(root, "git", "commit", "-qam", "x is 2")

    def test_git_refuses_an_open_phase_and_lets_a_closed_one_go(self):
        self.install()
        self.assertEqual(self.push()[0], 0)                         # no flow on the branch: no opinion
        self.open_phase()
        code, err = self.push()
        self.assertEqual(code, 1, err)
        self.assertIn("not closed", err)
        self.assertEqual(self.push("HEAD:refs/heads/feature/x")[0], 1)
        self.assertEqual(self.push(sh(self.root, "git", "rev-parse", "HEAD").strip() + ":refs/heads/feature/x")[0], 1)
        self.review()
        self.flow("close")
        self.assertEqual(self.push()[0], 0, self.push()[1])
        (self.root / "docs").mkdir(exist_ok=True)
        (self.root / "docs/guide.md").write_text("a page\n", encoding="utf-8")
        sh(self.root, "git", "add", "-A")
        sh(self.root, "git", "commit", "-qm", "a page after the close")
        self.assertEqual(self.push()[0], 0, self.push()[1])         # a page does not void what was tested and read
        (self.root / "docs/fix.sql").write_text("update x\n", encoding="utf-8")
        sh(self.root, "git", "add", "-A")
        sh(self.root, "git", "commit", "-qm", "a script kept with the pages")
        self.assertIn("not the code that was tested", self.push()[1])
        sh(self.root, "git", "reset", "-q", "--hard", "HEAD~1")
        (self.root / "src/app.py").write_text("x = 3\n", encoding="utf-8")
        sh(self.root, "git", "commit", "-qam", "after the close")
        self.assertIn("not the code that was tested", self.push()[1])

    def test_one_install_holds_for_every_worktree_and_judges_the_branch_pushed(self):
        self.install()
        self.open_phase(cwd=self.other)                             # feature/y, in the other folder
        self.assertEqual(self.push(cwd=self.other)[0], 1)
        self.assertEqual(self.push("feature/y")[0], 1)              # pushed from the folder of another branch
        self.assertEqual(self.push()[0], 0)                         # feature/x has no flow
        self.assertEqual(self.push("--delete", "feature/x")[0], 0)  # removing a branch is not this lock's subject

    def test_a_hook_that_was_there_still_runs_first(self):
        mine = "#!/bin/sh\ncat > \"$(dirname \"$0\")/seen.txt\"\nexit ${STOP:-0}\n"
        (self.hooks / "pre-push").write_text(mine, encoding="utf-8", newline="\n")
        os.chmod(self.hooks / "pre-push", 0o755)
        self.install()
        self.install()                                              # twice changes nothing
        self.assertEqual((self.hooks / "pre-push.before-harness").read_text(encoding="utf-8"), mine)
        self.assertEqual(self.push()[0], 0)
        self.assertIn("refs/heads/feature/x", (self.hooks / "seen.txt").read_text(encoding="utf-8"))
        os.environ["STOP"] = "3"
        self.addCleanup(os.environ.pop, "STOP")
        self.assertNotEqual(self.push()[0], 0)

    @unittest.skipIf(os.name == "nt", "Windows has no such permission")
    def test_a_hook_git_was_ignoring_stays_ignored(self):
        (self.hooks / "pre-push").write_text("#!/bin/sh\nexit 3\n", encoding="utf-8", newline="\n")
        os.chmod(self.hooks / "pre-push", 0o644)                    # git skips a hook that is not executable
        self.install()
        self.assertEqual(self.push()[0], 0, self.push()[1])

    def test_hooks_the_team_keeps_in_the_repository_are_not_touched(self):
        (self.root / ".husky").mkdir()
        sh(self.root, "git", "config", "core.hooksPath", ".husky")
        out = self.install()
        self.assertIn("not installed", out)
        self.assertIn("pre_push.py", out)                           # the line the person adds themselves
        self.assertEqual(list((self.root / ".husky").iterdir()), [])

    def test_a_check_that_cannot_run_refuses_and_says_how_to_fix(self):
        self.install()
        (self.root / ".git/harness/pre-push/pre_push.py").unlink()
        code, err = self.push()
        self.assertEqual(code, 1)
        self.assertIn("setup", err)

    def test_a_session_cannot_take_the_lock_away(self):
        self.install()
        self.assertEqual(self.ask("Edit", file_path=str(self.hooks / "pre-push")), "deny")
        self.assertEqual(self.ask("Write", file_path=str(self.root / ".git/harness/pre-push/pre_push.py")), "deny")
        for c in ("rm .git/hooks/pre-push", "echo exit 0 > .git/hooks/pre-push", "git config core.hooksPath /tmp/none",
                  "git -c core.hooksPath=/tmp/none push origin feature/x", "git config --unset core.hooksPath"):
            self.assertEqual(self.ask("Bash", command=c), "deny", c)
        for c in ("echo '[core] hooksPath=/tmp' >> .git/config", "sed -i s/a/b/ .git/config", "python -c \"open('.git/config','a')\""):
            self.assertEqual(self.ask("Bash", command=c), "deny", c)
        self.assertEqual(self.ask("Edit", file_path=str(self.root / ".git/config")), "deny")
        self.assertEqual(self.ask("Bash", command="cat .git/config"), "pass")
        self.assertEqual(self.ask("Bash", command="cat .git/hooks/pre-push"), "pass")
        self.assertEqual(self.ask("Bash", command="git config --get core.hooksPath"), "pass")

    def test_the_setup_installs_it_and_the_doctor_sees_it(self):
        r = subprocess.run([sys.executable, str(KIT / "scripts/setup_repo.py"), str(self.root)], capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("engineering harness", (self.hooks / "pre-push").read_text(encoding="utf-8"))
        self.assertIn("ok   git refuses the push of an open phase", self.run_("doctor.py")[1])
        (self.hooks / "pre-push").unlink()
        self.assertIn("FAIL git refuses the push of an open phase", self.run_("doctor.py")[1])


class AnyTool(Two):
    """Nothing that decides asks which tool is running: an adapter says it with two variables."""

    def test_a_step_of_the_person_is_refused_inside_any_agent(self):
        base = {k: v for k, v in os.environ.items() if not k.startswith(("CLAUDE", "HARNESS_AGENT", "HARNESS_SESSION"))}
        run = lambda env, *a: subprocess.run([sys.executable, str(KIT / "scripts/flow.py"), *a], cwd=self.root, capture_output=True,
                                             text=True, encoding="utf-8", env={**base, **env})
        self.assertEqual(run({}, "explore", "Fix x", "--lane", "fix").returncode, 0)
        r = run({"HARNESS_AGENT": "other-tool"}, "approve", "p", "--risk", "none")
        self.assertEqual(r.returncode, 1)
        self.assertIn("belongs to the user", r.stdout + r.stderr)
        self.assertEqual(run({}, "approve", "p", "--risk", "none").returncode, 0)        # their own terminal
        self.assertEqual(run({"HARNESS_AGENT": "other-tool", "HARNESS_SESSION": "s-1"}, "start", "x").returncode, 0)
        self.assertIn('"session": "s-1"', (self.root / ".git/harness/stages.jsonl").read_text(encoding="utf-8"))

    def test_only_one_file_names_the_tool(self):
        hits = [f.relative_to(KIT).as_posix() for d in ("hooks", "scripts") for f in (KIT / d).rglob("*.py")
                if "__pycache__" not in f.parts and ("CLAUDECODE" in f.read_text(encoding="utf-8") or "CLAUDE_CODE_SESSION_ID" in f.read_text(encoding="utf-8"))]
        self.assertEqual(hits, ["hooks/lib/common.py"])
