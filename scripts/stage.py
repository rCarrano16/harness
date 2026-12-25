"""Mark where the session is, so cost and time land on the right stage.
    python stage.py <task> <stage>
"""
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "hooks" / "lib"))
from common import session_id, state_dir


def mark(cwd, task, stage):
    session = session_id() or sys.exit("no session: this runs inside a session of the tool")
    ts = datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
    with open(state_dir(cwd) / "stages.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps({"session": session, "ts": ts, "task": task, "stage": stage}) + "\n")


if __name__ == "__main__":
    if len(sys.argv) != 3 or sys.argv[1].startswith("-"):
        print(__doc__)
        sys.exit(0 if sys.argv[1:2] in (["--help"], ["-h"]) else 2)
    mark(".", *sys.argv[1:3])
    print("stage: %s / %s" % tuple(sys.argv[1:3]))
