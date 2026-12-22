import json
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

from helpers import FAKE, KIT, Repo, hook, sh


class Two(Repo):
    """Two worktrees: feature/x in the main folder, feature/y beside it."""
    config = {"deny_paths": []}

    def setUp(self):
        super().setUp()
        os.environ["HARNESS_RECORDS"] = str(self.dir / "records")
        self.addCleanup(os.environ.pop, "HARNESS_RECORDS")
        self.other = self.dir / "other"
        sh(self.root, "git", "worktree", "add", "-q", "-b", "feature/y", str(self.other))

    def run_(self, script, *args, cwd=None, env=None):
        r = subprocess.run([sys.executable, str(KIT / "scripts" / script), *args], cwd=cwd or self.root,
                           capture_output=True, text=True, encoding="utf-8",
                           env={**{k: v for k, v in os.environ.items() if k != "CLAUDECODE"}, **(env or {})})
        return r.returncode, r.stdout + r.stderr

    def ok(self, script, *args, cwd=None):
        code, out = self.run_(script, *args, cwd=cwd)
        self.assertEqual(code, 0, out)
        return out

    def prompt(self, cwd=None, event="UserPromptSubmit"):
        code, out, err = hook("context.py", {"hook_event_name": event, "cwd": str(cwd or self.root)})
        self.assertEqual(code, 0, err)
        return out["hookSpecificOutput"]["additionalContext"] if out else ""


class Board(Two):
    def test_what_came_from_the_shared_branch_is_not_a_parallel_change(self):
        remote = self.dir / "remote.git"
        sh(self.dir, "git", "init", "-q", "--bare", str(remote))
        sh(self.other, "git", "remote", "add", "origin", str(remote))
        (self.other / "src/app.py").write_text("x = 5\n")
        sh(self.other, "git", "commit", "-qam", "a colleague's change, already on the server")
        sh(self.other, "git", "push", "-q", "origin", "HEAD:main")   # the local main stays behind
        (self.other / "src/own.py").write_text("y = 1\n")
        sh(self.other, "git", "add", ".")
        sh(self.other, "git", "commit", "-qm", "own change")
        self.prompt()
        self.assertEqual(self.ask("Edit", file_path=str(self.root / "src/app.py")), "pass")
        self.assertEqual(self.ask("Edit", file_path=str(self.root / "src/own.py")), "ask")

    def test_message_arrives_once_at_the_next_step(self):
        self.ok("session_board.py", "send", "feature/y", "phase 1 is ready, commit abc")
        step = {"hook_event_name": "PostToolUse", "tool_name": "Bash", "tool_response": {"stdout": "ok"}, "cwd": str(self.other)}
        self.assertIsNone(hook("redact.py", dict(step, agent_id="a1"))[1])           # a subagent does not swallow it
        self.assertIsNone(hook("redact.py", dict(step, cwd=str(self.root)))[1])      # nor does the sender
        out = hook("redact.py", step)[1]["hookSpecificOutput"]["additionalContext"]
        self.assertIn("from feature/x: phase 1 is ready", out)
        self.assertIn("never the user's approval", out)
        self.assertIsNone(hook("redact.py", step)[1])

    def test_message_reaches_an_idle_session_when_it_resumes(self):
        self.ok("session_board.py", "send", "all", "migration 42 is mine")
        self.assertIn("migration 42", self.prompt(self.other))
        self.assertNotIn("migration 42", self.prompt(self.other))

    def test_message_refused(self):
        self.assertIn("secret", self.run_("session_board.py", "send", "feature/y", "use " + FAKE["gh"])[1])
        self.assertIn("feature/y", self.run_("session_board.py", "send", "feature/nope", "hi")[1])
        self.assertEqual(self.run_("session_board.py", "send", "feature/y", "x" * 601)[0], 1)

    def test_secret_is_still_hidden_when_a_message_waits(self):
        self.ok("session_board.py", "send", "feature/y", "hello")
        out = hook("redact.py", {"tool_name": "Bash", "tool_response": {"stdout": FAKE["gh"]}, "cwd": str(self.other)})[1]["hookSpecificOutput"]
        self.assertNotIn(FAKE["gh"], json.dumps(out))
        self.assertIn("hello", out["additionalContext"])

    def test_overlap_asks_before_the_edit(self):
        (self.other / "src/app.py").write_text("x = 9\n")
        self.prompt()
        edit = lambda: self.ask("Edit", file_path=str(self.root / "src/app.py"))
        self.assertEqual(edit(), "ask")
        self.assertEqual(self.ask("Edit", file_path=str(self.root / "README.md")), "pass")
        (self.root / "src/app.py").write_text("x = 8\n")            # the person let it through
        self.assertEqual(edit(), "pass")
        self.assertIn("src/app.py (also in feature/y)", self.prompt())

    def test_overlap_in_commits_until_the_code_is_merged(self):
        (self.other / "src/app.py").write_text("x = 9\n")
        sh(self.other, "git", "commit", "-qam", "theirs")
        self.prompt()
        self.assertEqual(self.ask("Edit", file_path=str(self.root / "src/app.py")), "ask")
        sh(self.root, "git", "merge", "-q", "feature/y")
        self.prompt()
        self.assertEqual(self.ask("Edit", file_path=str(self.root / "src/app.py")), "pass")

    def test_reservation(self):
        self.ok("session_board.py", "reserve", "migration 42", "price table")
        self.ok("session_board.py", "reserve", "Migration 42")
        code, out = self.run_("session_board.py", "reserve", "migration 42", cwd=self.other)
        self.assertEqual((code, "feature/x" in out), (1, True))
        self.assertEqual(self.run_("session_board.py", "release", "migration 42", cwd=self.other)[0], 1)
        self.ok("session_board.py", "release", "migration 42")
        self.ok("session_board.py", "reserve", "migration 42", cwd=self.other)
        sh(self.root, "git", "worktree", "remove", "--force", str(self.other))
        self.ok("session_board.py", "reserve", "migration 42")             # the holder is gone

    def test_names_link_a_branch_to_a_session(self):
        self.ok("session_board.py", "name", "Price work", cwd=self.other)
        self.assertRegex(self.ok("session_board.py"), r"feature/y .* session: Price work")

    def test_one_winner_when_both_reserve(self):
        with ThreadPoolExecutor(6) as ex:
            codes = list(ex.map(lambda i: self.run_("session_board.py", "reserve", "db", cwd=[self.root, self.other][i % 2])[0], range(6)))
        self.assertEqual(sorted(codes), [0, 0, 0, 1, 1, 1])

    def test_status_shows_the_step_of_the_other(self):
        self.ok("work_record.py", "start", "Price feature", cwd=self.other)
        self.ok("work_record.py", "step", "phase 2, writing the test", cwd=self.other)
        self.assertIn("feature/y | phase 2, writing the test", self.ok("session_board.py"))
        project = next((self.dir / "records").glob("*/project.md")).read_text(encoding="utf-8")
        self.assertIn("# repo\n", project)                          # the repository, not the worktree folder
        self.assertIn("phase 2, writing the test", self.prompt(event="SessionStart"))


