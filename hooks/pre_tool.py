"""PreToolUse: one process runs every guard. Any crash blocks the call (onFailure: block)."""
import json
import os
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "lib"))
import guard_data
import guard_git
import guard_scope
from common import emit, fired, git, load_config, push_check_gone, read_input, repo_root, state_dir

GUARDS = (guard_data, guard_git, guard_scope)
_FREE = {"Glob", "TodoWrite", "TaskCreate", "TaskUpdate", "TaskList", "TaskGet", "Agent", "Skill",
         "AskUserQuestion", "ToolSearch", "EnterPlanMode", "ExitPlanMode"}


# The doctor asks for this exact command to be refused: it proves that a refusal holds here, not only that a hook ran.
PROBE = re.compile(r"""^\s*python[\w.]*\s+["']?[^"'|&;<>\n]*doctor\.py["']?\s+--probe\s*$""")


def decide(data):
    """Return None (no opinion), ('deny', reason) or ('ask', reason)."""
    if data.get("tool_name") in _FREE:
        return None
    if data.get("tool_name") == "SubagentHandback":
        from subagent import review_handback
        why = review_handback(data)
        return ("deny", why) if why else None
    cwd = data.get("cwd") or "."
    root = repo_root(cwd)
    gone = push_check_gone(root)
    if gone:
        return "deny", gone
    cfg = load_config(root)
    cache = {}

    def files(ignored=False):
        """Files git knows; with ignored=True, also the ignored ones with a sensitive name."""
        if ignored not in cache:
            names = (git(root, "ls-files", "-co", "--exclude-standard") or "").splitlines()
            if ignored:
                specs = [":(glob,icase)" + (p if p.startswith("**/") else "**/" + p) for p in cfg["default_deny"] + cfg["deny_paths"]]
                names += (git(root, "ls-files", "-oi", "--exclude-standard", "--", *specs) or "").splitlines()
            cache[ignored] = names
        return cache[ignored]

    ask = None
    for guard in GUARDS:
        r = guard.check(data, cwd, root, cfg, files)
        if isinstance(r, dict):
            ask = ask or ("ask", r["ask"])
        elif r:
            return "deny", r
    return ask


def keep(data, r):
    """For the doctor. Losing a line is better than blocking a call."""
    try:
        guard = next((g for w, g in (("shared branch", "git"), ("push", "git"), ("phase", "phase"), ("plan", "phase"), ("worktree", "board"),
                                     ("role", "scope"), ("only", "scope")) if w in r[1]), "data")
        with open(state_dir(os.environ.get("CLAUDE_PROJECT_DIR") or data.get("cwd") or ".") / "stopped.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps({"ts": time.time(), "tool": data.get("tool_name"), "decision": r[0], "guard": guard, "reason": r[1][:160]}) + "\n")
    except OSError:
        pass


def main():
    data = read_input()
    fired(data, "PreToolUse")
    if data.get("tool_name") in ("Bash", "PowerShell") and PROBE.match((data.get("tool_input") or {}).get("command") or ""):
        fired(data, "refused")
        return emit({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                            "permissionDecisionReason": "Harness test: this refusal is the expected result. Go on with the doctor."}})
    r = decide(data)
    if r:
        keep(data, r)
        emit({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": r[0],
                                     "permissionDecisionReason": r[1]}})


if __name__ == "__main__":
    main()
