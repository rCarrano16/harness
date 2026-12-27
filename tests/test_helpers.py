"""Doctor, formatter, long conversation and status line."""
import json
import os
import sys
import time
import unittest

from helpers import FAKE, KIT, hook, sh
from test_board import Two


class Small(unittest.TestCase):
    def test_help_only_prints_and_does_nothing_else(self):
        import subprocess, sys
        from helpers import KIT
        for script in ("doctor.py", "stage.py"):
            r = subprocess.run([sys.executable, str(KIT / "scripts" / script), "--help"], capture_output=True, text=True, encoding="utf-8")
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("python %s" % script, r.stdout)
            self.assertNotIn("Traceback", r.stderr)
            self.assertLess(len(r.stdout.splitlines()), 30, script)


class Doctor(Two):
    config = {"deny_paths": []}

    def doctor(self, **env):
        return self.run_("doctor.py", env=dict({"CLAUDE_CODE_SESSION_ID": ""}, **env))

    def setUp(self):
        super().setUp()
        (self.root / ".claude/settings.local.json").write_text(json.dumps({"permissions": {"deny": ["Read(**/.env)"]}}))
        self.ok("git_hook.py", "install")                           # a repository that was set up has the push check

    def test_healthy(self):
        code, out = self.doctor()
        self.assertEqual(code, 2, out)                              # nothing is wrong, and outside a session nothing is proven
        self.assertNotIn("FAIL", out)
        self.assertIn("guard stops a force push", out)

    def event(self, script, name, sid="s9", **data):
        return hook(script, dict({"hook_event_name": name, "session_id": sid, "cwd": str(self.root),
                                 "transcript_path": str(self.dir / "talk.jsonl")}, **data))[1]

    def shell(self, *args, applied=True):
        """A shell call as the tool makes it: the guard, the command unless refused, the check of its output."""
        call = {"tool_name": "Bash", "tool_input": {"command": 'python "C:/a b/scripts/doctor.py" ' + " ".join(args)}}
        r = self.event("pre_tool.py", "PreToolUse", **call)
        if r and r["hookSpecificOutput"]["permissionDecision"] == "deny":
            return "refused"
        out = self.run_("doctor.py", *args, env={"CLAUDE_CODE_SESSION_ID": "s9"})[1]
        r = self.event("redact.py", "PostToolUse", tool_response={"stdout": out}, **call)
        if applied and r and "updatedToolOutput" in r["hookSpecificOutput"]:
            out = r["hookSpecificOutput"]["updatedToolOutput"]["stdout"]
        with open(self.dir / "talk.jsonl", "a", encoding="utf-8") as f:       # what the model received
            f.write(json.dumps({"type": "attachment", "attachment": {"stdout": json.dumps(r)}}) + "\n")
            f.write(json.dumps({"type": "user", "message": {"content": [{"type": "tool_result", "content": out}]}}) + "\n")
        return out

    def test_says_when_no_hook_runs_in_this_session(self):
        code, out = self.doctor(CLAUDE_CODE_SESSION_ID="s9")
        self.assertEqual(code, 1)
        self.assertIn("NO GUARD IS ACTIVE", out)

    def test_every_hook_is_seen_firing(self):
        self.event("context.py", "SessionStart")
        self.assertEqual(self.shell("--probe"), "refused")
        self.assertIn("[REDACTED:aws-key]", self.shell("--sample"))
        self.event("pre_tool.py", "PreToolUse", tool_name="Bash", tool_input={"command": "ls"})
        code, out = self.doctor(CLAUDE_CODE_SESSION_ID="s9")
        self.assertEqual(code, 0, out)
        for what in ("SessionStart", "PreToolUse", "PostToolUse", "a refused call does not run", "a secret in an output is hidden"):
            self.assertIn("ok   live: " + what, out)
        self.assertIn("--   live: SubagentStart", out)
        self.assertIn("NOT SEEN YET: 3", out)
        self.assertNotIn("stopped or asked so far", out)               # the probe is not a stop of real work

    def test_one_dead_hook_is_named(self):
        self.event("context.py", "SessionStart")
        code, out = self.doctor(CLAUDE_CODE_SESSION_ID="s9")
        self.assertEqual(code, 1)
        self.assertIn("ok   live: SessionStart", out)
        self.assertIn("FAIL live: PreToolUse", out)

    def test_a_probe_that_runs_is_a_failure(self):
        for name in ("SessionStart", "UserPromptSubmit"):
            self.event("context.py", name)
        self.event("pre_tool.py", "PreToolUse", tool_name="Bash", tool_input={"command": "ls"})
        code, out = self.run_("doctor.py", "--probe", env={"CLAUDE_CODE_SESSION_ID": "s9"})
        self.assertEqual(code, 1)
        self.assertIn("NOT STOPPED", out)
        code, out = self.doctor(CLAUDE_CODE_SESSION_ID="s9")
        self.assertEqual(code, 1)
        self.assertIn("FAIL live: a refused call does not run", out)

    def test_a_key_the_tool_did_not_hide_is_a_failure_even_if_the_hook_hid_it(self):
        self.event("context.py", "SessionStart")
        self.assertEqual(self.shell("--probe"), "refused")
        self.assertIn("AKIA", self.shell("--sample", applied=False))   # the hook answered and the tool kept the original
        code, out = self.doctor(CLAUDE_CODE_SESSION_ID="s9")
        self.assertEqual(code, 1)
        self.assertIn("FAIL live: a secret in an output is hidden", out)
        self.assertIn("[REDACTED:aws-key]", self.shell("--sample"))    # the last try is the one that counts
        self.assertEqual(self.doctor(CLAUDE_CODE_SESSION_ID="s9")[0], 0)

    def test_without_the_conversation_the_hidden_key_is_not_proven(self):
        self.event("context.py", "SessionStart")
        self.shell("--probe")
        self.shell("--sample")
        (self.dir / "talk.jsonl").unlink()
        code, out = self.doctor(CLAUDE_CODE_SESSION_ID="s9")
        self.assertEqual(code, 2)
        self.assertIn("--   live: a secret in an output is hidden", out)
        self.assertIn("NOT PROVEN: 1", out)

    def test_what_was_not_tried_is_not_called_ok(self):
        self.event("context.py", "SessionStart")
        self.event("pre_tool.py", "PreToolUse", tool_name="Bash", tool_input={"command": "ls"})
        code, out = self.doctor(CLAUDE_CODE_SESSION_ID="s9")
        self.assertEqual(code, 2)
        self.assertIn("--   live: a refused call does not run", out)
        self.assertIn("NOT PROVEN: 3", out)
        code, out = self.doctor()
        self.assertEqual(code, 2)
        self.assertIn("NOT PROVEN", out)
        self.assertIn("--   live: hooks firing", out)      # outside a session nothing can be proven

    def test_an_agent_that_ended_without_a_start_is_a_failure(self):
        self.event("context.py", "SessionStart")
        self.shell("--probe")
        self.shell("--sample")
        self.event("subagent.py", "SubagentStop", agent_id="a1", agent_type="harness:implementer")
        code, out = self.doctor(CLAUDE_CODE_SESSION_ID="s9")
        self.assertEqual(code, 1)
        self.assertIn("FAIL live: SubagentStart", out)
        self.event("subagent.py", "SubagentStart", agent_id="a2", agent_type="harness:implementer")
        self.assertIn("ok   live: SubagentStart", self.doctor(CLAUDE_CODE_SESSION_ID="s9")[1])

    def test_only_the_exact_probe_is_refused(self):
        for cmd in ('grep "doctor.py --probe" README.md', "python doctor.py --probe && ls", "python doctor.py"):
            self.assertIsNone(self.event("pre_tool.py", "PreToolUse", tool_name="Bash", tool_input={"command": cmd}), cmd)

    def test_names_the_company_setting_that_turns_hooks_off(self):
        import doctor
        f = self.dir / "managed-settings.json"
        f.write_text(json.dumps({"allowManagedHooksOnly": True, "blockedMarketplaces": [], "model": "x"}))
        found = list(doctor.company([f, self.dir / "missing.json"], registry=()))
        self.assertEqual([k for k, _, _ in found], ["allowManagedHooksOnly"])
        self.assertEqual(found[0][1], f.as_posix())
        f.write_text("{")
        self.assertEqual([k for k, _, _ in doctor.company([f], registry=())], ["unreadable"])

    def test_reads_the_settings_of_another_config_folder(self):
        (self.dir / "cfg").mkdir()
        (self.dir / "cfg/settings.json").write_text('{"disableAllHooks": true}')
        self.assertIn("cfg/settings.json", self.doctor(CLAUDE_CONFIG_DIR=str(self.dir / "cfg"))[1])

    def test_broken_config_and_hooks_off(self):
        (self.root / ".claude/settings.local.json").write_text('{"disableAllHooks": true}')
        self.assertIn("disableAllHooks is on", self.doctor()[1])
        (self.root / ".claude/harness.json").write_text("{")
        self.assertIn("not valid JSON", self.doctor()[1])

    def test_worktree_uses_the_setup_of_the_main_folder(self):
        out = self.run_("doctor.py", cwd=self.other, env={"CLAUDE_CODE_SESSION_ID": ""})[1]
        self.assertIn("ok   this repository was set up", out)
        self.assertIn("do not travel to a worktree", out)

    def test_shows_what_was_stopped(self):
        hook("pre_tool.py", {"tool_name": "Bash", "tool_input": {"command": "git push origin main"}, "cwd": str(self.root)})
        out = self.doctor()[1]
        self.assertIn("stopped or asked so far: 1", out)
        self.assertIn("shared branch", out)


