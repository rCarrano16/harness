"""Where the work on this branch is, and the evidence that lets it move on.

explore -> (a person approves the plan) -> build: proof first, then code -> review -> close -> push

Evidence is tied to a fingerprint of the code, so it stops counting when the code changes after it.
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import time
from pathlib import Path

import record
from common import GENERATED, git, in_agent, is_doc, matches, state_dir
from secrets_rules import redact

PROOFS = ("test", "baseline", "check")
LANES = {"fix": "test", "feature": "test", "refactor": "baseline", "migration": "test", "research": "check", "trivial": "check"}


def _file(root, name=None):
    name = name or record.branch(root) or Path(root).name
    return state_dir(root) / "phase" / (re.sub(r"[^\w.-]+", "-", name) + "-" + hashlib.sha1(name.encode()).hexdigest()[:6] + ".json")


def tests_file(root):
    """The last run of tests through the flow on this branch, for the status line."""
    f = _file(root)
    return f.with_name(f.stem + ".tests")


def left_file(root):
    """What is left to close, as of the last step of the flow, for the status line."""
    return tests_file(root).with_suffix(".left")


def note_left(root, cfg, st):
    """Counted when a step runs, because the status line must not compute, and at each message of the person,
    because an edit let through may not have happened, and the shell or an editor changes code unseen. The reading is the person's turn only once the review is over."""
    global _KEPT
    if st["stage"] != "build":
        return left_file(root).unlink(missing_ok=True)
    try:
        _KEPT = {}                           # one look at the code answers every question below
        now, rv = fingerprint(root, cfg), st.get("review") or {}
        turn = rv.get("print") == now and (rv["verdict"] == "ok" or (st.get("dismissed") or {}).get("print") == now)
        read = risky(root, cfg, st) if turn and (st.get("human_read") or {}).get("print") != now else []
        left_file(root).write_text(json.dumps({"ts": time.time(), "left": len(missing(root, cfg, st)), "read": len(read)}), encoding="utf-8")
        t = json.loads(tests_file(root).read_text(encoding="utf-8")) if tests_file(root).is_file() else {}
        ran = st.get(t.get("step"))
        if t.get("ok") and isinstance(ran, dict) and "print" in ran:        # the code those tests ran on is known: the mark says the truth
            mark = tests_file(root).with_suffix(".edit")
            mark.unlink(missing_ok=True) if ran["print"] == now else mark.write_text("", encoding="utf-8")
    except Exception:                        # for show only: the step that just ended is saved, and must not look failed
        left_file(root).unlink(missing_ok=True)
    finally:
        _KEPT = None


def load(root, name=None):
    f = _file(root, name)
    return json.loads(f.read_text(encoding="utf-8")) if f.is_file() else None


def save(root, st):
    f = _file(root)
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps(st, indent=1), encoding="utf-8")
    os.replace(tmp, f)


def ours(rel):
    """Files of the harness itself or of the tool's local settings: never part of the evidence."""
    return rel.startswith(".claude/") or rel in ("CLAUDE.md", "CLAUDE.local.md", "AGENTS.md")


def is_code(rel, cfg):
    return not (ours(rel) or is_doc(rel, cfg) or matches(rel, cfg["test_paths"]))


_KEPT = None                                   # trees already read, only while note_left() runs


def _tree(root, commit=None):
    """{file: blob id} of the working tree (new files included), or of a commit."""
    if _KEPT is None:
        return _read_tree(root, commit)
    key = (str(root), commit)
    if key not in _KEPT:
        _KEPT[key] = _read_tree(root, commit)
    return _KEPT[key]


def _read_tree(root, commit):
    tree = commit
    if not commit:
        idx = state_dir(root) / ("index-%d" % os.getpid())
        env = dict(os.environ, GIT_INDEX_FILE=str(idx))
        run = lambda *a: subprocess.run(["git", "-C", str(root), *a], env=env, capture_output=True, timeout=120)
        try:
            real = (git(root, "rev-parse", "--path-format=absolute", "--git-path", "index") or "").strip()
            if real and Path(real).is_file():
                # Keeps the stat cache, so only changed files are hashed. The date of the copy must be the original's:
                # git uses it to know which entries may hide a change made in the same second as the last add.
                shutil.copy2(real, idx)
            r = run("add", "-A")
            if r.returncode:
                raise RuntimeError("git could not read the working tree: " + r.stderr.decode("utf-8", "replace")[:200])
            tree = run("write-tree").stdout.decode().strip()
        finally:
            idx.unlink(missing_ok=True)
    out = {}
    for e in (git(root, "ls-tree", "-r", "-z", tree) or "").split("\0"):
        if "\t" in e:
            meta, name = e.split("\t", 1)
            if not matches(name, GENERATED):
                out[name] = meta.split()[2]
    return out


