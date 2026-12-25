import json
import subprocess
import sys
import unittest

from helpers import FAKE, KIT, Repo, hook, sh


def msg(i, ts, model="claude-sonnet-5-5", out=1000, **u):
    usage = dict({"input_tokens": 1000, "cache_creation_input_tokens": 0, "cache_read_input_tokens": 0, "output_tokens": out}, **u)
    return json.dumps({"type": "assistant", "timestamp": ts, "message": {"id": i, "model": model, "usage": usage}})


class Subagent(Repo):
    def ev(self, name, agent, **kw):
        return hook("subagent.py", dict({"hook_event_name": name, "agent_id": "a1", "agent_type": "harness:" + agent,
                                         "session_id": "s1", "cwd": str(self.root)}, **kw))[1]

    def run_agent(self, agent, work, **kw):
        self.assertIsNone(self.ev("SubagentStart", agent))
        work()
        return self.ev("SubagentStop", agent, **kw)

    def test_change_through_the_shell_is_caught(self):
        out = self.run_agent("implementer", lambda: (self.root / "tests/test_app.py").write_text("def test(): assert True\n"))
        self.assertEqual(out["decision"], "block")
        self.assertIn("tests/test_app.py", out["reason"])

    def test_files_left_by_a_test_run_do_not_count(self):
        def work():
            (self.root / "src/__pycache__").mkdir()
            (self.root / "src/__pycache__/app.cpython-312.pyc").write_bytes(b"x")
        self.assertIsNone(self.run_agent("test-writer", work))

    def test_committed_change_is_caught(self):
        def work():
            (self.root / "tests/test_app.py").write_text("def test(): assert 1\n")
            sh(self.root, "git", "commit", "-qam", "sneaky")
        self.assertEqual(self.run_agent("implementer", work)["decision"], "block")

    def test_own_work_passes_and_old_changes_do_not_count(self):
        (self.root / "tests/test_app.py").write_text("def test(): assert 2\n")        # was there before the agent
        self.assertIsNone(self.run_agent("implementer", lambda: (self.root / "src/app.py").write_text("x = 2\n")))

    def test_second_stop_is_recorded_not_looped(self):
        out = self.run_agent("reviewer", lambda: (self.root / "src/app.py").write_text("x = 3\n"), stop_hook_active=True)
        self.assertIsNone(out)
        self.assertIn("src/app.py", (self.root / ".git/harness/violations.jsonl").read_text())

    def test_report_is_refused_until_undone(self):
        give = lambda: self.ask("SubagentHandback", agent="implementer", message="done")
        self.ev("SubagentStart", "implementer")
        self.assertEqual(give(), "pass")
        old = (self.root / "tests/test_app.py").read_text()
        (self.root / "tests/test_app.py").write_text("def test(): assert 3\n")
        self.assertEqual(give(), "deny")
        (self.root / "tests/test_app.py").write_text(old)
        self.assertEqual(give(), "pass")
        self.assertIsNone(self.ev("SubagentStop", "implementer"))
        self.assertFalse((self.root / ".git/harness/violations.jsonl").exists())

    def test_stubborn_agent_is_reported_to_the_main_session(self):
        self.ev("SubagentStart", "implementer")
        (self.root / "tests/test_app.py").write_text("def test(): assert 3\n")
        self.assertEqual([self.ask("SubagentHandback", agent="implementer", message="x") for _ in range(3)], ["deny", "deny", "pass"])
        self.assertIsNone(self.ev("SubagentStop", "implementer"))
        out = hook("subagent.py", {"hook_event_name": "PostToolUse", "tool_name": "Agent", "cwd": str(self.root), "tool_response": {"agentId": "a1"}})[1]
        self.assertIn("tests/test_app.py", out["hookSpecificOutput"]["additionalContext"])

    def test_an_agent_whose_start_was_not_seen_is_not_taken_as_checked(self):
        out = self.ev("SubagentStop", "implementer")
        self.assertIn("was not checked", out["systemMessage"])           # the person sees it
        out = hook("subagent.py", {"hook_event_name": "PostToolUse", "tool_name": "Agent", "cwd": str(self.root), "tool_response": {"agentId": "a1"}})[1]
        self.assertIn("was not checked", out["hookSpecificOutput"]["additionalContext"])
        self.assertIsNone(self.ev("SubagentStop", "other", agent_id="a2"))   # an agent with no role here has nothing to check


