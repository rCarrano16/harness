"""Stop and SessionEnd: record tokens, time and cost of the main session, by stage."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "lib"))
import phase
import runlog
from common import fired, read_input, repo_root, state_dir

if __name__ == "__main__":
    data = read_input()
    fired(data, data.get("hook_event_name"))
    try:
        phase.turn_over(repo_root(data.get("cwd") or "."), data.get("background_tasks"))
    except Exception:                              # no repository, or no state of the flow: nothing was left open
        pass
    runlog.record_session(data, state_dir(data.get("cwd") or "."))
