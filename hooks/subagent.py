"""SubagentStart takes a snapshot; SubagentStop compares it and logs the cost.

The write guard sees the Edit and Write tools. This check also catches changes made through
the shell, because it looks at the files themselves.
"""
import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "lib"))
import phase
import runlog
from common import GENERATED, emit, fired, git, load_config, matches, read_input, repo_root, role, state_dir
from guard_scope import READ_ONLY, allowed

CHECKED = READ_ONLY | {"test-writer", "implementer"}


def snapshot(root):
    """HEAD plus a hash of each file that differs from it."""
    files = {}
    out = git(root, "status", "--porcelain=v1", "-z", "--untracked-files=all", "--no-renames") or ""
    for entry in out.split("\0"):
        if len(entry) > 3:
            f = Path(root) / entry[3:]
            files[entry[3:]] = hashlib.sha1(f.read_bytes()).hexdigest() if f.is_file() else "gone"
    return {"head": (git(root, "rev-parse", "HEAD") or "").strip(), "files": files}


def changed(root, before):
    now = snapshot(root)
    names = {f for f in set(now["files"]) | set(before["files"])
             if now["files"].get(f) != before["files"].get(f)}
    if now["head"] != before["head"]:
        names |= set((git(root, "diff", "--name-only", "--no-renames", "-z", before["head"], now["head"]) or "").split("\0"))
    return sorted(n for n in names if n and not matches(n, GENERATED))


def outside(snap, agent):
    """Changes since the start that this role may not make."""
    root = Path(snap["root"])
    cfg = load_config(root)
    return [(f, why) for f in changed(root, snap) for why in [allowed(agent, f, cfg)] if why]


def message(bad):
    return ("These changes are outside your role: %s. Undo exactly those changes, keep the rest, and "
            "report what you could not do." % "; ".join("%s (%s)" % b for b in bad[:20]))


def load_snap(data, state):
    f = state / "agents" / ((data.get("agent_id") or "") + ".json")
    return (f, json.loads(f.read_text(encoding="utf-8"))) if data.get("agent_id") and f.is_file() else (f, None)


def review_handback(data):
    """Some sessions deliver the report through a tool, before SubagentStop. Check it there.

    Returns the reason to refuse the report, at most twice; then it passes and stays on record.
    """
    agent, state = role(data), state_dir(data.get("cwd") or ".")
    f, snap = load_snap(data, state)
    if agent not in CHECKED or snap is None:
        return None
    bad = outside(snap, agent)
    snap["refused"] = snap.get("refused", 0) + bool(bad)
    snap["report"] = json.dumps(data.get("tool_input"))[-4000:]
    snap["delivered"] = not bad or snap["refused"] > 2
    f.write_text(json.dumps(snap), encoding="utf-8")
    return None if snap["delivered"] else message(bad)


UNCHECKED = ("The scope of the agent %s was not checked: the harness has no picture of the files from its start. "
             "Look at what it changed before accepting it, and run /harness:doctor.")


def log_violation(state, **row):
    with open(state / "violations.jsonl", "a", encoding="utf-8") as log:
        log.write(json.dumps(row) + "\n")


def tell_main(data, state):
    """After the Agent tool returns, the main session learns about what was left behind."""
    aid, log = (data.get("tool_response") or {}).get("agentId"), state / "violations.jsonl"
    rows = [json.loads(l) for l in log.read_text(encoding="utf-8").splitlines()] if aid and log.is_file() else []
    files = [f for r in rows if r["agent_id"] == aid for f in r["files"]]
    blind = [r["agent"] for r in rows if r["agent_id"] == aid and r.get("unchecked")]
    if blind and not files:
        emit({"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": UNCHECKED % blind[-1]}})
    if files:
        emit({"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext":
              "The harness found changes outside the role of this agent, not undone: %s. Do not accept its "
              "work as done. Show them to the user." % ", ".join(files)}})


def main():
    data = read_input()
    cwd = data.get("cwd") or "."
    state, event, agent = state_dir(cwd), data.get("hook_event_name"), role(data)
    fired(data, "Agent-result" if event == "PostToolUse" else event)
    if event == "PostToolUse":
        return tell_main(data, state)
    if not data.get("agent_id"):
        return
    f, snap = load_snap(data, state)
    if event == "SubagentStart":
        if agent in CHECKED:
            root = repo_root(cwd)
            f.parent.mkdir(exist_ok=True)
            f.write_text(json.dumps(dict(snapshot(root), root=str(root))), encoding="utf-8")
        return
    runlog.record_agent(data, state)
    if agent == "reviewer":
        root = repo_root(cwd)
        phase.reviewed(root, load_config(root), json.dumps([(snap or {}).get("report"), data.get("last_assistant_message")]))
    if agent not in CHECKED:
        return
    if snap is None:                           # its start was not seen: say it, never let it pass as checked
        log_violation(state, agent=agent, agent_id=data["agent_id"], files=[], unchecked=True)
        return emit({"systemMessage": UNCHECKED % agent})
    bad = outside(snap, agent)
    if bad and not snap.get("delivered") and not data.get("stop_hook_active"):
        return emit({"decision": "block", "reason": message(bad)})
    if bad:
        log_violation(state, agent=agent, agent_id=data["agent_id"], files=[b[0] for b in bad])
    f.unlink()


if __name__ == "__main__":
    main()