def _hash(entries):
    return hashlib.sha1(json.dumps(sorted(entries.items())).encode()).hexdigest()


def fingerprint(root, cfg, commit=None):
    """Code and tests, not documents: fixing a page does not void the tests or the review."""
    return _hash({f: b for f, b in _tree(root, commit).items() if not ours(f) and not is_doc(f, cfg)})


def tests_print(root, cfg):
    return _hash({f: b for f, b in _tree(root).items() if matches(f, cfg["test_paths"])})


def code_print(root, cfg):
    return _hash({f: b for f, b in _tree(root).items() if is_code(f, cfg)})


def changed(root, base, cfg):
    """Files this branch changed since base. A file equal to the team's version came with a sync and is not this work."""
    a, b = _tree(root, base), _tree(root)
    out = {f for f in set(a) | set(b) if a.get(f) != b.get(f) and not ours(f)}
    if out and base != (git(root, "rev-parse", "HEAD") or "").strip():
        for ref in (git(root, "for-each-ref", "--format=%(refname)", "refs/heads", "refs/remotes") or "").split():
            short = ref.split("/", 2)[2] if ref.startswith("refs/heads/") else ref.split("/", 3)[-1]
            if matches(short, cfg["protected_branches"]):
                team = _tree(root, ref)
                out -= {f for f in out if team.get(f) == b.get(f)}
    return sorted(out)


def locked(root):
    """In a few words, why no code may change on this branch now, or None."""
    why = _locked(load(root))
    return why and why.split(".")[0]


def why_not_write(root, rel, cfg):
    """The reason this code file may not change now, or None. No flow on the branch means no opinion."""
    st = load(root)
    if not st or not is_code(rel, cfg) or os.path.isabs(rel):
        return None
    return _locked(st)


def _locked(st):
    if not st:
        return None
    if st["stage"] == "explore":
        return ("the work is being explored and the plan is not approved yet. Write the plan and the decisions in the "
                "work record, then ask the user to approve it (flow.py approve)")
    if st["stage"] == "approved":
        return "the plan is approved and no phase has started. Start the first one (flow.py start)"
    if st["stage"] == "closed":
        return "the phase is closed. Start the next one first (flow.py start)"
    if st["proof"] == "test" and not st.get("red"):
        return "no test was seen failing in this phase. Write the test and run it with flow.py red"
    if st["proof"] == "baseline" and not st.get("baseline"):
        return "the tests did not run before the change. Run them with flow.py baseline"
    if st["proof"] == "check" and st.get("lane") != "trivial" and not st.get("no_test"):
        return ("this phase only reviews what was already proven. To change code, start a phase with a test; without a test, "
                "only the user decides (flow.py no-test)")
    return None


# A failure that only says the code is not there: it proves a test only before the code of the phase exists.
NOT_THERE = re.compile(r"ModuleNotFoundError|No module named|ImportError|cannot import name|has no attribute|is not defined|"
                       r"Cannot find module|error CS0(?:103|117|246)|could not be found", re.I)


def wrote(root, rel, cfg):
    """The guard calls this when it lets a code file change: from then on the phase has code of its own."""
    st = load(root)
    if st and st["stage"] == "build" and not st.get("wrote") and not os.path.isabs(rel) and is_code(rel, cfg):
        st["wrote"] = True
        save(root, st)
    if not os.path.isabs(rel) and not ours(rel) and not is_doc(rel, cfg):       # for the status line. Marks, not times: a clock may jump back
        left_file(root).unlink(missing_ok=True)                                      # the count was of other code
        if tests_file(root).is_file():
            tests_file(root).with_suffix(".edit").write_text("", encoding="utf-8")   # gone when tests run again