class Record(Two):
    def file(self, name="feature-x.md"):
        return next((self.dir / "records").glob("*/" + name))

    def text(self, name="feature-x.md"):
        return self.file(name).read_text(encoding="utf-8")

    def test_life_of_an_item(self):
        self.ok("work_record.py", "start", "Fix the fee", "--what", "Merchants pay the right fee.")
        self.ok("work_record.py", "decision", "Round at the end", "--why", "matches the contract")
        self.assertIn("[ask-ops-about-cap]", self.ok("work_record.py", "question", "Ask ops about cap"))
        self.ok("work_record.py", "left", "Old batch", "--id", "old-batch")
        self.ok("work_record.py", "resolve", "ask-ops-about-cap", "cap is 5, said by ops")
        t = self.text()
        self.assertRegex(t, r"## Resolved\n- \d{4}-\d\d-\d\d \[ask-ops-about-cap\]: cap is 5")
        self.assertNotIn("Ask ops", t)
        self.assertEqual(self.run_("work_record.py", "left", "x", "--id", "old-batch")[0], 1)
        self.ok("work_record.py", "delivered", "PR", "12")
        self.assertRegex(self.text(), r"## Done\n- \d{4}-\d\d-\d\d: delivered in PR 12")
        self.assertRegex(self.text("project.md"), r"## Backlog\n- \d{4}-\d\d-\d\d \[old-batch\]: Old batch")

    def test_refuses(self):
        self.assertEqual(self.run_("work_record.py", "done", "x")[0], 1)                    # no record yet
        self.ok("work_record.py", "start", "W")
        self.assertEqual(self.run_("work_record.py", "done", "delivered in commit abc")[0], 1)
        self.assertEqual(self.run_("work_record.py", "done", "key " + FAKE["aws"])[0], 1)
        self.assertEqual(self.run_("work_record.py", "resolve", "nope", "x")[0], 1)

    def test_two_sessions_write_the_project_file(self):
        self.ok("work_record.py", "start", "A")
        with ThreadPoolExecutor(6) as ex:
            list(ex.map(lambda i: self.ok("work_record.py", "risk", "risk number %d" % i, cwd=[self.root, self.other][i % 2]), range(10)))
        self.assertEqual(self.text("project.md").count("risk number"), 10)

    def test_keeps_a_portuguese_file(self):
        self.ok("work_record.py", "start", "A")
        self.file().write_text("---\npapel: trabalho em andamento\n---\n# T\n\n## Pronto\n\n## Falta\n- nada (2026-12-01)\n\n## Resolvido\n",
                               encoding="utf-8")
        self.ok("work_record.py", "left", "Revisar o lote")
        self.ok("work_record.py", "done", "Teste escrito")
        t = self.text()
        self.assertNotIn("nada (", t)
        self.assertNotIn("## Left", t)
        self.assertRegex(t, r"## Pronto\n- .*Teste escrito")

    def test_reminder(self):
        (self.root / "src/app.py").write_text("x = 5\n")
        self.assertIn("no work record", self.prompt())
        self.ok("work_record.py", "start", "A")
        self.assertEqual(self.prompt(), "")
        os.utime(self.file(), (1, 1))
        self.assertIn("after the last update", self.prompt())