class Format(Two):
    def setUp(self):
        super().setUp()
        tool = self.dir / "fmt.py"
        tool.write_text("import sys\np = sys.argv[1]\nt = open(p).read()\nif 'bad' in t: print('line 1: bad'); sys.exit(1)\n"
                        "open(p, 'w').write(t.replace(' ', ''))\n")
        self.rule = ["*.py: \"%s\" \"%s\" {file}" % (sys.executable, tool)]

    def edit(self, text, name="src/app.py"):
        f = self.root / name
        f.write_text(text)
        out = hook("redact.py", {"hook_event_name": "PostToolUse", "tool_name": "Edit", "tool_input": {"file_path": str(f)},
                                 "tool_response": {}, "cwd": str(self.root)})[1]
        return f.read_text(), out["hookSpecificOutput"]["additionalContext"] if out else ""

    def test_formats_and_returns_errors(self):
        (self.root / ".claude/harness.local.json").write_text(json.dumps({"format": self.rule}))
        self.assertEqual(self.edit("x = 1\n"), ("x=1\n", ""))
        self.assertIn("line 1: bad", self.edit("x = bad\n")[1])
        self.assertEqual(self.edit("a b\n", "README.md"), ("a b\n", ""))

    def test_a_command_from_the_repository_never_runs(self):
        (self.root / ".claude/harness.json").write_text(json.dumps({"format": self.rule}))
        self.assertEqual(self.edit("x = 1\n"), ("x = 1\n", ""))