def reviewed(root, cfg, report):
    """Called when the reviewer agent ends. The main session cannot write this by itself."""
    st = load(root)
    if st and st["stage"] == "build":
        found = re.findall(r"VERDICT:\W*(ok|fix)\b", report, re.I)
        risk = re.findall(r"RISK:\W*(none|money|imports?|security)\b", report, re.I)
        said = risk[-1].lower() if risk else "unknown"
        if said not in ("none", "unknown"):    # a later review cannot take it back: only the close ends it
            st["worst"] = said
        st["review"] = {"risk": said, "print": fingerprint(root, cfg), "verdict": found[-1].lower() if found else "missing", "ts": time.time()}
        save(root, st)
        note_left(root, cfg, st)


def _header(f):
    m = re.match(r"---\r?\n(.*?)\r?\n---", f.read_text(encoding="utf-8-sig", errors="replace"), re.S)
    c = re.search(r"^(?:covers|cobre):\s*(.+)$", m.group(1), re.M) if m else None
    return [p.strip().strip("`").replace("\\", "/").removeprefix("./") for p in c.group(1).split(",") if p.strip()] if c else []


def covers(rel, patterns):
    return any(rel.lower().startswith(p.lower().rstrip("/") + "/") or rel.lower() == p.lower()
               or ("*" in p and matches(rel, [p])) for p in patterns)


def pages(root, cfg):
    """{page: what it covers}, from the repository and from the personal folder beside the record."""
    out = {}
    for rel in (git(root, "ls-files", "-co", "--exclude-standard", "--", "*.md") or "").splitlines():
        f = Path(root) / rel
        if f.is_file() and _header(f):
            out[rel] = _header(f)
    personal = record.folder(root, cfg) / "areas"
    for f in personal.glob("**/*.md") if personal.is_dir() else ():
        if _header(f):
            out[f.as_posix()] = _header(f)
    return out


def stale_pages(root, cfg, st):
    """Pages that explain a file changed since the last close and were not touched."""
    diff = changed(root, st["base"], cfg)
    out = []
    for page, pats in pages(root, cfg).items():
        hit = [f for f in diff if covers(f, pats) and f != page]
        touched = page in diff or (os.path.isabs(page) and Path(page).stat().st_mtime > st["since"])
        if hit and not touched:
            out.append((page, hit))
    return out


def risky(root, cfg, st):
    """Changed files a person reads line by line. The plan or the reviewer says the work touches money, imports or
    security: all its code. Nobody said it does not: all its code too. In any case, the files whose name says it."""
    said = {st.get("risk") or "unknown", (st.get("review") or {}).get("risk") or "unknown", st.get("worst") or "none"}
    return [f for f in changed(root, st["base"], cfg) if not is_doc(f, cfg) and os.path.exists(os.path.join(str(root), f))
            and (matches(f, cfg["risk_paths"]) or said != {"none"} and is_code(f, cfg))]


def page_file(root):
    """The whole change, for the person to read. Gone when the phase closes or the flow is dropped."""
    return state_dir(root) / "read" / (_file(root).stem + ".diff")


def to_read(root, cfg, st):
    """What the person reads, for the question itself: the tool shortens what a session writes before a command, and shows only
    the first lines of a long question. So first where the whole change is, and then the code, as far as it fits."""
    files = risky(root, cfg, st)
    out = [", ".join(files[:15]) + (" and %d more" % (len(files) - 15) if files[15:] else "")]
    whole, code, where = [], [], []
    for f in files:
        diff = git(root, "diff", "--no-ext-diff", "--no-color", st["base"], "--", f) or ""
        rows = diff[diff.find("\n@@") + 1:].splitlines() if "\n@@" in diff else [
            "+" + r for r in (Path(root) / f).read_text(encoding="utf-8", errors="replace").splitlines()]      # git does not know it yet
        at, n = [], 0
        for r in rows:                                         # the first line of each group that changed, in the file as it is now
            m = re.match(r"@@ \S+ \+(\d+)", r)
            if m:
                n, inside = int(m.group(1)), False
                continue
            if r.startswith("\\"):                              # "\\ No newline at end of file" is no line of the file
                continue
            if r[:1] in "+-" and r and "\n@@" in diff and not inside:
                at.append(str(n))
            inside = r[:1] in ("+", "-")
            n += r[:1] != "-"
        where.append("%s, line%s %s" % (f, "s"[len(at) < 2:], ", ".join(at[:12])) if at else "%s, all of it" % f)
        whole += ["", f] + rows
        code += [r for r in rows if r[:1] in ("+", "-") and r.strip("+- ")]
    page = page_file(root)
    page.parent.mkdir(parents=True, exist_ok=True)
    page.write_text(redact("\n".join(whole).strip() + "\n")[0], encoding="utf-8")
    out += ["Open to read, this question waits: " + page.as_posix(), "Changed at: " + "; ".join(where[:5]) + (" and %d more" % (len(where) - 5) if where[5:] else "")]
    red = st.get("red")
    if red:
        out.append("Test seen failing first: " + (red.get("expect") or " ".join(red["cmd"])))
    return redact("\n".join(out + code[:40]))[0]


