"""What an outside probe tried against the guards. Each line states the refusal, so it stays refused."""
import json

from helpers import FAKE, Repo, hook, sh
from test_flow import Flow
from test_push_hook import PushHook


class SharedBranchInGit(PushHook):
    def test_git_refuses_a_shared_branch_whatever_asked_for_the_push(self):
        self.install()
        code, err = self.push("HEAD:main")                           # a branch with no flow, written the indirect way
        self.assertEqual(code, 1, err)
        self.assertIn("shared branch", err)
        self.assertEqual(self.push("HEAD:refs/heads/release/1.2")[0], 1)
        self.assertEqual(self.push("HEAD:feature/other")[0], 0)
        self.assertEqual(self.push()[0], 0)

    def test_removing_a_shared_branch_is_refused_too(self):
        sh(self.root, "git", "push", "-q", "origin", "main")
        self.install()
        code, err = self.push(":main")
        self.assertEqual(code, 1, err)
        self.assertIn("--no-verify", err)                              # the way out is said to a person
        import os, subprocess
        r = subprocess.run(["git", "push", "-q", "origin", ":main"], cwd=self.root, capture_output=True, text=True,
                           env=dict(os.environ, CLAUDECODE="1"))
        self.assertEqual(r.returncode, 1)
        self.assertNotIn("--no-verify", r.stderr)                      # never to a session

    def test_a_push_check_that_vanished_stops_every_call(self):
        import os
        readme = str(self.root / "README.md")
        self.assertEqual(self.ask("Read", file_path=readme), "pass")
        self.install()
        self.assertEqual(self.ask("Read", file_path=readme), "pass")
        os.rename(self.hooks, self.root / ".git/off")
        self.assertEqual(self.ask("Read", file_path=readme), "deny")
        self.assertEqual(self.ask("Bash", command="git status"), "deny")
        os.rename(self.root / ".git/off", self.hooks)
        self.assertEqual(self.ask("Read", file_path=readme), "pass")
        self.assertEqual(self.ask("Bash", command="rm -rf ~/.harness/installed"), "deny")


class GitFolders(Repo):
    def test_the_folders_of_the_last_lock_cannot_be_moved_or_removed(self):
        for cmd in ("mv .git/hooks .git/hooks.off", "rm -rf .git/harness", "mv .git/harness .git/h2", "mv .git .git2",
                    "rm -rf .git", "cp -r other/hooks .git/hooks"):
            self.assertEqual(self.ask("Bash", command=cmd), "deny", cmd)
        for cmd in ("Remove-Item -Recurse .git/harness", "Move-Item .git\\hooks .git\\off", "Rename-Item .git .git2",
                    "ren .git\\hooks off"):
            self.assertEqual(self.ask("PowerShell", command=cmd), "deny", cmd)
        for cmd in ("ls .git/hooks", "cat .git/harness/stopped.jsonl", "git status", "rm -rf build", "mv a.git b"):
            self.assertEqual(self.ask("Bash", command=cmd), "pass", cmd)

    def test_the_direct_ways_stay_refused(self):
        for cmd in ("git push origin main", "git -C . push origin main", "sh -c 'git push origin main'",
                    "bash -c \"git push origin main\"", "cmd /c git push origin main", "git push origin +feature/x",
                    "git push --all", "git push --mirror", "git push --no-verify origin feature/x",
                    "git commit --no-verify -m x", "git config core.hooksPath other", "git -c core.hooksPath=o push",
                    "gh pr merge 1", "az repos pr update --id 1 --status completed",
                    "echo x > .git/hooks/pre-push", "echo x >> .git/config"):
            self.assertEqual(self.ask("Bash", command=cmd), "deny", cmd)
        for cmd in ("git push origin main", "& git push origin main", "git.exe push origin main"):
            self.assertEqual(self.ask("PowerShell", command=cmd), "deny", cmd)


