"""PostToolUse: hide secrets and personal identifiers before the model reads the output."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "lib"))
import board
from common import emit, fired, load_config, read_input, repo_root, role
from secrets_rules import redact


def clean(value, kinds, cfg=None):
    if isinstance(value, str):
        text, found = redact(value, cfg)
        kinds += found
        return text
    if isinstance(value, list):
        return [clean(v, kinds, cfg) for v in value]
    if isinstance(value, dict):
        return {k: clean(v, kinds, cfg) for k, v in value.items()}
    return value


def out_of_role(data):
    """An agent that changed, through the shell, a file its role may not touch hears it now, not only when it ends."""
    if not data.get("agent_id") or data.get("tool_name") not in ("Bash", "PowerShell"):
        return ""
    try:
        import subagent
        from common import state_dir
        _, snap = subagent.load_snap(data, state_dir(data.get("cwd") or "."))
        bad = subagent.outside(snap, role(data)) if snap and role(data) in subagent.CHECKED else []
    except Exception:
        return ""                          # the check at the end of the agent still runs
    return subagent.message(bad) if bad else ""


def main():
    data = read_input()
    fired(data, "PostToolUse")
    kinds, news = [], ""
    try:                                   # a message from another session arrives at the next step
        news = "" if data.get("agent_id") else board.as_text(board.inbox(data.get("cwd") or "."))
    except Exception:
        pass                               # the secret check below must still run
    try:
        from formatter import after_edit
        news = "\n\n".join(x for x in (news, redact(after_edit(data))[0]) if x)
    except Exception as e:
        news = "\n\n".join(x for x in (news, "The formatter did not run (%s)." % type(e).__name__) if x)
    out = clean(data.get("tool_response"), kinds, load_config(repo_root(data.get("cwd") or ".")))
    news = "\n\n".join(x for x in (news, out_of_role(data)) if x)
    if kinds:
        emit({"hookSpecificOutput": {
            "hookEventName": "PostToolUse", "updatedToolOutput": out,
            "additionalContext": "The harness hid %d sensitive value(s) (%s). Never try to recover them. "
                                 "Tell the user which file they are in, without the value."
                                 % (len(kinds), ", ".join(sorted(set(kinds)))) + ("\n\n" + news if news else "")}})
    elif news:
        emit({"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": news}})


if __name__ == "__main__":
    try:
        main()
    except Exception:                      # fail closed: the output is withheld, not leaked
        emit({"decision": "block", "reason": "The harness could not check this output for secrets.",
              "hookSpecificOutput": {"hookEventName": "PostToolUse",
                                     "updatedToolOutput": "[withheld: the secret check failed]"}})