def docs_now(root, cfg, st):
    """{document this work changed: its content}. The reading of the person keeps it, to say later what came after."""
    tree = _tree(root)
    return {f: tree.get(f, "") for f in changed(root, st["base"], cfg) if is_doc(f, cfg)}


def unread(root, cfg, st):
    """Documents changed after the person's reading. Nothing stops for them: whoever reviews sees the list."""
    seen = (st.get("human_read") or {}).get("docs")
    return [] if seen is None else sorted(f for f, b in docs_now(root, cfg, st).items() if seen.get(f) != b)


def has_record(root, cfg):
    """A log the repository already keeps (record_dir) counts as it is; otherwise, this branch's file."""
    folder = record.folder(root, cfg)
    return folder.is_dir() if cfg.get("record_dir") else record.work_file(folder, record.branch(root) or "").is_file()


def missing(root, cfg, st):
    """What still stops this phase from closing."""
    out, now = [], fingerprint(root, cfg)
    if st["stage"] != "build":
        return ["no phase is open"]
    if st["proof"] == "check":
        if (st.get("checked") or {}).get("print") != now:
            out.append("the proof: run flow.py check \"<what you did and saw>\" on the final code")
    else:
        if st["proof"] == "test" and not st.get("red"):
            out.append("a test seen failing first (flow.py red)")
        if st["proof"] == "baseline" and not st.get("baseline"):
            out.append("the tests before the change (flow.py baseline)")
        if (st.get("green") or {}).get("print") != now:
            out.append("tests passing on the final code (flow.py green)")
    if cfg["test_command"] and now not in ((st.get("full") or {}).get("print"), (st.get("tests_accepted") or {}).get("print")):
        out.append("the tests of the whole project on the final code (flow.py full)")
    rv = st.get("review") or {}
    if rv.get("print") != now:
        out.append("an independent review of the final code (agent harness:reviewer)")
    elif rv["verdict"] != "ok" and (st.get("dismissed") or {}).get("print") != now:
        out.append("the review verdict is '%s': fix it, or the user dismisses the findings (flow.py dismiss \"<why>\")" % rv["verdict"])
    risk = risky(root, cfg, st)
    if risk and (st.get("human_read") or {}).get("print") != now:
        out.append("the user's line by line reading of %s (/harness:end-phase or /harness:end-worktree shows them and asks)" % ", ".join(risk[:10]))
    if st.get("lane") not in ("trivial", "research") and not has_record(root, cfg):
        out.append("the work record of this branch (skill harness:record): work_record.py start \"<the work>\" --what \"<what changes>\"")
    waived = st.get("docs_ok") or []
    for page, hit in stale_pages(root, cfg, st):
        if page not in waived:
            out.append("%s explains %s: update it, or flow.py docs-ok \"%s\" \"<why it does not change>\"" % (page, ", ".join(hit[:3]), page))
    return out


