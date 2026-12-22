"""One line under the prompt: branch, step, cost, how full the conversation is. Reads the JSON Claude Code sends."""
import json
import sys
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