class Cost(Repo):
    def test_the_advisor_model_is_counted(self):
        import runlog
        f = self.dir / "t.jsonl"
        line = msg("m1", "2027-01-01T10:00:00Z", iterations=[
            {"type": "message", "input_tokens": 1000, "output_tokens": 1000},
            {"type": "advisor_message", "model": "claude-fable-5-2", "input_tokens": 70000, "output_tokens": 10000}])
        f.write_text(line + "\n" + line)
        out = runlog.summarize(runlog.messages(f))
        self.assertEqual(out["claude-fable-5-2"]["output"], 10000)
        self.assertEqual(out["claude-fable-5-2"]["calls"], 1)
        self.assertEqual(out["claude-sonnet-5-5"]["output"], 1000)

    def test_prices_and_streamed_lines(self):
        import runlog
        f = self.dir / "t.jsonl"
        f.write_text("\n".join([msg("m1", "2027-01-01T10:00:00Z", out=1), msg("m1", "2027-01-01T10:00:01Z", out=1000), "not json",
                                msg("m2", "2027-01-01T10:01:00Z", "claude-mystery-9")]))
        s = runlog.summarize(runlog.messages(f))
        self.assertEqual(s["claude-sonnet-5-5"]["calls"], 1)
        self.assertAlmostEqual(s["claude-sonnet-5-5"]["usd"], (1000 * 2 + 1000 * 10) / 1e6)
        self.assertIsNone(s["claude-mystery-9"]["usd"])

    def test_cache_and_long_prompt(self):
        import runlog
        u = {"input_tokens": 0, "output_tokens": 0, "cache_read_input_tokens": 50_000, "cache_creation_input_tokens": 30_000,
             "cache_creation": {"ephemeral_1h_input_tokens": 10_000, "ephemeral_5m_input_tokens": 20_000}}
        self.assertAlmostEqual(runlog.price("claude-opus-5-5", u), (50_000 * .2 + 20_000 * 5 + 10_000 * 8) / 1e6)
        self.assertAlmostEqual(runlog.price("claude-haiku-5-5", dict(u, cache_read_input_tokens=200_000)),
                               (200_000 * .05 + 20_000 * .625 + 10_000 * 1) / 1e6)
        self.assertAlmostEqual(runlog.price("claude-opus-5-5", dict(u, speed="fast")), 2 * runlog.price("claude-opus-5-5", u))
        for new, old in (("claude-opus-5-6", "claude-opus-5-5"), ("claude-sonnet-5-6", "claude-sonnet-5-5")):      # not the older price of the prefix
            self.assertAlmostEqual(runlog.price(new, u), runlog.price(old, u))

    def test_by_stage(self):
        st = self.root / ".git/harness"
        st.mkdir()
        (st / "stages.jsonl").write_text(json.dumps({"session": "s1", "ts": "2027-01-01T10:05:00Z", "task": "T1", "stage": "plan"}) + "\n")
        t = self.dir / "t.jsonl"
        t.write_text("\n".join([msg("m1", "2027-01-01T10:00:00Z"), msg("m2", "2027-01-01T10:06:00Z"), msg("m3", "2027-01-01T10:08:00Z")]))
        d = {"hook_event_name": "Stop", "session_id": "s1", "cwd": str(self.root), "transcript_path": str(t)}
        for _ in range(2):                                             # a second stop must not double the cost
            self.assertEqual(hook("log_run.py", d)[0], 0)
        hook("subagent.py", dict(d, hook_event_name="SubagentStop", agent_id="a9", agent_type="harness:explorer", agent_transcript_path=str(t)))
        rows = json.loads(sh(self.root, sys.executable, str(KIT / "scripts/cost.py"), ".", "--json"))
        main = {(r["stage"], r["calls"]) for r in rows if r["agent"] == "main"}
        self.assertEqual(main, {("unmarked", 1), ("plan", 2)})
        self.assertEqual(sum(r["agent"] == "explorer" for r in rows), 1)