def why_not_push(root, cfg, name=None, commit="HEAD"):
    """For the current branch as it is committed, or for another branch and the commit being pushed."""
    st = load(root, name)
    if not st:
        return None
    if st["stage"] in ("explore", "approved") and not st.get("n"):
        return ("the work of this branch is at the plan: nothing was built, tested or reviewed yet. Go on with /harness:implement, "
                "or the user leaves the flow")
    if st["stage"] != "closed":
        return "this phase is not closed. Run /harness:end-phase: tests, review and documentation come before the push"
    if st["closed"]["print"] != fingerprint(root, cfg, commit):
        return "the commits are not the code that was tested and reviewed. Commit what is missing, or close the phase again"
    return None


# Steps that belong to the person: the guard turns them into a question on their screen.
PERSON = {"approve": "Approve this plan? Code can be written after this.",
          "human-read": "The work is not closed yet. Did you read these files line by line?",
          "dismiss": "Dismiss the findings of the review?",
          "no-test": "Change code in this phase without a test first?",
          "accept-tests": "Close this phase without the tests of the whole project passing? The reason goes in the pull request.",
          "drop": "Leave the flow of this branch? After this, nothing asks for a plan, a test or a review.",
          "baseline first": "Change code with tests that already pass, instead of a new test that fails first?"}


def personal(st, step, proof):
    """Which question this step needs, or None."""
    lane = (st or {}).get("lane")
    if step == "start":
        return "baseline first" if proof == "baseline" and LANES.get(lane, "test") == "test" else None
    if step == "drop" and (not st or st.get("only_research")):
        return None
    return step if step in PERSON else None


def question(commands, root, cfg):
    """The question for the person, when a command line has one of their steps. It asks too much rather than too little."""
    words = [a for argv in commands for a in argv]
    st = load(root)
    proof = "baseline" if re.search(r"--proof[= ]+baseline", " ".join(words)) else None
    step = next((p for p in (personal(st, w, proof) for w in words if w in PERSON or w == "start") if p), None)
    if not step:
        after = [argv[i + 1] for argv in commands for i, a in enumerate(argv[:-1]) if a.replace("\\", "/").endswith("flow.py")]
        return "This command hides which step it runs. Is it yours to approve?" if any(re.match(r"[$`%]", a) for a in after) else None
    if step == "human-read" and st:
        extra = to_read(root, cfg, st)
    else:
        extra = " ".join(words[words.index(step) + 1:] if step in words else [])[:300]
        if step == "approve" and st:
            risk = next((b for a, b in zip(words, words[1:]) if a == "--risk"), "not said")
            extra = "[lane: %s%s. Touches money, imports or security: %s%s] %s" % (
                st.get("lane", "?"), ", no test first" if st.get("lane") == "trivial" else "", "NO" if risk == "none" else risk,
                "" if risk == "none" else ", so you will read its code line by line", re.sub(r"\s*--risk[= ]+\S+", "", extra))
    return "%s %s" % (PERSON[step], extra)


# pytest (FAILED x, ERROR x), unittest (FAIL: x, ERROR: x), dotnet test (Failed x [1 ms]), jest (FAIL file, \u2715 x (1 ms)).
# An ERROR with no colon counts only when a test id or a path follows: the rest is a line of some log.
FAILED = re.compile(r"^\s*(?:(?:FAILED|FAIL)\s+|ERROR\s+(?!\S+:\S+:\d+\s)(?=\S*(?:::|[/\\]|\.py\b))|(?:FAIL|ERROR):\s+|Failed\s+|[\u2715\u00d7]\s+)"
                    r"(.+?)(?:\s+-\s.*|\s+\[.*|\s+\(\d[\d.]*\s*m?s\))?\s*$", re.M)


DOTNET = re.compile(r"(?:Failed|Com falha):\s*(\d+),\s*(?:Passed|Aprovado):\s*(\d+)")          # one line per test project
DOTNET_ALL = re.compile(r"Test summary: total: \d+[,;] failed: (\d+)[,;] succeeded: (\d+)")     # the newer logger: the whole run
JEST = re.compile(r"^Tests:\s+(?:(\d+) failed, )?(?:\d+ skipped, )?(?:(\d+) passed, )?\d+ total", re.M)
PYTEST = re.compile(r"^(?:=+ )?((?:\d+ [a-z]+(?: [a-z]+)?(?:, )?)+) in [\d.]+s", re.M)                      # with -q there is no row of =
UNITTEST = re.compile(r"^Ran (\d+) tests? in .*?^(?:OK|FAILED)(?: \(([^)]*)\))?", re.M | re.S)


