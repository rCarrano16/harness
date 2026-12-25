"""The step of the pipeline: it repeats, on the server, what the guards asked for on the machine of whoever opened the pull request.

    python ci_check.py check --base <target branch> [--head HEAD] [--pr-text <file>] [--strict] [-- <test command>]
    python ci_check.py block [repo]        the evidence block for the text of the pull request, from the flow of this branch

It never takes the word of the block. What can be done again is done again: the tests this pull request brings must fail on the
code of the base and pass on the code of the change, and the risk is read from the files that changed. What nobody can repeat (the
review, a person's reading) is shown as declared. It informs: the exit code is 0 unless --strict, which the team turns on when it wants.

The test command is the one that accepts files at the end (`python -m pytest`); without one, `test_command` of the repository is used.
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "hooks" / "lib"))
import phase  # noqa: E402
from common import git, load_config, matches, repo_root  # noqa: E402

BLOCK = re.compile(r"<!--\s*harness-evidence\s*\n(.*?)-->", re.S)
RISK = ("money", "import", "security")


def declared(text):
    """The block of the pull request as a dictionary, or None when there is none."""
    m = BLOCK.search(text or "")
    if not m:
        return None
    return {k.strip().lower(): v.strip().lower() for k, v in (l.split(":", 1) for l in m.group(1).splitlines() if ":" in l)}


def block(root):
    cfg, st = load_config(root), phase.load(root)
    if not st:
        return "<!-- harness-evidence\nlane: none (this branch had no flow)\n-->"
    proof = {"test": "seen failing" if st.get("red") else "no (%s)" % (st.get("no_test") or "not recorded"),
             "baseline": "green before and after", "check": "not applicable: %s" % ((st.get("checked") or {}).get("text") or "checked by hand")}
    rv = st.get("review") or {}
    risk = phase.risky(root, cfg, st)
    seen = ["seen failing first: %s (%s)" % (p["phase"], p["expect"]) for p in st.get("proofs", []) if p.get("expect")]
    late = phase.unread(root, cfg, st)
    after = ["changed after the reading: %s" % ", ".join(late[:20])] if late else []
    for d in sorted({os.path.dirname(f) for f in phase.changed(root, st["base"], cfg)}):       # a comparison with the old system
        if os.path.isfile(os.path.join(str(root), d, "old.jsonl")):
            try:
                c = json.loads(Path(root, d, "caught.json").read_text(encoding="utf-8"))
                after.append("parity %s seen catching: %s, %s cases, %s" % (d, c.get("when", "no date"), c.get("cases", "?"), str(c.get("first", "nothing said"))[:160]))
            except (OSError, ValueError):
                after.append("parity %s seen catching: never" % d)
    return "\n".join(["<!-- harness-evidence", "lane: %s" % st.get("lane"), "test-first: %s" % proof.get(st.get("proof"), "unknown"), *seen,
                      "review: %s" % (rv.get("verdict") or "none"), "risk: %s" % (st.get("worst") or rv.get("risk") or st.get("risk") or "none"),
                      "human-read: %s" % ("yes" if st.get("human_read") else "not needed" if not risk else "no"), *after, "-->"])


def run_at(root, commit, files, tests, cmd):
    """Run the tests of the change on the code of one commit. Return (passed, last lines)."""
    tmp = Path(tempfile.mkdtemp(prefix="harness-ci-"))
    tree = tmp / "tree"
    try:
        if git(root, "worktree", "add", "--detach", "-q", str(tree), commit) is None:
            return None, "could not check out %s" % commit
        for f in files:                                   # the tests are the ones of the change, on both sides
            body = subprocess.run(["git", "-C", str(root), "show", "%s:%s" % (tests, f)], capture_output=True)
            if body.returncode == 0:
                (tree / f).parent.mkdir(parents=True, exist_ok=True)
                (tree / f).write_bytes(body.stdout)
        r = subprocess.run([*cmd, *files], cwd=tree, capture_output=True, timeout=1800)
        tail = (r.stdout + r.stderr).decode("utf-8", "replace").strip().splitlines()[-3:]
        return r.returncode == 0, " | ".join(tail)[-300:]
    except (OSError, subprocess.TimeoutExpired) as e:
        return None, "the tests could not run: %s" % e
    finally:
        git(root, "worktree", "remove", "--force", str(tree))
        shutil.rmtree(tmp, ignore_errors=True)
        git(root, "worktree", "prune")


def check(a):
    root = repo_root(".")
    cfg = load_config(root)
    base = (git(root, "merge-base", a.base, a.head) or "").strip()
    if not base:
        sys.exit("no common commit between %s and %s. Fetch the target branch first" % (a.base, a.head))
    changed = [f for f in (git(root, "diff", "--name-only", "--no-renames", "--diff-filter=d", base, a.head) or "").splitlines() if f]
    tests = [f for f in changed if matches(f, cfg["test_paths"])]
    code = [f for f in changed if phase.is_code(f, cfg)]
    risk = [f for f in changed if matches(f, cfg["risk_paths"])]
    said = declared(Path(a.pr_text).read_text(encoding="utf-8", errors="replace")) if a.pr_text else None
    cmd = a.command or cfg["test_command"]
    out, wrong = ["## Harness check", "", "Done again here, on the server:"], []

    if not code:
        out.append("- no code changed: nothing to prove with a test")
    elif not tests:
        out.append("- no test changed with this code")
        wrong.append("code changed and no test did")
    elif not cmd:
        out.append("- tests of this change: not run, because no test command was given")
    else:
        refactor = bool(said) and (said.get("lane") == "refactor" or "green before" in said.get("test-first", ""))
        before, why_b = run_at(root, base, tests, a.head, cmd)
        after, why_a = run_at(root, a.head, tests, a.head, cmd)
        word = lambda v: "could not run" if v is None else "yes" if v else "no"
        out.append("- the tests of this change (%s) fail on the base: %s%s" % (", ".join(tests[:5]), word(before is False), " (%s)" % why_b if before is None else ""))
        out.append("- the tests of this change pass on the change: %s%s" % (word(after), "" if after else " (%s)" % why_a))
        if after is False:
            wrong.append("the tests of the change do not pass on the change")
        if before and not refactor:
            wrong.append("the tests pass on the code of the base, so they were never seen failing because of this change")
        if before is False and refactor:
            wrong.append("it is declared a refactor, and its tests fail on the code of the base")
    if risk:
        out.append("- a person reads these line by line (money, imports, security): %s" % ", ".join(risk[:10]))
    elif said and said.get("risk") in RISK:
        out.append("- declared risk: %s. The list of names of this repository (risk_paths) matched no file, and a list of names "
                   "does not know what the plan said: a person reads the code of this change" % said["risk"])
    else:
        out.append("- no changed file matches the names of money, imports or security of this repository (risk_paths)")

    out += ["", "Declared by whoever opened it, not checked here:"]
    if said is None:
        out.append("- no evidence block in the text of the pull request")
        if code:
            wrong.append("no evidence block")
    else:
        for k in ("lane", "test-first", "review", "risk", "human-read"):
            out.append("- %s: %s (declared, not checked here)" % (k, said.get(k, "not said")))
        for k in sorted(k for k in said if k.startswith("parity ")):
            out.append("- %s: %s (declared, not checked here)" % (k, said[k]))
        if said.get("changed after the reading"):
            out.append("- documents changed after the person's reading, which nobody is said to have read: %s" % said["changed after the reading"])
        if risk and said.get("risk", "none") not in RISK:
            wrong.append("it declares risk '%s', and files of money, imports or security changed" % said.get("risk", "none"))
        if (risk or said.get("risk") in RISK) and not said.get("human-read", "").startswith("yes"):
            wrong.append("there is a risk of money, imports or security, and no reading by a person is declared")
    if wrong:
        out += ["", "NOT TRUE, or missing:"] + ["- " + w for w in wrong]
    print("\n".join(out))
    return 1 if wrong and a.strict else 0


if __name__ == "__main__":
    for s in (sys.stdout, sys.stderr):
        s.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("what", choices=["check", "block"])
    ap.add_argument("repo", nargs="?", default=".")
    ap.add_argument("--base", default="main")
    ap.add_argument("--head", default="HEAD")
    ap.add_argument("--pr-text")
    ap.add_argument("--strict", action="store_true")
    argv = sys.argv[1:]
    rest = argv[argv.index("--") + 1:] if "--" in argv else []
    a = ap.parse_args(argv[:argv.index("--")] if "--" in argv else argv)
    a.command = rest
    if a.what == "block":
        print(block(repo_root(a.repo)))
        sys.exit(0)
    sys.exit(check(a))
