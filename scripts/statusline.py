"""One line under the prompt: branch, step, the last tests the flow ran, cost, how full the conversation is.
Reads the JSON Claude Code sends."""
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "hooks" / "lib"))
import board
import phase
from common import repo_root


def line(data):
    root = repo_root(data.get("cwd") or ".")
    st, out = phase.load(root), [board.here(root)]
    if st:
        out.append("phase %d: %s" % (st["n"], st["phase"]) if st["stage"] == "build" else st["stage"])
    try:
        t = json.loads(phase.tests_file(root).read_text(encoding="utf-8"))
        said = ("%d passed, %d failed" % (t["passed"], t["failed"]) if t.get("passed") is not None else "failed" if t["code"] else "passed")
        if t["step"] == "red" and t["code"]:
            said += ", as the test of the phase must before the code"
        when = time.localtime(t["ts"])
        day = "" if time.strftime("%Y%m%d", when) == time.strftime("%Y%m%d") else time.strftime("%d %b ", when)
        edit = phase.tests_file(root).with_suffix(".edit")
        if edit.is_file() and edit.stat().st_mtime > t["ts"]:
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
