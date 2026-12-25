"""One line under the prompt: branch, step, what waits for the person, the last tests the flow ran, cost, how full the conversation is.
Reads the JSON Claude Code sends."""
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "hooks" / "lib"))
import board
import phase
from common import repo_root


FRESH = 900       # seconds: the board is read again at each message of the person, not while the session works alone


def edited(root):
    f = phase.tests_file(root).with_suffix(".edit")
    return f.stat().st_mtime if f.is_file() else 0


def waits(root, st):
    """What asks the person to act, or changes what they would do now. Only while the work is open, and only files are read."""
    if st["stage"] not in ("approved", "build"):
        return []
    out, late = [], []
    both, seen = board.conflict(root)
    if both:
        what = "%s also changed in %s%s" % (*both[0], " (+%d)" % (len(both) - 1) if both[1:] else "")
        out.append("CONFLICT: " + what if time.time() - seen < FRESH else "conflict at %s: %s" % (time.strftime("%H:%M", time.localtime(seen)), what))
    try:
        n = json.loads(phase.left_file(root).read_text(encoding="utf-8"))
        if st["stage"] == "build" and n["ts"] >= edited(root):      # after an edit the count is of other code: say nothing
            if n["read"]:
                out.append("YOUR READING: %d file%s" % (n["read"], "s"[n["read"] == 1:]))
            late.append("%d left to close" % n["left"] if n["left"] else "ready to close")
    except (OSError, ValueError, KeyError):
        pass
    said = [st.get("risk") or "not said", (st.get("worst") or "none").replace("imports", "import"),
            "not said by the review" if (st.get("review") or {}).get("risk") == "unknown" else "none"]
    risk = [r for r in dict.fromkeys(said) if r != "none"]
    return out + (["risk: " + ", ".join(risk)] if risk else []) + late


def line(data):
    root = repo_root(data.get("cwd") or ".")
    st, out = phase.load(root), [board.here(root)]
    if st:
        out.append("phase %d: %s" % (st["n"], st["phase"]) if st["stage"] == "build" else st["stage"])
        out += waits(root, st)
    try:
        t = json.loads(phase.tests_file(root).read_text(encoding="utf-8"))
        said = ("%d passed, %d failed" % (t["passed"], t["failed"]) if t.get("passed") is not None else "failed" if t["code"] else "passed")
        if t["step"] == "red" and t["code"]:
            said += ", as the test of the phase must before the code"
        when = time.localtime(t["ts"])
        day = "" if time.strftime("%Y%m%d", when) == time.strftime("%Y%m%d") else time.strftime("%d %b ", when)
        if edited(root) > t["ts"]:
            said += ", code changed since"
        out.append("tests %s%s (%s): %s" % (day, time.strftime("%H:%M", when), t["step"], said))
    except (OSError, ValueError, KeyError):
        pass
    usd, used = (data.get("cost") or {}).get("total_cost_usd"), (data.get("context_window") or {}).get("used_percentage")
    if usd is not None:
        out.append("$%.2f" % usd)
    if used is not None:
        out.append("context %d%%" % round(used))
    return " | ".join(out)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        print(line(json.loads(sys.stdin.buffer.read().decode("utf-8"))))
    except Exception:
        print("harness: status not available")