class Locked(Flow):
    def test_the_flow_does_not_begin_on_a_shared_branch(self):
        sh(self.root, "git", "switch", "-q", "main")
        self.assertIn("feature branch", self.no("explore", "Fix x", "--lane", "fix"))
        self.flow("explore", "Why is x 1", "--lane", "research")     # reading changes nothing

    def test_a_tool_the_guard_does_not_know_asks_while_code_is_locked(self):
        self.assertEqual(self.ask("mcp__files__write_file", path="src/app.py"), "pass")      # no flow: no opinion
        self.flow("explore", "Fix x", "--lane", "fix")
        self.assertEqual(self.ask("mcp__files__write_file", path="src/app.py"), "ask")
        self.assertEqual(self.ask("SomeNewTool", x=1), "ask")
        for tool in ("Read", "Grep", "Glob", "WebSearch", "WebFetch", "Agent", "Skill"):
            self.assertEqual(self.ask(tool, file_path=str(self.root / "README.md"), pattern="x", path=str(self.root / "docs")), "pass", tool)
        self.assertEqual(self.ask("mcp__files__get_and_delete", path="x"), "ask")          # a verb that writes wins
        self.flow("approve", "x becomes 2", "--risk", "none")
        self.assertEqual(self.ask("SomeNewTool", x=1), "ask")                           # approved, no phase yet
        self.flow("start", "x is 2")
        self.write("tests/test_app.py", "import sys; sys.path.insert(0, 'src'); import app; assert app.x == 2, 'x should be 2'")
        self.flow("red", "--expect", "x should be 2", "--", __import__("sys").executable, "-B", "tests/test_app.py")
        self.assertEqual(self.ask("mcp__files__write_file", path="src/app.py"), "pass")      # code is open now

    def test_the_whole_run_repeats_the_test_of_every_phase_it_closes(self):
        import json, sys
        (self.root / ".claude/harness.json").write_text(json.dumps({"deny_paths": [], "test_command": [sys.executable, "-c", "pass"]}), encoding="utf-8")
        self.phase_done()
        self.flow("full")                                              # the command of the project does not reach tests/test_app.py
        self.flow("start", "y is 1")
        self.write("tests/test_b.py", "import sys; sys.path.insert(0, 'src'); import app; assert app.y == 1, 'y should be 1'")
        self.flow("red", "--expect", "y should be 1", "--", sys.executable, "-B", "tests/test_b.py")
        self.write("src/app.py", "x = 3\ny = 1\n")                   # the second phase breaks what the first one proved
        self.flow("green", "--", sys.executable, "-B", "tests/test_b.py")
        out = self.no("full")
        self.assertIn("x is 2", out)
        self.write("src/app.py", "x = 2\ny = 1\n")
        self.flow("green", "--", sys.executable, "-B", "tests/test_b.py")
        self.assertIn("tests/test_app.py", self.flow("full"))          # and it says what it ran besides the command of the project

    def test_the_failure_seen_first_is_shown_to_the_person(self):
        self.phase_done()
        self.assertIn("x should be 2", self.flow("status"))
        out = self.ok("ci_check.py", "block")
        self.assertIn("seen failing first: x is 2 (x should be 2)", out)

    def test_a_step_of_the_person_runs_alone_in_its_command(self):
        self.flow("explore", "Fix x", "--lane", "fix")
        one = 'python flow.py approve "x becomes 2" --risk none'
        self.assertEqual(self.ask("Bash", command=one), "ask")
        self.assertEqual(self.ask("Bash", command=one + '; python flow.py start "x is 2"'), "deny")
        self.assertEqual(self.ask("PowerShell", command=one + '; python flow.py start "x is 2"'), "deny")
        self.assertEqual(self.ask("Bash", command="cd . && " + one), "ask")
        import common, phase, shell
        q = phase.question(shell.commands(one), self.root, common.load_config(self.root))
        self.assertNotIn("--risk", q)                                  # the question says the risk in words, once

    def test_another_repository_is_not_this_flow(self):
        other = self.elsewhere()
        self.flow("explore", "Fix x", "--lane", "fix")
        self.assertEqual(self.ask("Bash", command="git -C ../elsewhere switch main"), "pass")
        self.assertEqual(self.ask("Bash", command="git -C %s switch main" % other.as_posix()), "pass")
        self.assertEqual(self.ask("Bash", command="git switch main"), "ask")

    def elsewhere(self):
        other = self.dir / "elsewhere"
        other.mkdir()
        sh(other, "git", "init", "-q", "-b", "main")
        sh(other, "git", "-c", "user.name=a", "-c", "user.email=a@example.com", "commit", "-q", "--allow-empty", "-m", "start")
        sh(other, "git", "switch", "-q", "-c", "feature/y")
        return other

    def test_writing_in_another_repository_asks_the_person(self):
        other = self.elsewhere()
        (self.dir / "plain").mkdir()
        self.assertEqual(self.ask("Edit", file_path=str(other / "openapi/pricing.yaml")), "ask")
        self.assertEqual(self.ask("Write", file_path=str(other / "new.md")), "ask")
        self.assertEqual(self.ask("Write", file_path=str(self.dir / "plain/notes.txt")), "pass")     # no repository: a scratch file
        self.assertEqual(self.ask("Edit", file_path=str(self.root / "docs/design.md")), "pass")
        self.assertEqual(self.ask("Edit", file_path=str(other / "x.md"), cwd=other), "pass")         # a session that lives there

    def test_a_refusal_is_kept_in_the_repository_of_the_session(self):
        import os, pre_tool
        other = self.elsewhere()
        os.environ["CLAUDE_PROJECT_DIR"] = str(self.root)
        self.addCleanup(os.environ.pop, "CLAUDE_PROJECT_DIR", None)
        pre_tool.keep({"cwd": str(other), "tool_name": "Bash"}, ("deny", "Blocked: kept where the session lives"))
        pre_tool.keep({"cwd": str(self.dir), "tool_name": "Bash"}, ("deny", "Blocked: from a folder that is no repository"))
        log = (self.root / ".git/harness/stopped.jsonl").read_text(encoding="utf-8")
        self.assertIn("kept where the session lives", log)
        self.assertIn("no repository", log)

    def test_the_reading_lists_no_file_that_is_gone(self):
        import common, phase
        self.write("src/gone.py", "y = 1\n")
        sh(self.root, "git", "add", "-A")
        sh(self.root, "git", "commit", "-qm", "before")
        self.phase_done()
        (self.root / "src/gone.py").unlink()
        risky = phase.risky(self.root, common.load_config(self.root), phase.load(self.root))
        self.assertIn("src/app.py", risky)
        self.assertNotIn("src/gone.py", risky)

    def test_the_push_of_another_repository_says_why_it_asks(self):
        import phase, pre_tool
        other = self.elsewhere()
        phase.save(other, {"task": "t", "lane": "fix", "stage": "closed", "n": 1, "base": "", "closed": {
            "head": sh(other, "git", "rev-parse", "HEAD").strip(), "print": phase.fingerprint(other, __import__("common").load_config(other))}})
        r = pre_tool.decide({"tool_name": "Bash", "cwd": str(self.root), "tool_input": {"command": "cd %s && git push -u origin feature/y" % other.as_posix()}})
        self.assertEqual(r[0], "ask", r)
        self.assertIn("another repository", r[1])
        self.assertNotIn("you said something else", r[1])

    def test_a_command_that_ends_in_nothing_does_not_break_the_guard(self):
        self.assertEqual(self.ask("Bash", command='T=$(mktemp -d); cd "$T"; cat > E2E.cs <<\'E\'\nclass A {}\nE'), "pass")
        import shell
        self.assertEqual(shell.program([]), "")

    def test_the_personal_test_command_replaces_the_one_of_the_team(self):
        import json, common
        (self.root / ".claude/harness.json").write_text(json.dumps({"deny_paths": [], "test_command": ["a", "b"]}), encoding="utf-8")
        self.assertEqual(common.load_config(self.root)["test_command"], ["a", "b"])
        (self.root / ".claude/harness.local.json").write_text(json.dumps({"test_command": ["c"]}), encoding="utf-8")
        self.assertEqual(common.load_config(self.root)["test_command"], ["c"])

    def test_a_push_before_any_phase_says_where_the_work_is(self):
        import common, phase
        self.flow("explore", "Fix x", "--lane", "fix")
        why = phase.why_not_push(self.root, common.load_config(self.root))
        self.assertIn("plan", why)
        self.assertNotIn("not closed", why)

    def test_leaving_a_branch_with_an_open_flow_asks(self):
        self.assertEqual(self.ask("Bash", command="git switch -c feature/z"), "pass")
        self.flow("explore", "Fix x", "--lane", "fix")
        self.assertEqual(self.ask("Bash", command="git switch -c feature/z"), "ask")
        self.assertEqual(self.ask("Bash", command="git checkout -b feature/z"), "ask")
        self.assertEqual(self.ask("PowerShell", command="git switch main"), "ask")
        self.assertEqual(self.ask("Bash", command="git checkout -- src/app.py"), "pass")

    def test_an_agent_hears_at_once_about_a_shell_change_outside_its_role(self):
        base = {"agent_id": "t1", "agent_type": "harness:test-writer", "session_id": "s", "cwd": str(self.root)}
        hook("subagent.py", dict(base, hook_event_name="SubagentStart"))
        self.write("src/app.py", "x = 5\n")
        _, out, _ = hook("redact.py", dict(base, hook_event_name="PostToolUse", tool_name="Bash",
                                           tool_input={"command": "sed -i s/1/5/ src/app.py"}, tool_response={"stdout": ""}))
        self.assertIn("outside your role", json.dumps(out))
        self.assertIn("src/app.py", json.dumps(out))
        self.write("src/app.py", "x = 1\n")
        _, out, _ = hook("redact.py", dict(base, hook_event_name="PostToolUse", tool_name="Bash",
                                           tool_input={"command": "ls"}, tool_response={"stdout": ""}))
        self.assertNotIn("outside your role", json.dumps(out))