class FirstContact(Repo):
    config = None

    def scan(self, *args):
        r = subprocess.run([sys.executable, str(KIT / "scripts/first_contact.py"), str(self.root), "--json", str(self.dir / "o.json"), *args],
                           capture_output=True, text=True, encoding="utf-8")
        return r, json.loads((self.dir / "o.json").read_text())

    def test_finds_places_and_never_prints_values(self):
        (self.root / "src/old.cs").write_text('var k = "%s";\n' % FAKE["aws"], encoding="utf-16")
        (self.root / "src/p.py").write_text("H = 'sql-prod.corp.example'\nSSN = '%s'\n" % FAKE["ssn"])
        r, out = self.scan()
        kinds = {(f["kind"], f["file"]) for f in out["findings"]}
        for want in (("connection-password", "src/Web/Web.config"), ("aws-key", "src/old.cs"), ("ssn", "src/p.py"),
                     ("data file", "data/customers.csv"), ("sensitive file name", ".env")):
            self.assertIn(want, kinds)
        self.assertEqual(r.returncode, 1)
        self.assertIn("sql-prod", out["proposal"]["production_markers"])
        for v in ("Sup3r", FAKE["aws"], FAKE["ssn"]):
            self.assertNotIn(v, r.stdout + json.dumps(out))

    def test_history(self):
        (self.root / "k.txt").write_text(FAKE["gh"])
        sh(self.root, "git", "add", "k.txt")
        sh(self.root, "git", "commit", "-qm", "oops")
        sh(self.root, "git", "rm", "-q", "k.txt")
        sh(self.root, "git", "commit", "-qm", "hide")
        self.assertNotIn("k.txt", json.dumps(self.scan()[1]["findings"]))
        self.assertIn("k.txt", json.dumps(self.scan("--history")[1]["findings"]))


class Setup(Repo):
    config = None

    def setup_repo(self, *args):
        return subprocess.run([sys.executable, str(KIT / "scripts/setup_repo.py"), str(self.root), *args],
                              capture_output=True, text=True, encoding="utf-8")

    def test_personal_mode_changes_nothing_the_team_sees(self):
        r = self.setup_repo()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.setup_repo()
        self.assertEqual(sh(self.root, "git", "status", "--porcelain"), "")
        self.assertEqual(self.ask("Read", file_path="data/customers.csv"), "deny")

    def test_folder_search_needs_the_rules(self):
        for p in (None, "src", str(self.root)):
            self.assertEqual(self.ask("Grep", pattern="x", **({"path": p} if p else {})), "deny")
        self.assertEqual(self.ask("Grep", pattern="x", path="tests"), "pass")
        self.setup_repo()
        self.assertEqual(self.ask("Grep", pattern="x"), "pass")

    def test_worktree_keeps_the_personal_config(self):
        self.setup_repo()
        tree = self.dir / "tree"
        sh(self.root, "git", "worktree", "add", "-q", str(tree), "-b", "feature/w")
        self.assertEqual(self.ask("Read", cwd=tree, file_path="data/customers.csv"), "deny")
        self.assertEqual(self.ask("Bash", cwd=tree, command="cat data/customers.csv"), "deny")

    def test_clear_needs_a_clean_file(self):
        self.assertNotEqual(self.setup_repo("--clear", "src/Web/Web.config").returncode, 0)
        (self.root / "src/Web/Web.config").write_text("<configuration/>")
        self.assertEqual(self.setup_repo().returncode, 0)
        r = self.setup_repo("--clear", "src/Web/Web.config")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.ask("Read", file_path="src/Web/Web.config"), "pass")
        deny = json.loads((self.root / ".claude/settings.local.json").read_text())["permissions"]["deny"]
        self.assertFalse([d for d in deny if "web.config" in d.lower()])
        self.assertIn("Read(**/.env)", deny)

    def test_keeps_existing_settings(self):
        (self.root / ".claude").mkdir()
        (self.root / ".claude/settings.local.json").write_text('{"model": "x", "permissions": {"deny": ["Read(a)"], "allow": ["Read(b)"]}}')
        self.setup_repo()
        s = json.loads((self.root / ".claude/settings.local.json").read_text())
        self.assertEqual((s["model"], s["permissions"]["allow"]), ("x", ["Read(b)"]))
        self.assertIn("Read(a)", s["permissions"]["deny"])


if __name__ == "__main__":
    unittest.main()
