"""Three rows under the prompt. Where you are: branch, step. What matters now: your turn, tests, risk. What may run out: conversation, plan, memory, disk.
Reads the JSON Claude Code sends."""
import json
import os
import shutil
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "hooks" / "lib"))
import board
import phase
from common import repo_root


FRESH = 900       # seconds: the board is read again at each message of the person, not while the session works alone
COLORS = {"name": "36", "text": "", "quiet": "90", "good": "32", "warn": "33", "bad": "1;31", "turn": "38;5;16;48;5;220"}
# The words say it too: color is never alone. "turn" is a fixed black on a fixed yellow: a bold black is gray in many terminals.


def paint(kind, text):
    return text if os.environ.get("NO_COLOR") else "\x1b[0;%sm%s\x1b[0m" % (COLORS[kind], text)


def waits(root, st):
    """What asks the person to act, and the risk. Only while the work is open, and only files are read."""
    closing = phase.closing_file(root).is_file()
    if st["stage"] == "closed" and closing:
        return [paint("warn", "CLOSING: commit and push left, wait for the summary")], []
    if st["stage"] not in ("approved", "build"):
        return [], []
    out = []
    both, seen = board.conflict(root)
    if both:
        what = "%s also changed in %s%s" % (*both[0], " (+%d)" % (len(both) - 1) if both[1:] else "")
        out.append(paint("bad", "CONFLICT: " + what) if time.time() - seen < FRESH else
                   paint("warn", "conflict at %s: %s" % (time.strftime("%H:%M", time.localtime(seen)), what)))
    try:
        n = json.loads(phase.left_file(root).read_text(encoding="utf-8"))
        if st["stage"] == "build":      # an edit takes this file away: the count is of other code
            others = n["left"] - bool(n["read"])                    # the reading is one of the things left: not said twice
            if n["read"]:
                files = "%d file%s" % (n["read"], "s"[n["read"] == 1:])
                out.append(paint("turn", "YOUR TURN: read %s, the question comes on your screen" % files if closing else
                                 "YOUR TURN: /harness:end-phase, %s to read" % files))
            elif closing:
                out.append(paint("warn", "CLOSING: wait for the summary"))
            elif not others:
                out.append(paint("good", "READY: /harness:end-phase"))
            if others:
                out.append(paint("quiet", "%d step%s left" % (others, "s"[others == 1:])))
    except (OSError, ValueError, KeyError):
        pass
    said = [st.get("risk") or "not said", (st.get("worst") or "none").replace("imports", "import"),
            "not said by the review" if (st.get("review") or {}).get("risk") == "unknown" else "none"]
    risk = [r for r in dict.fromkeys(said) if r != "none"]
    return out, [paint("warn", "risk: " + ", ".join(risk))] if risk else []


def tests(root):
    """The color and the words follow what the flow decided, not only the exit code."""
    try:
        t = json.loads(phase.tests_file(root).read_text(encoding="utf-8"))
        red, whole = t["step"] == "red", t["step"] in ("full", "start") and not t.get("apart")
        ok = t.get("ok", red == bool(t["code"]))
        note = "" if not ok or not t["code"] else ", as expected before the code" if red else ", as before the change"
        fail, good = t.get("failed"), t.get("passed")
        said = "failed" if t["code"] else "passed"
        if good is not None:
            said = ", ".join(["%d failed" % fail] * bool(fail) + ["%d passed" % good] * bool(good or not fail))
        if note and not red and fail and good:                  # the note is about the failures, not about what passed
            said, note = "%d failed%s, %d passed" % (fail, note.replace(", as", " as"), good), ""
        if red and not ok:
            note = ", refused: " + ("it must fail before the code" if not t["code"] else "not the failure expected")
        when = time.localtime(t["ts"])
        day = "" if time.strftime("%Y%m%d", when) == time.strftime("%Y%m%d") else time.strftime("%d %b ", when)
        old = phase.tests_file(root).with_suffix(".edit").is_file()
        text = "%s: %s%s (%s%s)%s" % ("all tests" if whole else "tests of a phase" if t.get("apart") else "tests", said, note,
                                      day, time.strftime("%H:%M", when), ", code changed since" if old else "")
        return [paint("bad" if not ok else "warn" if old or t["code"] else "good", text)]
    except (OSError, ValueError, KeyError):
        return []


def level(value, warn, bad):
    return "bad" if value >= bad else "warn" if value >= warn else "quiet"


def memory():
    """(used, total) in bytes, or None where this does not know how to read it."""
    if os.name == "nt":
        import ctypes
        kind = ctypes.c_ulonglong
        m = type("M", (ctypes.Structure,), {"_fields_": [("size", ctypes.c_ulong), ("load", ctypes.c_ulong)] + [(n, kind) for n in ("total", "free", "a", "b", "c", "d", "e")]})()
        m.size = ctypes.sizeof(m)
        return (m.total - m.free, m.total) if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m)) else None
    f = Path("/proc/meminfo")
    if not f.is_file():
        return None
    kb = {k: int(v.split()[0]) * 1024 for k, v in (row.split(":", 1) for row in f.read_text().splitlines())}
    return kb["MemTotal"] - kb["MemAvailable"], kb["MemTotal"]


def extras(data, root):
    """The third row. Each item fails alone: a field that changed its shape never takes away the rows above."""
    get = lambda *keys: (data.get(keys[0]) or {}).get(keys[1])
    gb = 1024 ** 3

    def model():
        return "text", " ".join(filter(None, (get("model", "display_name"), get("effort", "level"))))

    def context():
        used = get("context_window", "used_percentage")
        return level(used, 70, 90), "context %d%%" % round(used)

    def week():                                 # only with a subscription, and after the first answer
        w = get("rate_limits", "seven_day")
        text = "week %d%%" % round(w["used_percentage"])
        try:                                    # the hour, not what is left: the row is only drawn again when something happens
            if 0 < w["resets_at"] - time.time() < 8 * 86400:
                text += ", resets " + time.strftime("%a %H:%M", time.localtime(w["resets_at"]))
        except (KeyError, TypeError):
            pass
        return level(w["used_percentage"], 70, 90), text

    def cost():
        return "quiet", "~$%.2f" % get("cost", "total_cost_usd")

    def ram():
        used, total = memory()
        return level(100 * used / total, 85, 95), "RAM %.1f of %.1f GB" % (used / gb, total / gb)

    def disk():
        d = shutil.disk_usage(root)
        return "bad" if d.free < 5 * gb else "warn" if d.free < min(20 * gb, d.total / 10) else "quiet", "disk %d GB free" % (d.free / gb)

    out = []
    for item in (model, context, week, cost, ram, disk):
        try:
            kind, text = item()
            if text:
                out.append(paint(kind, text))
        except Exception:
            pass
    return out


def line(data):
    root = repo_root(data.get("cwd") or ".")
    st, top, turn, risk = phase.load(root), [paint("name", board.here(root))], [], []
    if st:
        top.append(paint("text", "phase %d: %s" % (st["n"], st["phase"]) if st["stage"] == "build" else st["stage"]))
        turn, risk = waits(root, st)
    return "\n".join(paint("quiet", " | ").join(row) for row in (top, turn + tests(root) + risk, extras(data, root)) if row)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")
    try:
        print(line(json.loads(sys.stdin.buffer.read().decode("utf-8"))))
    except Exception:
        print("harness: status not available")