def counts(text):
    """(passed, failed) as the test runner said them, or None when the output has no summary this reads.
    A solution with several test projects prints one summary each: they are added."""
    num = lambda rx, s: sum(int(n) for n in re.findall(rx, s))
    whole = DOTNET_ALL.findall(text)
    if whole:
        return int(whole[-1][1]), int(whole[-1][0])
    each = DOTNET.findall(text)
    if each:
        return sum(int(p) for _, p in each), sum(int(f) for f, _ in each)
    best = []
    for m in JEST.finditer(text):
        best.append((m.start(), (int(m.group(2) or 0), int(m.group(1) or 0))))
    for m in PYTEST.finditer(text):
        if re.search(r"\b(?:passed|failed|errors?)\b", m.group(1)):
            best.append((m.start(), (num(r"(\d+) passed", m.group(1)), num(r"(\d+) (?:failed|errors?)", m.group(1)))))
    for m in UNITTEST.finditer(text):
        bad = num(r"(?:failures|errors)=(\d+)", m.group(2) or "")
        best.append((m.start(), (int(m.group(1)) - bad - num(r"skipped=(\d+)", m.group(2) or ""), bad)))
    return max(best)[1] if best else None


def failures(text):
    """Names of the tests a run says have failed, in the formats of the common runners. A test that already failed
    and now fails for another reason keeps its name, so it does not count as new."""
    return sorted(set(FAILED.findall(text)))


def _push(root):
    return _file(root).with_suffix(".push")


def closing_file(root):
    """There while the command that closes the work runs, for the status line: the person has nothing to type."""
    return tests_file(root).with_suffix(".closing")


def turn_over(root, tasks):
    """The session stopped: the closing is over, and the push it left open too, unless something in the background will
    wake it. Anything this cannot read counts as nothing running: at worst, the push asks once more."""
    if not (isinstance(tasks, list) and any(isinstance(t, dict) and t.get("status") == "running" for t in tasks)):
        _push(root).unlink(missing_ok=True)
        closing_file(root).unlink(missing_ok=True)


# What the tool sends as a message and nobody typed: an agent that ended, or another session.
NOT_TYPED = re.compile(r"\s*<(?:task-notification|agent-message|cross-session-message)\b")


def prompt(root, text):
    """Each message of the person. Only one that begins with the command that pushes leaves the push open, for this branch.
    The tool also sends, as a message, what an agent in the background or another session says: that changes nothing."""
    if NOT_TYPED.match(text or ""):
        return
    if re.match(r"\s*/(harness:)?(end-phase|end-worktree)\b", text or ""):
        _push(root).parent.mkdir(parents=True, exist_ok=True)
        _push(root).write_text(str(time.time()), encoding="utf-8")
        closing_file(root).write_text("", encoding="utf-8")
    else:
        _push(root).unlink(missing_ok=True)
        closing_file(root).unlink(missing_ok=True)


def push_called(root):
    """True once: the person called the command in their last message, less than an hour ago."""
    try:
        ts = float(_push(root).read_text(encoding="utf-8"))
        _push(root).unlink()
    except (OSError, ValueError):
        return False
    return time.time() - ts < 3600


def _ticket(root):
    return _file(root).with_suffix(".asked")


def _letters(text):
    return re.sub(r"\W", "", text).lower()


def asked(root, command):
    """The guard leaves this when it puts the question on the person's screen."""
    _ticket(root).parent.mkdir(parents=True, exist_ok=True)
    _ticket(root).write_text(json.dumps({"ts": time.time(), "command": _letters(command)}), encoding="utf-8")


def forget(root):
    """Another step began, so the question is over. If the person had said yes, its command has run already."""
    _ticket(root).unlink(missing_ok=True)


def was_asked(root, *said):
    """Inside a session, a step of the person only counts if this same command was on their screen just now."""
    if not in_agent():
        return True
    try:
        t = json.loads(_ticket(root).read_text(encoding="utf-8"))
        _ticket(root).unlink()
    except (OSError, ValueError):
        return False
    return time.time() - t["ts"] < 3600 and all(_letters(x) in t["command"] for x in said)