class LongConversation(Two):
    def say(self, tokens):
        f = self.dir / "t.jsonl"
        f.write_text(json.dumps({"type": "assistant", "message": {"usage": {"input_tokens": 10, "cache_read_input_tokens": tokens}}}) + "\n"
                     + json.dumps({"type": "user"}) + "\n")
        out = hook("context.py", {"hook_event_name": "UserPromptSubmit", "session_id": "s1", "cwd": str(self.root), "transcript_path": str(f)})[1]
        return out["hookSpecificOutput"]["additionalContext"] if out else ""

    def test_warns_once_per_step(self):
        self.assertEqual(self.say(50_000), "")
        self.assertIn("150 thousand", self.say(150_000))
        self.assertEqual(self.say(155_000), "")
        self.assertIn("210 thousand", self.say(210_000))
        self.assertEqual(self.say(20_000), "")                     # compacted
        self.assertIn("150 thousand", self.say(150_000))


class StatusLine(Two):
    def test_line(self):
        self.ok("flow.py", "explore", "Fix x", "--lane", "fix")
        r = sh_in(self.root, {"cwd": str(self.root), "cost": {"total_cost_usd": 1.234}, "context_window": {"used_percentage": 41.6}})
        self.assertEqual(r, "feature/x | explore")
        r = sh_in(self.root, {"cwd": str(self.root), "cost": {"total_cost_usd": 1.234}, "context_window": {"used_percentage": 41.6}}, rows=3)
        self.assertRegex(r, r"\ncontext 42% \| ~\$1\.23 \| (RAM [\d.]+ of [\d.]+ GB \| )?disk \d+ GB free$")
        self.assertIn("\x1b[0;36mfeature/x\x1b[0m", sh_in(self.root, {"cwd": str(self.root)}, color=True))
        self.assertEqual(sh_in(self.other, {"cwd": str(self.other), "context_window": {"used_percentage": None}}), "feature/y")

    def test_the_line_says_when_the_flow_last_ran_tests_and_what_they_said(self):
        (self.root / "t.py").write_text("import unittest\nclass T(unittest.TestCase):\n    def test_a(self): pass\n    def test_b(self): self.fail('x')\n")
        self.ok("flow.py", "explore", "Fix x", "--lane", "fix")
        self.ok("flow.py", "approve", "x", "--risk", "none")
        self.ok("flow.py", "start", "x is 2")
        self.ok("flow.py", "red", "--expect", "x", "--", sys.executable, "-B", "-m", "unittest", "t")
        line = sh_in(self.root, {"cwd": str(self.root)})
        self.assertRegex(line, r"\n\d steps left \| tests: 1 failed, 1 passed, as expected before the code \(\d\d:\d\d\)$")
        (self.root / "none.py").write_text("print('x. Passed! - Failed: 0, Passed: 10'); raise SystemExit(1)\n")
        self.ok("flow.py", "red", "--expect", "x", "--", sys.executable, "-B", "none.py")
        self.assertRegex(sh_in(self.root, {"cwd": str(self.root)}), r"tests: failed, as")     # it failed: never "0 failed"
        self.assertNotIn("tests", sh_in(self.other, {"cwd": str(self.other)}))       # another branch, another worktree: not its tests
        self.assertEqual(self.ask("Edit", file_path=str(self.root / "src/app.py")), "pass")
        self.assertTrue(sh_in(self.root, {"cwd": str(self.root)}).endswith(", code changed since"))
        f = next((self.root / ".git/harness/phase").glob("*.tests"))
        f.write_text(json.dumps(dict(json.loads(f.read_text()), ts=86400 * 400, code=1, passed=None, failed=None)))     # an old run, no summary read
        self.assertRegex(sh_in(self.root, {"cwd": str(self.root)}), r"tests: failed, as expected before the code \(\d\d \w+ \d\d:\d\d\)")
        sys.path.insert(0, str(KIT / "hooks" / "lib"))
        import phase
        for text, want in (("== 3 failed, 41 passed, 1 skipped in 0.52s ==", (41, 3)), ("== 1 failed, 2 passed, 1 error in 3s ==", (2, 2)),
                           ("Ran 3 tests in 0.1s\n\nOK (skipped=1)", (2, 0)), ("Ran 9 tests in 0.2s\n\nFAILED (failures=2, errors=1)", (6, 3)),
                           ("Failed!  - Failed:     2, Passed:    10, Skipped: 0, Total: 12", (10, 2)), ("Tests:       1 failed, 5 passed, 6 total", (5, 1)),
                           ("Failed! - Failed: 3, Passed: 5\nPassed! - Failed: 0, Passed: 10", (15, 3)),      # two test projects: added
                           ("68 passed, 1 skipped in 4.2s", (68, 0)), ("68 passed, 1 skipped, 12 subtests passed in 434.40s (0:07:14)", (68, 0)), ("Test summary: total: 41, failed: 2, succeeded: 39, skipped: 0", (39, 2)),
                           ("Aprovado! - Com falha:     0, Aprovado:    41, Ignorado: 0", (41, 0)), ("took 3 seconds in 4.2s", None),
                           ("AssertionError: x should be 2", None)):
            self.assertEqual(phase.counts(text), want, text)

    def test_the_line_shows_what_waits_for_the_person_and_only_while_it_holds(self):
        bar = lambda cwd=None: sh_in(cwd or self.root, {"cwd": str(cwd or self.root)})

        def review(text):
            who = {"agent_id": "r1", "agent_type": "harness:reviewer", "session_id": "s", "cwd": str(self.root)}
            hook("subagent.py", dict(who, hook_event_name="SubagentStart"))
            hook("subagent.py", dict(who, hook_event_name="SubagentStop", last_assistant_message=text))

        self.ok("work_record.py", "start", "Fix x", "--what", "x")
        self.ok("flow.py", "explore", "Fix x", "--lane", "fix")
        self.assertNotIn("risk", bar())                                       # nobody was asked yet
        self.ok("flow.py", "approve", "x", "--risk", "none")
        self.assertTrue(bar().endswith("| approved"), bar())                  # no risk, nothing to say
        self.ok("flow.py", "start", "x is 2")
        self.assertRegex(bar(), r"\n\d steps left$")
        (self.root / "tests").mkdir(exist_ok=True)
        self.assertEqual(self.ask("Write", file_path=str(self.root / "tests/test_x.py"), content="x"), "pass")
        self.assertNotIn("left", bar())                                       # edited before any test ran: the number is of other code
        (self.root / "tests/test_x.py").write_text("raise SystemExit('x' if '2' not in open('src/app.py').read() else 0)\n")
        run = (sys.executable, "-B", "tests/test_x.py")
        self.ok("flow.py", "red", "--expect", "x", "--", *run)
        self.assertRegex(bar(), r"\n\d steps left \| tests")
        (self.root / "src/app.py").write_text("x = 2\n")
        self.ok("flow.py", "green", "--", *run)
        self.assertNotIn("YOUR TURN", bar())                               # the review comes first
        review("RISK: money\nVERDICT: fix")
        self.assertRegex(bar(), r"\n2 steps left \| tests: .* \| risk: money$")
        self.assertNotIn("YOUR TURN", bar())
        review("VERDICT: ok")
        self.assertIn("risk: money, not said by the review", bar())
        review("RISK: money\nVERDICT: ok")
        self.assertRegex(bar(), r"\| phase 1: x is 2\nYOUR TURN: /harness:end-phase, \d files? to read \| tests: .* \| risk: money$")
        self.assertIn("\x1b[0;38;5;16;48;5;220mYOUR TURN", sh_in(self.root, {"cwd": str(self.root)}, color=True))
        message = lambda: hook("context.py", {"hook_event_name": "UserPromptSubmit", "session_id": "s", "cwd": str(self.root), "prompt": "go on"})
        self.assertEqual(self.ask("Edit", file_path=str(self.root / "src/app.py")), "pass")
        self.assertNotIn("YOUR TURN", bar())
        self.assertIn("code changed since", bar())
        message()                                                             # the edit was let through and never happened
        self.assertIn("YOUR TURN", bar())
        self.assertNotIn("code changed since", bar())
        (self.root / "src/app.py").write_text("x = 2  # by the shell\n")
        message()                                                             # a change no hook saw
        self.assertNotIn("YOUR TURN", bar())
        self.assertRegex(bar(), r"\d steps left \| tests: .*code changed since")
        (self.root / "src/app.py").write_text("x = 2\n")
        message()
        self.assertIn("YOUR TURN", bar())
        say = lambda text: hook("context.py", {"hook_event_name": "UserPromptSubmit", "session_id": "s", "cwd": str(self.root), "prompt": text})
        stop = lambda *tasks: hook("log_run.py", {"hook_event_name": "Stop", "session_id": "s", "cwd": str(self.root), "background_tasks": list(tasks)})
        say("/harness:end-phase")
        self.assertIn("\nYOUR TURN: read 1 file, the question comes on your screen | ", bar())
        self.ok("flow.py", "human-read")
        stop({"id": "a1", "type": "subagent", "status": "running", "description": "x"})     # an agent still works: the closing goes on
        say("<task-notification>\n<status>completed</status>")
        self.assertIn("\nCLOSING: wait for the summary | ", bar())
        self.assertNotIn("READY", bar())
        stop()                                                                # it stopped halfway, and nothing will wake it
        self.assertIn("READY: /harness:end-phase", bar())
        say("/harness:end-phase")
        say("what is this?")                                                  # they went back to talking
        self.assertRegex(bar(), r"\nREADY: /harness:end-phase \| tests: .* \| risk: money$")
        self.assertNotIn("YOUR TURN", bar())
        say("/harness:end-phase")
        self.ok("flow.py", "close")
        self.assertIn("\nCLOSING: commit and push left, wait for the summary | ", bar())
        stop()
        self.assertNotIn("CLOSING", bar())
        for word in ("risk", "READY", "TURN", "left"):
            self.assertNotIn(word, bar())
        self.assertIn("tests", bar())
        self.ok("flow.py", "drop")
        self.assertEqual(bar(), "feature/x")                                  # nothing of a flow that is gone

    def test_all_tests_is_the_whole_project_not_the_phase_run_after_it(self):
        say = lambda n: "import sys; ok = '2' in open('src/app.py').read(); print('%d passed in 0.1s' if ok else '1 failed in 0.1s'); sys.exit(not ok)" % n
        (self.root / ".claude").mkdir(exist_ok=True)
        f = self.root / ".claude/harness.json"
        f.write_text(json.dumps(dict(json.loads(f.read_text()) if f.is_file() else {}, test_command=[sys.executable, "-B", "-c", say(16)])))
        self.ok("flow.py", "explore", "Fix x", "--lane", "fix")
        self.ok("flow.py", "approve", "x", "--risk", "none")
        self.ok("flow.py", "start", "x is 2")
        run = (sys.executable, "-B", "-c", say(14))
        self.ok("flow.py", "red", "--expect", "failed", "--", *run)
        (self.root / "src/app.py").write_text("x = 2\n")
        self.ok("flow.py", "green", "--", *run)
        self.assertIn("\ntests: 14 passed (", sh_in(self.root, {"cwd": str(self.root)}).replace(" | ", "\n"))
        self.ok("flow.py", "full")
        self.assertIn("all tests: 16 passed (", sh_in(self.root, {"cwd": str(self.root)}))

    def test_color_and_words_follow_what_the_flow_decided(self):
        flow = lambda *a: self.run_("flow.py", *a)[0]
        bar = lambda: sh_in(self.root, {"cwd": str(self.root)}, color=True)
        project = "import sys; print('FAILED tests/test_old.py::test_a - x'); print('1 failed, 15 passed in 0.1s'); sys.exit(1)"
        (self.root / ".claude").mkdir(exist_ok=True)
        f = self.root / ".claude/harness.json"
        f.write_text(json.dumps(dict(json.loads(f.read_text()) if f.is_file() else {}, test_command=[sys.executable, "-B", "-c", project])))
        self.ok("flow.py", "explore", "Fix x", "--lane", "fix")
        self.ok("flow.py", "approve", "x", "--risk", "none")
        self.ok("flow.py", "start", "x is 2")
        self.assertIn("\x1b[0;33mall tests: 1 failed as before the change, 15 passed (", bar())
        self.assertNotIn("changed since", bar())
        run = lambda out, code: (sys.executable, "-B", "-c", "print('%s in 0.1s'); raise SystemExit(%d)" % (out, code))
        self.assertNotEqual(flow("red", "--expect", "x", "--", *run("1 passed", 0)), 0)
        self.assertIn("\x1b[0;1;31mtests: 1 passed, refused: it must fail before the code (", bar())
        self.assertNotEqual(flow("red", "--expect", "boom", "--", *run("1 failed", 1)), 0)
        self.assertIn("\x1b[0;1;31mtests: 1 failed, refused: not the failure expected (", bar())
        real = (sys.executable, "-B", "-c", "ok = '2' in open('src/app.py').read(); print('1 %s in 0.1s' % ('passed' if ok else 'failed')); raise SystemExit(not ok)")
        self.ok("flow.py", "red", "--expect", "1 failed", "--", *real)
        self.assertIn("\x1b[0;33mtests: 1 failed, as expected before the code (", bar())
        (self.root / "src/app.py").write_text("x = 2\n")
        self.ok("flow.py", "green", "--", *real)
        self.assertIn("\x1b[0;32mtests: 1 passed (", bar())
        self.ok("flow.py", "full")
        self.assertIn("\x1b[0;33mall tests: 1 failed as before the change, 15 passed (", bar())
        (self.root / "src/app.py").write_text("x = 1\n")
        self.assertNotEqual(flow("full"), 0)
        self.assertIn("\x1b[0;1;31mtests of a phase: 1 failed (", bar())

    def test_the_third_row_says_what_may_run_out(self):
        now = time.time()
        data = {"cwd": str(self.root), "model": {"display_name": "Model 1"}, "effort": {"level": "medium"}, "context_window": {"used_percentage": 71},
                "rate_limits": {"five_hour": {"used_percentage": 12.4, "resets_at": now + 7290}, "seven_day": {"used_percentage": 93, "resets_at": now + 6 * 86400 + 58000}}}
        last = sh_in(self.root, data, color=True, rows=3).split("\n")[-1]
        for part in ("0;mModel 1 medium", "0;33mcontext 71%", "0;1;31mweek 93%, resets " + time.strftime("%a %H:%M", time.localtime(now + 6 * 86400 + 58000))):
            self.assertIn("\x1b[" + part + "\x1b[0m", last)
        self.assertNotIn("hours", last)
        for limits in (None, {}, {"seven_day": None}, {"seven_day": {"used_percentage": None}}):      # no subscription, or no answer yet
            last = sh_in(self.root, dict(data, rate_limits=limits, effort=None), rows=3).split("\n")[-1]
            self.assertTrue(last.startswith("Model 1 | context 71% | "), last)
            self.assertNotIn("week", last)
        self.ok("flow.py", "explore", "Fix x", "--lane", "fix")
        self.ok("flow.py", "approve", "x", "--risk", "money")
        top = "feature/x | approved\nrisk: money\n"
        for odd in ("2026-12-26T19:40:00Z", (now + 7290) * 1000, None):         # another shape: the percentage stays, the hour goes
            out = sh_in(self.root, dict(data, rate_limits={"seven_day": {"used_percentage": 3, "resets_at": odd}}), rows=3)
            self.assertTrue(out.startswith(top), out)
            self.assertIn("| week 3% | ", out)
        for odd in ({"rate_limits": "x"}, {"rate_limits": {"seven_day": {"used_percentage": "3%"}}}, {"model": "x", "effort": 3, "cost": "x", "context_window": []}):
            out = sh_in(self.root, dict(data, **odd), rows=3)
            self.assertTrue(out.startswith(top), out)
            self.assertIn("GB free", out)

    def test_a_clock_that_jumps_does_not_change_what_the_line_says(self):
        self.ok("flow.py", "explore", "Fix x", "--lane", "fix")
        self.ok("flow.py", "approve", "x", "--risk", "none")
        self.ok("flow.py", "start", "x is 2")
        bar = lambda: sh_in(self.root, {"cwd": str(self.root)})
        red = lambda: self.ok("flow.py", "red", "--expect", "x", "--", sys.executable, "-B", "-c", "raise SystemExit('x')")
        red()
        for kind in ("*.tests", "*.left"):
            f = next((self.root / ".git/harness/phase").glob(kind))
            f.write_text(json.dumps(dict(json.loads(f.read_text()), ts=time.time() + 18)))
        self.assertEqual(self.ask("Write", file_path=str(self.root / "tests/test_x.py"), content="x"), "pass")
        self.assertIn("code changed since", bar())
        self.assertNotIn("left", bar())
        f = next((self.root / ".git/harness/phase").glob("*.edit"))
        os.utime(f, (time.time() + 18,) * 2)
        red()
        self.assertNotIn("code changed since", bar())
        self.assertIn("left", bar())

    def test_a_conflict_is_loud_while_fresh_and_goes_when_it_is_over(self):
        self.ok("flow.py", "explore", "Fix x", "--lane", "fix")
        self.ok("flow.py", "approve", "x", "--risk", "none")
        was = (self.other / "src/app.py").read_text()
        for tree in (self.root, self.other):
            (tree / "src/app.py").write_text("x = 3\n")
        bar = lambda: sh_in(self.root, {"cwd": str(self.root)})
        self.assertNotIn("CONFLICT", bar())                                   # the line only reads: the board has not looked yet
        self.prompt()
        self.assertIn("\nCONFLICT: src/app.py also changed in feature/y", bar())
        f = next((self.root / ".git/harness/board/overlap").glob("feature-x*"))
        os.utime(f, (f.stat().st_atime, f.stat().st_mtime - 1000))
        self.assertRegex(bar(), r"\nconflict at \d\d:\d\d: src/app.py also")
        (self.other / "src/app.py").write_text(was)
        self.prompt()                                                         # the next message of the person
        self.assertNotIn("onflict", bar().replace("CONFLICT", "conflict"))


