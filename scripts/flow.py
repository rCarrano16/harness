"""Move the work of this branch from one step to the next, with evidence.

  flow.py explore "<task>" --lane fix|feature|refactor|migration|research|trivial
                                                 prints the rules of the lane; code is locked until a person approves the plan
  flow.py approve "<the plan in one line>" --risk none|money|import|security
                                                 the person's step; with a risk, they read all the code of the work
  flow.py start "<phase>" [--proof test|baseline|check]             the lane already sets the proof; baseline instead of test is the
                                                 person's step
  flow.py red --expect "<part of the failure>" -- <test command>    the new test fails, for the expected reason
  flow.py baseline -- <test command>             refactoring: the tests pass before the change
  flow.py green -- <test command>                the command of red or baseline and this one pass, and no test changed
  flow.py full                                   the tests of the whole project (test_command in .claude/harness.json);
                                                 what already failed before the change does not count
  flow.py accept-tests "<why>"                   the person's step: the tests of the whole project cannot pass here
  flow.py check "<what you did and saw>"         for a change with no behaviour to test
  flow.py no-test "<why>"                        the person's step: this phase goes without a test first
  flow.py human-read                             the person's step: money, imports and security
  flow.py dismiss "<why>"                        the person's step: the findings do not hold
  flow.py docs-ok "<page>" "<why it does not change>"
  flow.py status | close
  flow.py drop                                   the person's step, except for research
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "hooks" / "lib"))
sys.path.insert(0, str(Path(__file__).parent))
import phase
from common import git, load_config, repo_root, session_id
from secrets_rules import redact
from stage import mark


NOW = {}


def run(cmd, quiet=False):
    """Run the test command as given; show the end of its output and return (code, text)."""
    if not cmd:
        raise SystemExit("give the test command after --")
    exe = shutil.which(cmd[0])
    if not exe:
        raise SystemExit("command not found: %s" % cmd[0])
    r = subprocess.run([exe, *cmd[1:]], stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    text = redact(r.stdout.decode("utf-8", "replace"))[0]
    apart = quiet and NOW.get("step") == "full"      # a phase run again after the whole project: it shows only if it fails
    if NOW.get("root") and not (apart and not r.returncode):    # for the status line: the last time tests ran through the flow, and what they said
        try:
            n = phase.counts(text)
            if n and bool(r.returncode) != bool(n[1]):      # never "0 failed" on a run that failed, nor failures on one that passed
                n = None
            phase.tests_file(NOW["root"]).write_text(json.dumps(
                {"ts": time.time(), "step": NOW["step"], "code": r.returncode, "passed": n and n[0], "failed": n and n[1],
                 "apart": apart, "ok": False}), encoding="utf-8")      # ok: main() says so when the step is accepted
            phase.tests_file(NOW["root"]).with_suffix(".edit").unlink(missing_ok=True)
            NOW["ran"] = True
        except OSError:
            pass
    if not quiet:
        print("\n".join(text.splitlines()[-60:]))
        print("exit code: %d" % r.returncode)
    return r.returncode, text


def lane_rules(lane):
    """Printed, not linked: a session that is told to read a file may skip it."""
    text = (Path(__file__).parent.parent / "skills/implement/lanes.md").read_text(encoding="utf-8")
    parts = {p.split("\n", 1)[0].strip(): p.split("\n", 1)[1].strip() for p in text.split("\n## ")[1:]}
    wanted = [lane] if lane in ("research", "trivial") else [lane, "money", "old code that cannot run a test here"]
    return "\n\n".join("## %s\n%s" % (w, parts[w]) for w in wanted)


def need(st, *stages):
    if not st or st["stage"] not in stages:
        raise SystemExit("not now: the branch is at '%s'" % (st["stage"] if st else "no flow started"))
    return st


def status(root, cfg, st):
    if not st:
        return print("no flow on this branch")
    print("%s | %s | %s%s" % (st["task"], st.get("lane", "no lane"), st["stage"], " | phase %d: %s (proof: %s)" % (st["n"], st["phase"], st["proof"]) if st.get("phase") else ""))
    if st["stage"] == "build":
        for k in ("red", "baseline", "green"):
            if st.get(k):
                print("%s: %s%s" % (k, " ".join(st[k]["cmd"]), " (seen failing with: %s)" % st[k]["expect"] if st[k].get("expect") else ""))
        if not cfg["test_command"]:
            print("no command for the tests of the whole project (test_command in .claude/harness.json): only the tests of the phase are required")
        elif st.get("full"):
            print("full: %s%s" % (" ".join(cfg["test_command"]), "".join("\n  already failed before the change: " + f for f in st["full"]["old"])))
        if st.get("tests_accepted"):
            print("closing without the tests of the whole project, accepted by the user: %s" % st["tests_accepted"]["text"])
        left = phase.missing(root, cfg, st)
        print("\n".join(["missing to close:"] + ["- " + m for m in left]) if left else "ready to close")


def main():
    for s in (sys.stdout, sys.stderr):
        s.reconfigure(encoding="utf-8")
    argv, cmd = sys.argv[1:], []
    if "--" in argv:
        argv, cmd = argv[:argv.index("--")], argv[argv.index("--") + 1:]
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("step", choices=["explore", "approve", "start", "red", "baseline", "green", "full", "accept-tests", "check", "no-test", "human-read",
                                     "dismiss", "docs-ok", "status", "close", "drop"])
    ap.add_argument("text", nargs="*")
    ap.add_argument("--proof", choices=phase.PROOFS, default=None)
    ap.add_argument("--risk", choices=["none", "money", "import", "security"])
    ap.add_argument("--lane", choices=phase.LANES)
    ap.add_argument("--expect", default="")
    a = ap.parse_args(argv)
    cwd, root = os.getcwd(), repo_root(".")
    cfg, st, text, now = load_config(root), phase.load(root), " ".join(a.text), time.time()
    head = (git(root, "rev-parse", "HEAD") or "").strip()
    NOW.update(root=root, step=a.step)
    stamp = lambda **kw: dict({"print": phase.fingerprint(root, cfg), "ts": now}, **kw)

    def untouched():
        if st.get("code") and not st.get("red") and not st.get("baseline") and phase.code_print(root, cfg) != st["code"]:
            raise SystemExit("code changed in this phase before its test ran. Restore it, run this step, then change it again")

    if a.step == "status":
        if st:
            phase.note_left(root, cfg, st)
        return status(root, cfg, st)
    if a.step in ("explore", "approve", "start", "check", "no-test", "accept-tests", "dismiss") and not text:
        raise SystemExit("%s needs a text" % a.step)
    if a.step == "approve" and not a.risk:
        raise SystemExit("say if the work touches money, imports or security: --risk none|money|import|security. In doubt, it does")
    if phase.personal(st, a.step, a.proof) and not phase.was_asked(root, a.step, text, a.risk or "", a.proof or ""):
        raise SystemExit("this step belongs to the user, and this command was not the one on their screen. Run it alone, with the text written out, as "
                         "python \"<path>/flow.py\" %s ..., or ask them to run it in their terminal" % a.step)
    early = lambda: st.get("at") and phase.code_print(root, cfg) != st["at"] and sys.exit(
        "code changed since the exploration began, before it was allowed. Show the difference to the user and restore it. If it came with "
        "a sync, or they want to keep it, they drop this flow and you explore again")
    if a.step == "explore":
        if st and st["stage"] == "build":
            raise SystemExit("phase '%s' is open. Close it, or drop the flow if the user gave up on it" % st["phase"])
        if not a.lane:
            raise SystemExit("choose the lane: --lane " + "|".join(phase.LANES))
        from guard_git import _shared
        here = (git(root, "branch", "--show-current") or "").strip()
        if a.lane != "research" and here and _shared(here, cfg):
            raise SystemExit("'%s' is a shared branch, and the flow belongs to the branch where it began. Create the feature branch "
                             "first (git switch -c ...), then explore" % here)
        st = {"task": text, "lane": a.lane, "stage": "explore",
              "at": st["at"] if st and st.get("at") and st["stage"] in ("explore", "approved") else phase.code_print(root, cfg),
              "only_research": a.lane == "research" and (not st or bool(st.get("only_research"))), "n": (st or {}).get("n", 0),
              "proofs": (st or {}).get("proofs", [])}
    elif a.step == "approve":
        need(st, "explore")
        early()
        st.update(stage="approved", plan=text, risk=a.risk)
    elif a.step == "start":
        need(st, "approved", "build", "closed")
        if st["stage"] == "build":                 # several phases may close together, but each one is proven
            done = st.get("checked") if st["proof"] == "check" else st.get("green")
            if not done:
                raise SystemExit("phase '%s' has no proof yet" % st["phase"])
        else:
            if st["stage"] == "approved":
                early()
            st.update(base=(st.get("closed") or {}).get("head") or head, since=now, docs_ok=[], batch=st["n"])
            st.pop("worst", None)
            if cfg["test_command"]:            # before any change: what fails now is not this work's fault
                code, out = run(cfg["test_command"], quiet=True)
                st["before"] = {"code": code, "failed": phase.failures(out)}
                print("tests of the whole project before the change: %s" % (
                    "pass" if not code else "these already fail: " + ", ".join(st["before"]["failed"]) if st["before"]["failed"]
                    else "they do not pass, and the output does not name which"))
        # The review, the reading and the dismissal stay: each is tied to the code it saw, and stops counting when the code changes.
        for k in ("red", "green", "baseline", "checked", "closed", "no_test", "full", "tests_accepted", "wrote"):
            st.pop(k, None)
        st.update(stage="build", phase=text, proof=a.proof or phase.LANES.get(st.get("lane"), "test"), n=st["n"] + 1, code=phase.code_print(root, cfg))
    elif a.step == "red":
        need(st, "build")
        untouched()
        if not a.expect:
            raise SystemExit("say what the failure should show (--expect), so it fails for the right reason")
        again = st.get("red") and st.get("wrote")      # a test corrected after the code of the phase was written
        if again and phase.code_print(root, cfg) == st["code"]:
            raise SystemExit("the code of this phase was hid to see the test fail, and that proves nothing about the test. Put it back. "
                             "A corrected test is seen failing on code that has the defect; if there is no such code, only the user "
                             "decides: flow.py no-test \"<why>\"")
        code, out = run(cmd)
        if again and code and phase.NOT_THERE.search(out):
            raise SystemExit("this failure only says the code is not there, and the code of this phase was already written. A corrected "
                             "test is seen failing on code that has the defect; if there is no such code, only the user decides: "
                             "flow.py no-test \"<why>\"")
        if code == 0:
            raise SystemExit("not red: the tests pass, so this test proves nothing yet")
        if a.expect not in out:
            raise SystemExit("it failed, but not with '%s'. Fix the test until it fails for the right reason" % a.expect)
        st["red"] = {"tests": phase.tests_print(root, cfg), "cmd": cmd, "ts": now, "expect": a.expect}
    elif a.step in ("baseline", "green"):
        need(st, "build")
        if a.step == "green" and st["proof"] != "check" and not st.get("red" if st["proof"] == "test" else "baseline"):
            raise SystemExit("run %s first" % ("red" if st["proof"] == "test" else "baseline"))
        if a.step == "baseline":
            untouched()
        before = st.get("red") or st.get("baseline") or {}
        if not st.get("wrote") and phase.code_print(root, cfg) != st.get("code"):
            st["wrote"] = True
            phase.save(root, st)
        if a.step == "green" and before and before["tests"] != phase.tests_print(root, cfg):
            raise SystemExit("a test changed since it was seen %s. Run %s again with the code of before, or restore the test. "
                             "If the new test is for a fix that came after, start a phase for it (flow.py start) and see it fail first"
                             % (("failing", "red") if st.get("red") else ("passing", "baseline")))
        first = before.get("cmd") if a.step == "green" else None
        if first and first != cmd and run(first)[0] != 0:
            raise SystemExit("not green: the test of this phase still fails")
        if run(cmd)[0] != 0:
            raise SystemExit("not green")
        st[a.step] = stamp(tests=phase.tests_print(root, cfg), cmd=cmd)
        if a.step == "green" and before:               # kept for the whole branch: the run of the project and the pull request use it
            st["proofs"] = [p for p in st.get("proofs", []) if p["n"] != st["n"]] + [
                {"n": st["n"], "phase": st["phase"], "cmd": before["cmd"], "expect": before.get("expect")}]
    elif a.step == "full":
        need(st, "build")
        if not cfg["test_command"]:
            raise SystemExit("no test_command in .claude/harness.json. Add it as a list, or go on with the tests of the phase")
        code, out = run(cfg["test_command"])
        before, failed = st.get("before") or {"code": 0, "failed": []}, phase.failures(out)
        new = [f for f in failed if f not in before["failed"]]
        if code and (new or not before["code"]):
            raise SystemExit("not passing: %s" % ("new failures: " + ", ".join(new) if new else "they passed before the change"))
        if code and not failed:
            raise SystemExit("they do not pass, they did not pass before the change either, and the output does not name which tests fail. "
                             "Only the user decides: flow.py accept-tests \"<why>\"")
        also = []
        for p in st.get("proofs", []):                 # the command of the project may not reach a test that a phase brought
            if p["n"] > st.get("batch", 0) and p["cmd"] != cfg["test_command"] and p["cmd"] not in also:
                if run(p["cmd"], quiet=True)[0] != 0:
                    raise SystemExit("not passing: the test of phase '%s' fails now (%s). The command of the project passed, so it does "
                                     "not run this test: say so to the user" % (p["phase"], " ".join(p["cmd"])))
                also.append(p["cmd"])
        st["full"] = stamp(old=failed)
        if also:
            print("the tests of each phase passed too, run apart in case the command of the project does not reach them: "
                  + "; ".join(" ".join(c) for c in also))
        if failed:
            print("these already failed before the change and do not count: " + ", ".join(failed))
    elif a.step == "accept-tests":
        need(st, "build")["tests_accepted"] = stamp(text=text)
    elif a.step == "check":
        if need(st, "build")["proof"] != "check":
            raise SystemExit("this phase is proven by tests")
        st["checked"] = stamp(text=text)
    elif a.step == "no-test":
        need(st, "build").update(proof="check", no_test=text)
    elif a.step == "human-read":
        need(st, "build")["human_read"] = stamp(docs=phase.docs_now(root, cfg, st))
    elif a.step == "dismiss":
        need(st, "build")["dismissed"] = stamp(text=text)
    elif a.step == "docs-ok":
        if len(a.text) < 2:
            raise SystemExit("give the page and the reason")
        need(st, "build")["docs_ok"].append(a.text[0])
    elif a.step == "close":
        left = phase.missing(root, cfg, need(st, "build"))
        if left:
            raise SystemExit("not closed. Missing:\n- " + "\n- ".join(left))
        st.update(stage="closed", closed=stamp(head=head))
        phase.page_file(root).unlink(missing_ok=True)
        late = phase.unread(root, cfg, st)
        if late:
            print("changed after the user's reading, and not read by them: %s. Say so to the user" % ", ".join(late[:10]))
    elif a.step == "drop":
        phase._file(root).unlink(missing_ok=True)
        phase.page_file(root).unlink(missing_ok=True)
        for kind in (".tests", ".left", ".edit", ".closing"):          # what the status line shows of this flow
            phase.tests_file(root).with_suffix(kind).unlink(missing_ok=True)
        return print("the flow of this branch is gone; the code is as it was")
    phase.save(root, st)
    phase.note_left(root, cfg, st)
    if NOW.get("ran"):
        try:
            f = phase.tests_file(root)
            f.write_text(json.dumps(dict(json.loads(f.read_text(encoding="utf-8")), ok=True)), encoding="utf-8")
        except (OSError, ValueError):
            pass
    if a.step in ("explore", "approve", "start", "close") and session_id():
        mark(cwd, st["task"], {"explore": "explore", "approve": "plan", "start": "build", "close": "closed"}[a.step])
    print("ok: %s" % a.step)
    if a.step == "explore":
        print("\n" + lane_rules(a.lane))


if __name__ == "__main__":
    main()