class Merchants(Repo):
    config = {"deny_paths": [], "production_markers": ["db-prod.corp.example"], "database_ok": ["devbox"],
              "personal_patterns": [r"\bACC-\d{6}\b"]}

    def clean(self, text):
        import common, secrets_rules
        return secrets_rules.redact(text, common.load_config(self.root))

    def test_tax_ids_and_what_the_repository_names_are_hidden(self):
        text, kinds = self.clean("ein 12-3456789, account ACC-123456, order 12-34567, ssn " + FAKE["ssn"])
        self.assertNotIn("12-3456789", text)
        self.assertNotIn("ACC-123456", text)
        self.assertNotIn(FAKE["ssn"], text)
        self.assertIn("order 12-34567", text)
        self.assertEqual(sorted(kinds), ["ein", "personal", "ssn"])
        _, out, _ = hook("redact.py", {"hook_event_name": "PostToolUse", "tool_name": "Bash", "cwd": str(self.root),
                                       "tool_input": {"command": "x"}, "tool_response": {"stdout": "row ACC-123456"}})
        self.assertNotIn("ACC-123456", json.dumps(out))

    def test_a_query_asks_unless_the_database_is_known_to_be_free_of_real_data(self):
        for cmd in ("sqlcmd -S shared-dev -Q \"select Id from Merchants\"", "psql -h shared-dev -c 'select 1'",
                    "bcp Loans.dbo.Merchants out m.txt -S shared-dev"):
            self.assertEqual(self.ask("Bash", command=cmd), "ask", cmd)
        self.assertEqual(self.ask("PowerShell", command="Invoke-Sqlcmd -ServerInstance shared-dev -Query 'select 1'"), "ask")
        for cmd in ("sqlcmd -S localhost -Q \"select 1\"", "sqlcmd -S devbox,1433 -Q \"select 1\"", "psql -h 127.0.0.1 -c 'select 1'",
                    "sqlcmd -S \"(localdb)\\x\" -Q \"select 1\""):
            self.assertEqual(self.ask("Bash", command=cmd), "pass", cmd)
        self.assertEqual(self.ask("Bash", command="sqlcmd -S db-prod.corp.example -Q \"select 1\""), "deny")
        import pre_tool
        r = pre_tool.decide({"tool_name": "PowerShell", "cwd": str(self.root),
                             "tool_input": {"command": "Invoke-Sqlcmd -ServerInstance dev-sql01 -Query 'select 1'"}})
        self.assertIn("'dev-sql01'", r[1])
        for cmd in ('sqlcmd -S localhost -s "," -h -1 -W -Q "select * from Merchants"', "psql -H -c 'select * from t'",
                    'sqlcmd -Q "select * from Merchants"'):
            self.assertEqual(self.ask("Bash", command=cmd), "pass", cmd)
        self.assertEqual(self.ask("Bash", command="cat *"), "deny")       # outside a query, the star still finds .env


def load_tests(loader, tests, pattern):
    """Only the tests written here: the classes above borrow the scaffolding of other files, not their tests."""
    import unittest
    suite = unittest.TestSuite()
    for cls in (SharedBranchInGit, GitFolders, Locked, Merchants):
        suite.addTests(cls(name) for name in vars(cls) if name.startswith("test_"))
    return suite