def sh_in(cwd, data, color=False, rows=2):
    """The last row, of the session and the machine, comes only with rows=3."""
    import subprocess
    env = {k: v for k, v in os.environ.items() if k != "NO_COLOR"}
    r = subprocess.run([sys.executable, str(KIT / "scripts/statusline.py")], cwd=cwd, env=env if color else dict(env, NO_COLOR="1"), input=json.dumps(data).encode(), capture_output=True)
    assert r.returncode == 0, r.stderr
    out = r.stdout.decode("utf-8").strip().split("\n")
    return "\n".join(out[:-1] if rows == 2 and out[-1].endswith("GB free") else out)


class Facts(Two):
    config = {"deny_paths": ["data/**"]}

    def test_facts_without_secrets(self):
        (self.root / "data").mkdir(exist_ok=True)
        (self.root / "data/real.py").write_text("amount = round(1.234, 2)  # payment\n")
        (self.root / "README.md").write_text("Run it with %s\n" % FAKE["conn"])
        (self.root / "src/pay.py").write_text("def f(x):\n    return round(x, 2)  # payment\n")
        sh(self.root, "git", "add", "-A")
        out = self.ok("repo_facts.py")
        self.assertIn("money: src/pay.py:2", out)
        self.assertIn("## File README.md", out)
        self.assertNotIn("Sup3r", out)
        self.assertRegex(out, r"blocked for the assistant: .*data/real.py")


