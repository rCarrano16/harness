"""One command puts the harness in a repository, and does not call it ready unless each part was seen working."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from helpers import FAKE, KIT, Repo, sh
import install
import worktree

PAGE = """# App

One line.

## Commands
- All tests: `python -m pytest`

## Read line by line
- Money: `src/app.py`

## Known traps
- x starts at one (`src/app.py:1` `x = 1`)
"""
PLUGIN = "harness@engineering"


class Clean(Repo):
    """A small repository with nothing to worry about, and a stand-in for the claude command."""
    files = {"README.md": "# app\n", "src/app.py": "x = 1\n", ".gitignore": "build/\n",
             "tests/test_app.py": "import unittest\n\nclass T(unittest.TestCase):\n    def test(self): pass\n",
             "requirements.txt": "pytest\n"}
    config = None

    def setUp(self):
        super().setUp()
        self.calls, self.page, self.logged, self.markets, self.refuse, self.proof = [], PAGE, True, [], "", 0
        home = self.dir / "home"
        home.mkdir()
        gone = [k for k in os.environ if install.TOUCHES.match(k)]
        env = {k: v for k, v in os.environ.items() if k not in gone + ["CLAUDECODE", "HARNESS_AGENT", "VIRTUAL_ENV"]}
        env.update(HARNESS_RECORDS=str(self.dir / "records"), CLAUDE_CONFIG_DIR=str(home))
        for p in (mock.patch.dict(os.environ, env, clear=True), mock.patch.object(install, "claude", self.claude),
                  mock.patch.object(install, "proof", lambda root, sid: (self.proof, "FAIL x" if self.proof else "")),
                  mock.patch.object(install, "company", lambda: [])):
            p.start()
            self.addCleanup(p.stop)
        self.tests = [sys.executable, "-B", "-m", "unittest", "discover", "-s", "tests"]
        p = mock.patch.object(install, "detect_tests", lambda root, files: [self.tests])
        p.start()
        self.addCleanup(p.stop)

    def claude(self, cwd, *args, text=None, limit=0):
        self.calls.append(args)
        out = lambda o: (0, json.dumps(o))
        if args[:1] == ("--version",):
            return 0, "2.1.356 (Claude Code)"
        if args[:2] == ("auth", "status"):
            return out({"loggedIn": self.logged})
        if args[:3] == ("plugin", "marketplace", "list"):
            return out(self.markets)
        if args[:3] == ("plugin", "marketplace", "add"):
            self.markets.append({"name": "engineering", "source": "directory", "path": args[3], "installLocation": args[3]})
            return 0, "added"
        if args[:2] == ("plugin", "install"):
            if self.refuse:
                return 1, self.refuse
            f = Path(cwd) / ".claude/settings.local.json"
            s = json.loads(f.read_text(encoding="utf-8"))
            s["enabledPlugins"] = {PLUGIN: True}
            f.write_text(json.dumps(s), encoding="utf-8")
            return 0, "installed"
        if args[:2] == ("plugin", "list"):
            f = Path(cwd) / ".claude/settings.local.json"
            on = f.is_file() and (json.loads(f.read_text(encoding="utf-8")).get("enabledPlugins") or {}).get(PLUGIN, False)
            return out([{"id": PLUGIN, "enabled": bool(on), "scope": "local"}])
        if "-p" in args:
            return out({"session_id": "s1", "is_error": False, "result": "done" if text.startswith("/") else self.page, "total_cost_usd": 0.1})
        raise AssertionError(args)

    def install(self, *args):
        lines = []
        code = install.run([str(self.root), *args], say=lines.append)
        return code, "\n".join(lines)

    def sessions(self):
        return [a for a in self.calls if "-p" in a]

    def cfg(self):
        return json.loads((self.root / ".claude/harness.local.json").read_text(encoding="utf-8"))


class Install(Clean):
    def test_a_clean_repository_ends_ready_with_no_question(self):
        code, out = self.install()
        self.assertEqual(code, 0, out)
        self.assertIn("READY", out)
        self.assertNotIn("NOT READY", out)
        self.assertEqual(self.cfg()["test_command"], self.tests)
        self.assertEqual((self.root / "CLAUDE.local.md").read_text(encoding="utf-8"), PAGE)
        self.assertIn("src/app.py", out)                            # the sensitive places are in the report
        self.assertEqual(sh(self.root, "git", "status", "--porcelain"), "")
        self.assertEqual((self.root / ".gitignore").read_text(encoding="utf-8"), "build/\n")
        self.assertIn("CLAUDE.local.md", (self.root / ".git/info/exclude").read_text(encoding="utf-8"))

    def test_the_sessions_use_a_middle_model_unless_the_person_names_another(self):
        self.install()
        for call in self.sessions():
            self.assertEqual(call[call.index("--model") + 1], "sonnet", call)

    def test_the_person_can_name_the_model(self):
        (self.root / "CLAUDE.local.md").unlink(missing_ok=True)
        self.install("--model", "opus")
        self.assertTrue(self.sessions())
        for call in self.sessions():
            self.assertEqual(call[call.index("--model") + 1], "opus", call)

    def test_the_marketplace_is_this_very_folder(self):
        self.install()
        self.assertIn(("plugin", "marketplace", "add", str(KIT)), self.calls)

    def test_the_second_run_calls_no_model_to_write_and_changes_nothing(self):
        self.install()
        page = self.root / "CLAUDE.local.md"
        page.write_text(PAGE + "- mine\n", encoding="utf-8")
        before, self.calls = self.cfg(), []
        code, out = self.install()
        self.assertEqual(code, 0, out)
        self.assertEqual(len(self.sessions()), 1)                   # only the live proof
        self.assertEqual((self.cfg(), page.read_text(encoding="utf-8")), (before, PAGE + "- mine\n"))

    def test_the_guards_not_seen_working_is_not_ready(self):
        self.proof = 1
        code, out = self.install()
        self.assertEqual(code, 1)
        self.assertIn("NOT READY", out)

    def test_the_writer_can_only_read(self):
        self.install()
        writer = self.sessions()[0]
        self.assertEqual(writer[writer.index("--tools") + 1], "Read,Grep,Glob")

    def test_a_page_with_a_wrong_line_is_shown_and_a_bad_page_is_not_kept(self):
        self.page = PAGE.replace("`x = 1`", "`y = 9`")
        code, out = self.install()
        self.assertEqual(code, 0, out)
        self.assertIn("src/app.py:1", out)
        (self.root / "CLAUDE.local.md").unlink()
        self.page = "I could not do it."
        code, out = self.install()
        self.assertEqual(code, 1)
        self.assertFalse((self.root / "CLAUDE.local.md").exists())

    def test_words_around_the_page_do_not_enter_it(self):
        self.page = "Here it is:\n\n```markdown\n" + PAGE + "```\n"
        self.install()
        self.assertEqual((self.root / "CLAUDE.local.md").read_text(encoding="utf-8"), PAGE)

    def test_a_file_of_this_kind_that_git_tracks_is_never_written(self):
        (self.root / "CLAUDE.local.md").write_text("team", encoding="utf-8")
        sh(self.root, "git", "add", "-f", "CLAUDE.local.md")
        code, out = self.install()
        self.assertEqual(code, 1)
        self.assertEqual(self.calls, [])
        self.assertFalse((self.root / ".claude").exists())

    def test_work_in_progress_stays_as_it_was(self):
        (self.root / "src/app.py").write_text("x = 3\n", encoding="utf-8")
        self.page = PAGE.replace("x = 1", "x = 3")
        code, out = self.install()
        self.assertEqual(code, 0, out)
        self.assertEqual(sh(self.root, "git", "status", "--porcelain").strip(), "M src/app.py")

    def test_tests_that_change_a_tracked_file_are_reported(self):
        self.tests = [sys.executable, "-c", "open('README.md','a').write('x')"]
        code, out = self.install()
        self.assertEqual(code, 1)
        self.assertIn("README.md", out)

    def test_not_logged_in_stops_before_any_session(self):
        self.logged = False
        code, out = self.install()
        self.assertEqual((code, self.sessions()), (1, []))

    def test_a_worktree_is_sent_to_the_main_folder(self):
        sh(self.root, "git", "worktree", "add", "-q", "-b", "w", str(self.dir / "w"))
        with self.assertRaises(SystemExit) as e:
            install.run([str(self.dir / "w")], say=lambda s: None)
        self.assertIn(self.root.name, str(e.exception))


class Secrets(Clean):
    files = dict(Clean.files, **{"src/key.py": "k = '%s'\n" % FAKE["aws"]})

    def test_a_secret_stops_before_the_model_and_the_guards_stay(self):
        code, out = self.install()
        self.assertEqual((code, self.sessions()), (1, []))
        self.assertIn("src/key.py", out)
        self.assertNotIn(FAKE["aws"], out)
        self.assertIn("src/key.py", self.cfg()["deny_paths"])

    def test_the_person_goes_on_and_every_run_looks_again(self):
        self.assertEqual(self.install("--reviewed", "--no-tests")[0], 0)
        self.assertEqual(self.install()[0], 1)

    def test_a_session_cannot_give_the_answers_of_the_person(self):
        with mock.patch.dict(os.environ, CLAUDECODE="1"):
            for a in (["--reviewed"], ["--no-tests"], ["--test-command", "python -m pytest"]):
                with self.assertRaises(SystemExit):
                    self.install(*a)
        self.assertEqual(self.calls, [])

    def test_a_secret_only_in_the_history_also_stops(self):
        sh(self.root, "git", "rm", "-q", "src/key.py")
        sh(self.root, "git", "commit", "-qm", "out")
        code, out = self.install()
        self.assertEqual((code, self.sessions()), (1, []))


class Tests(Clean):
    def ask(self, *args):
        """Tests that could reach something real are not run without a word of the person."""
        ran = self.dir / "ran"
        self.tests = [sys.executable, "-c", "open(r'%s','w')" % ran]
        code, out = self.install(*args)
        return code, out, ran.exists()

    def test_signs_that_a_test_may_reach_something_real(self):
        for name, text in (("src/A.csproj", "<Project><UserSecretsId>x</UserSecretsId></Project>"),
                           ("docker-compose.yml", "services:\n  db:\n    image: postgres:16\n"),
                           ("tests/App.IntegrationTests/a.txt", "x"), ("e2e/a.txt", "x"), (".env", "A=1"),
                           ("src/c.py", "H = 'sql-prod.corp.example'\n")):
            with self.subTest(name):
                f = self.root / name
                f.parent.mkdir(parents=True, exist_ok=True)
                f.write_text(text, encoding="utf-8")
                code, out, ran = self.ask()
                self.assertEqual((code, ran), (1, False), out)
                self.assertIn("--test-command", out)
                f.unlink()
        for var in ("ConnectionStrings__Main", "DATABASE_URL", "AWS_PROFILE", "AZURE_CLIENT_ID", "ARM_TENANT_ID", "GOOGLE_APPLICATION_CREDENTIALS"):
            with self.subTest(var), mock.patch.dict(os.environ, {var: "x"}):
                code, out, ran = self.ask()
                self.assertEqual((code, ran), (1, False), out)
                self.assertIn(var.upper(), out.upper())

    def test_a_connection_with_no_password_to_a_shared_database(self):
        sql = '{"ConnectionStrings": {"Main": "%s;Database=X;Integrated Security=True"}}'
        for name, text, host in (("src/appsettings.Development.json", sql % "Server=dev-sql01", "dev-sql01"),
                                 ("src/appsettings.json", sql % "Data Source=tcp:x1.database.windows.net,1433", "x1.database.windows.net"),
                                 ("src/a.config", '<add connectionString="Server=dev-sql02\\\\INST;Trusted_Connection=yes" />', "dev-sql02"),
                                 ("conf/app.yaml", "url: postgres://dev-pg.corp.example/x\n", "dev-pg.corp.example"),
                                 ("conf/app.ini", "[db]\ndb_host = dev-my01\n", "dev-my01"),
                                 ("src/settings.py", "D = 'DRIVER={ODBC};SERVER=dev-sql03;DATABASE=X'\n", "dev-sql03"),
                                 ("build/appsettings.json", sql % "Server=dev-sql04", "dev-sql04")):      # git ignores this one
            with self.subTest(name):
                f = self.root / name
                f.parent.mkdir(parents=True, exist_ok=True)
                f.write_text(text, encoding="utf-8")
                code, out, ran = self.ask()
                self.assertEqual((code, ran), (1, False), out)
                self.assertIn("%s connects to %s" % (name, host), out)
                f.unlink()

    def test_a_connection_to_this_machine_or_a_blank_is_fine(self):
        (self.root / "conf").mkdir()
        for n, at in enumerate(("localhost", "127.0.0.1,1433", "(localdb)\\\\mssqllocaldb", ".", ".\\\\SQLEXPRESS", "host.docker.internal", "tcp:localhost", "${DB}", "<server>")):
            (self.root / ("conf/%d.json" % n)).write_text('{"c": "Server=%s;Database=X;Trusted_Connection=yes"}' % at, encoding="utf-8")
        (self.root / "conf/a.yml").write_text("a: redis://localhost:6379/0\nb: postgres://u@127.0.0.1/x\n", encoding="utf-8")
        (self.root / "docs.md").write_text("Server=dev-sql01;Database=X", encoding="utf-8")
        code, out, ran = self.ask()
        self.assertEqual((code, ran), (0, True), out)

    def test_python_in_the_answer_is_the_one_of_the_repository(self):
        with mock.patch.object(install, "python_of", lambda root: sys.executable):
            self.assertEqual(self.install("--test-command", "python -c pass")[0], 0)
        self.assertEqual(self.cfg()["test_command"], [sys.executable, "-c", "pass"])

    def test_the_person_gives_the_command_or_says_there_is_none(self):
        (self.root / ".env").write_text("A=1", encoding="utf-8")
        self.assertEqual(self.install("--no-tests")[0], 0)
        self.assertEqual(self.install()[0], 0)                      # answered once
        self.assertNotIn("test_command", self.cfg())
        code, out = self.install("--test-command", '"%s" -c "import os; assert os.environ[\'CI\'] == \'1\'"' % sys.executable)
        self.assertEqual(code, 0, out)
        self.assertEqual(self.cfg()["test_command"][:2], [sys.executable, "-c"])

    def test_old_failures_with_a_name_do_not_stop_but_a_runner_that_does_not_run_does(self):
        self.tests = [sys.executable, "-c", "print('FAILED tests/test_app.py::test_a - x'); raise SystemExit(1)"]
        code, out = self.install()
        self.assertEqual(code, 0, out)
        self.assertIn("tests/test_app.py::test_a", out)
        self.assertEqual(self.cfg()["test_command"], self.tests)
        (self.root / ".claude/harness.local.json").unlink()
        self.tests = [sys.executable, "-c", "raise SystemExit('No module named pytest')"]
        code, out = self.install()
        self.assertEqual(code, 1)
        self.assertNotIn("test_command", self.cfg())


class Detect(unittest.TestCase):
    def found(self, files):
        with tempfile.TemporaryDirectory() as d:
            for n, t in files.items():
                (Path(d) / n).parent.mkdir(parents=True, exist_ok=True)
                (Path(d) / n).write_text(t, encoding="utf-8")
            with mock.patch.dict(os.environ, {"VIRTUAL_ENV": ""}):
                return install.detect_tests(Path(d), sorted(files)), install.detect_format(Path(d), lambda x: True)

    def test_the_runner_comes_from_the_repository(self):
        self.assertEqual(self.found({"requirements.txt": "pytest==8\n", "tests/test_a.py": ""})[0], [["python", "-m", "pytest"]])
        self.assertEqual(self.found({"package.json": '{"scripts":{"test":"vitest"}}'})[0], [["npm", "test"]])
        self.assertEqual(self.found({"package.json": '{"scripts":{"test":"echo \\"Error: no test specified\\" && exit 1"}}'})[0], [])
        self.assertEqual(self.found({"A.sln": "", "t/A.Tests.csproj": ""})[0], [["dotnet", "test", "A.sln"]])
        self.assertEqual(self.found({"A.sln": "", "B.sln": "", "t/A.Tests.csproj": ""})[0], [])
        self.assertEqual(self.found({"tests/test_a.py": ""})[0], [])

    def test_a_formatter_only_when_the_repository_uses_it(self):
        self.assertEqual(self.found({"a.py": ""})[1], [])
        self.assertEqual(self.found({"pyproject.toml": "[tool.ruff.format]\nquote-style='double'\n"})[1], ["*.py: ruff format {file}"])
        self.assertEqual(self.found({"pyproject.toml": "[tool.ruff]\nline-length=100\n"})[1], [])
        self.assertEqual(self.found({"pyproject.toml": "[tool.black]\n"})[1], ["*.py: black -q {file}"])


class Owner(Clean):
    files = dict(Clean.files, **{".claude/commands/start-session.md": "mine"})

    def test_a_repository_with_its_own_session_commands_asks_which_record_to_use(self):
        code, out = self.install()
        self.assertEqual((code, self.sessions()), (1, []))
        self.assertIn("--record-dir", out)
        log = self.dir / "log"
        log.mkdir()
        self.assertEqual(self.install("--record-dir", str(log))[0], 0)
        self.assertEqual(self.cfg()["record_dir"], log.as_posix())
        self.assertEqual(self.install()[0], 0)                      # answered once

    def test_or_the_record_of_the_harness(self):
        self.assertEqual(self.install("--own-record")[0], 0)
        self.assertEqual(self.install()[0], 0)


class Company(Clean):
    def test_what_the_company_turned_off_is_not_worked_around(self):
        for key, effect in (("allowManagedHooksOnly", "x"), ("disableAllHooks", "x"), ("enabledPlugins", "this plugin is turned off by the company")):
            with self.subTest(key), mock.patch.object(install, "company", lambda: [(key, "C:/managed.json", effect)]):
                code, out = self.install()
                self.assertEqual((code, self.sessions()), (1, []))
                self.assertIn("company", out)
                self.assertNotIn(("plugin", "install"), [c[:2] for c in self.calls])

    def test_hooks_only_from_the_company_are_fine_when_it_turned_this_plugin_on(self):
        rows = [("allowManagedHooksOnly", "m", "x"), ("enabledPlugins", "m", "this plugin is turned on by the company")]
        with mock.patch.object(install, "company", lambda: rows):
            self.assertEqual(self.install()[0], 0)

    def test_an_install_the_company_refuses_says_what_to_ask(self):
        self.refuse = "blocked by policy"
        with mock.patch.object(install, "company", lambda: [("strictKnownMarketplaces", "m", "x")]):
            code, out = self.install()
        self.assertEqual((code, self.sessions()), (1, []))
        self.assertIn("ask", out.lower())

    def test_the_name_used_by_another_source_is_not_taken_over(self):
        self.markets = [{"name": "engineering", "source": "github", "repo": "other/x", "installLocation": str(self.dir / "other")}]
        code, out = self.install()
        self.assertEqual((code, self.sessions()), (1, []))


class Worktrees(Clean):
    def add(self, name):
        sh(self.root, "git", "worktree", "add", "-q", "-b", name, str(self.dir / name))
        return self.dir / name

    def on(self, tree):
        f = tree / ".claude/settings.local.json"
        return f.is_file() and json.loads(f.read_text(encoding="utf-8")).get("enabledPlugins", {}).get(PLUGIN, False)

    def test_a_worktree_made_later_has_the_guards_and_one_made_before_gets_them(self):
        old = self.add("old")
        code, out = self.install()
        self.assertEqual(code, 0, out)
        self.assertTrue(self.on(old))
        new = self.add("new")
        self.assertTrue(self.on(new))
        self.assertTrue((new / "CLAUDE.local.md").is_file())
        self.assertEqual(sh(new, "git", "status", "--porcelain"), "")

    def test_running_again_brings_the_changes_and_keeps_what_is_only_there(self):
        self.install()
        tree = self.add("w")
        mine = tree / ".claude/settings.local.json"
        s = json.loads(mine.read_text(encoding="utf-8"))
        s["permissions"]["allow"] = ["Bash(ls)"]
        s["enabledPlugins"][PLUGIN] = False
        mine.write_text(json.dumps(s), encoding="utf-8")
        code, out = self.install()
        self.assertEqual(code, 0, out)
        self.assertIn("w", [l for l in out.splitlines() if "worktree" in l and "updated" in l][0])
        self.assertTrue(self.on(tree))
        self.assertEqual(json.loads(mine.read_text(encoding="utf-8"))["permissions"]["allow"], ["Bash(ls)"])
        self.assertNotIn("updated", self.install()[1])

    def test_a_switch_of_branch_copies_nothing_and_an_old_hook_still_runs(self):
        hook = self.root / ".git/hooks/post-checkout"
        hook.parent.mkdir(exist_ok=True)
        hook.write_text("#!/bin/sh\necho ran >> \"%s\"\n" % (self.dir / "old.txt").as_posix(), encoding="utf-8", newline="\n")
        os.chmod(hook, 0o755)
        self.install()
        tree = self.add("w")
        (tree / "CLAUDE.local.md").unlink()
        sh(tree, "git", "switch", "-qc", "other")
        self.assertFalse((tree / "CLAUDE.local.md").exists())
        self.assertEqual((self.dir / "old.txt").read_text().split(), ["ran", "ran"])

    def test_broken_settings_never_stop_git(self):
        self.install()
        (self.root / ".claude/settings.local.json").write_text("{", encoding="utf-8")
        self.add("w")                                               # sh fails if git does

    def test_hooks_kept_in_the_repository_are_not_written(self):
        (self.root / "hooks").mkdir()
        sh(self.root, "git", "config", "core.hooksPath", "hooks")
        code, out = self.install()
        self.assertEqual(list((self.root / "hooks").iterdir()), [])
        self.assertIn("post-checkout", out)


if __name__ == "__main__":
    unittest.main()
