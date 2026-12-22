"""Cost and time by task, stage, agent and model.
    python cost.py [repo] [--task 4105] [--session ID] [--json]
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "hooks" / "lib"))
from common import state_dir

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("repo", nargs="?", default=".")
    ap.add_argument("--task")
    ap.add_argument("--session")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    rows = []
    for f in sorted((state_dir(a.repo) / "runs").glob("*.json")):
        for r in json.loads(f.read_text(encoding="utf-8")):
            if (not a.task or r["task"] == a.task) and (not a.session or r["session"] == a.session):
                rows += [dict(m, task=r["task"] or "-", stage=r["stage"], agent=r["agent"], model=name,
                              seconds=r["seconds"], start=r["start"]) for name, m in r["models"].items()]
    rows.sort(key=lambda r: r["start"])
    if a.json:
        print(json.dumps(rows, indent=1))
        sys.exit()
    fmt = "%-12s %-10s %-20s %-18s %6s %9s %11s %8s %7s %9s"
    print(fmt % ("task", "stage", "agent", "model", "calls", "new in", "from cache", "output", "min", "USD"))
    for r in rows:
        print(fmt % (r["task"], r["stage"], r["agent"], r["model"].replace("claude-", ""), r["calls"],
                     r["input"] + r["cache_write"], r["cache_read"], r["output"], "%.1f" % (r["seconds"] / 60),
                     "unknown" if r["usd"] is None else "%.4f" % r["usd"]))
    known = [r["usd"] for r in rows if r["usd"] is not None]
    print("total: USD %.4f at list price%s" % (sum(known), "" if len(known) == len(rows) else " (some models have no price)"))