class Documents(unittest.TestCase):
    def test_a_folder_of_documents_holds_prose_however_the_pattern_is_written(self):
        sys.path.insert(0, str(KIT / "hooks" / "lib"))
        from common import DEFAULTS, is_doc
        for pats in (DEFAULTS["doc_paths"], ["docs/*"], ["docs/**/*"], ["docs/**/*.*"], ["**/docs/**"], ["docs\\**"], ["docs/[a-z]*", "docs/*/[a-z]*"]):
            cfg = {"doc_paths": pats}
            for f in ("docs/x.sql", "docs/a/x.sql", "docs/requirements.txt", "docs/CMakeLists.txt", "docs/Makefile", "docs/c.yaml", "docs/.env"):
                self.assertFalse(is_doc(f, cfg), (pats, f))
            self.assertTrue(is_doc("docs/a/x.md", cfg), pats)
        self.assertTrue(is_doc("docs/a/pic.svg", {"doc_paths": ["docs/**"]}))
        named = {"doc_paths": ["**/openapi*.yaml", "docs/notes.txt", "*.md"]}       # a file the team named is a document
        for f in ("api/openapi-v2.yaml", "docs/notes.txt", "src/README.md"):
            self.assertTrue(is_doc(f, named), f)
        self.assertFalse(is_doc("docs/other.txt", named))
