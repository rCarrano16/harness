"""Stop and SessionEnd: record tokens, time and cost of the main session, by stage."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "lib"))
import runlog
from common import fired, read_input, state_dir

if __name__ == "__main__":
    data = read_input()
    fired(data, data.get("hook_event_name"))
    runlog.record_session(data, state_dir(data.get("cwd") or "."))
