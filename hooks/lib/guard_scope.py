"""Who may write what. The agent that writes a test never writes the code it tests."""
import re

import board
import phase
import shell
import os

from common import common_dir, matches, relative, resolve, role

READ_ONLY = {"explorer", "plan-critic", "reviewer", "verifier", "record-checker"}
# Tools that only read or talk. Anything else, while code is locked, is a question for the person.
_READS = {"Read", "Grep", "Glob", "LS", "WebSearch", "WebFetch", "NotebookRead", "BashOutput", "TaskOutput", "TaskStop",
          "KillShell", "KillBash", "SendMessage", "ListAgents", "Monitor", "ListMcpResourcesTool", "ReadMcpResourceTool",
          "ScheduleWakeup", "SendUserFile", "SubagentHandback", "EnterWorktree", "ExitWorktree", "PushNotification"}
_READ_VERB = re.compile(r"(?i)(^|_)(get|list|read|search|query|fetch|find|describe|show|view|status|check|whoami|guide|resolve|lookup)(_|$)")
_WRITE_VERB = re.compile(r"(?i)(^|_)(delete|remove|write|create|update|set|put|post|send|exec|execute|run|apply|drop|insert|push|merge|edit|"
                         r"move|rename|upload|deploy|trigger|cancel|kill|add|replace|patch|reset|restore|publish|approve)(_|$)")
_MOVES = {"mv", "rm", "rmdir", "cp", "ren", "rename", "del", "erase", "rd", "move", "copy", "xcopy", "robocopy", "ln", "mklink", "unlink",
          "move-item", "remove-item", "rename-item", "copy-item", "new-item", "mi", "ri", "rni", "cpi", "ni"}
_GIT_DIR = re.compile(r"(?i)(^|[\s/'\"=])\.git(/(harness|hooks)\b[^\s'\"]*)?/?['\"]?$")
_CONTROL = [".claude/harness.json", ".claude/harness.local.json", ".claude/settings.json",
            ".claude/settings.local.json"]


def allowed(agent, rel, cfg):
    """None when the agent may write the file; otherwise the reason."""
    test = matches(rel, cfg["test_paths"])
    if agent in READ_ONLY:
        return "%s only reads and reports" % agent
    if agent == "test-writer" and not test:
        return "test-writer writes tests only"
    if agent == "implementer" and test:
        return "implementer never changes a test; if the test is wrong, stop and report why"
    return None


def check(data, cwd, root, cfg, get_files):
    tool, ti = data.get("tool_name", ""), data.get("tool_input") or {}
    if not role(data):
        phase.forget(root)
    if tool in ("Edit", "Write", "NotebookEdit", "MultiEdit"):
        full = resolve(ti.get("file_path") or ti.get("notebook_path") or "", cwd)
        rel = relative(full, root)
        if "/.git/harness/" in full.lower():
            return "Blocked: evidence and logs are written by the harness, never by hand."
        if re.search(r"/\.git/(hooks/|(.*/)?config(\.worktree)?$)", full.lower().replace("\\", "/")):
            return "Blocked: the hooks of git and its configuration are the last lock of the push. A person changes them, in their own terminal."
        agent = role(data)
        there = os.path.dirname(full)
        while there and not os.path.isdir(there) and os.path.dirname(there) != there:
            there = os.path.dirname(there)
        mine, theirs = common_dir(root), common_dir(there) if os.path.isdir(there) else None
        if theirs and mine and os.path.realpath(theirs) != os.path.realpath(mine):
            if agent:
                return "Blocked: an agent writes only in the repository of its session ('%s')." % full
            return {"ask": "This writes in another repository (%s), where no plan, test or review of this work watches. "
                           "Is it yours to change from here?" % full}
        if agent:
            why = allowed(agent, rel, cfg)
            if why:
                return "Blocked: %s ('%s')." % (why, rel)
        if rel.lower() in _CONTROL:
            if agent:
                return "Blocked: an agent cannot change the guard rails ('%s')." % rel
            return {"ask": "This changes the harness guard rails (%s). Approve only if you asked for it." % rel}
        why = phase.why_not_write(root, rel, cfg)
        if why:
            return "Blocked: %s ('%s')." % (why, rel)
        phase.wrote(root, rel, cfg)
        if rel.lower().endswith("accepted.json"):
            return "Blocked: accepting a difference belongs to the user, not to an agent." if agent else {
                "ask": "Accept these differences between the old system and the new one? " + str(ti.get("new_string") or ti.get("content") or "")[:600]}
        hit = board.taken_by(root, rel)
        if hit:
            return {"ask": "'%s' was also changed in the worktree of %s. Wait for it, split the work, or go on? "
                           "The person decides." % (rel, ", ".join(hit))}
        return None
    if tool in ("Bash", "PowerShell"):
        cmd = (ti.get("command") or "").replace("\\", "/")
        if "flow.py" in cmd:
            q = phase.question(shell.commands(cmd, tool == "PowerShell"), root, cfg)
            if q and role(data):
                return "Blocked: this step belongs to the user, not to an agent."
            real = [c for c in shell.commands(cmd, tool == "PowerShell") if c and not c[0].startswith("$") and "=" not in c[0]
                    and shell.program(c) not in ("cd", "set-location", "pushd", "bash", "sh", "pwsh", "powershell", "cmd")]
            if q and len(real) > 1:
                return ("Blocked: a step of the user runs alone in its command, so their yes answers one thing. Run it alone; what "
                        "comes next goes in the next command.")
            if q:
                phase.asked(root, cmd)
                return {"ask": q}
        for argv in shell.commands(cmd, tool == "PowerShell"):
            if shell.program(argv) in _MOVES and any(_GIT_DIR.search(a.replace("\\", "/")) for a in argv[1:]):
                return "Blocked: the folder of git and the hooks in it are the last lock of the push. A person moves or removes them, in their own terminal."
        if re.search(r"(?i)\.harness/installed", cmd):
            return "Blocked: the note that this repository has the push check belongs to the person who installed it."
        if re.search(r"(?i)\.git/(harness/|hooks/|([\w./-]*/)?config\b)", cmd):
            for argv in shell.commands(cmd, tool == "PowerShell"):
                if shell.program(argv) not in ("ls", "cat", "type", "get-content", "gc", "head", "tail", "jq") \
                        or any(">" in a for a in argv):
                    return "Blocked: evidence, logs and the hooks of git are written by the harness or by a person, never by a session."
        cmd = re.sub(r"(?i)[\d*]?>+\s*(&\d|\$null|/dev/null)", " ", cmd)      # discarding output is not writing
        if re.search(r"(?i)\.claude/(harness|settings)(\.local)?\.json", cmd) and re.search(
                r"(?i)>|\b(tee|sed|rm|mv|cp|del|set-content|out-file|add-content|remove-item|python3?|node)\b", cmd):
            return {"ask": "This command touches the harness guard rails. Approve only if you asked for it."}
        return None
    name = tool.split("__")[-1].replace("-", "_")
    if tool in _READS or tool.startswith("mcp__") and _READ_VERB.search(name) and not _WRITE_VERB.search(name):
        return None
    why = phase.locked(root)
    if why:
        return {"ask": "Code is locked on this branch (%s), and the harness does not know what the tool '%s' changes. "
                       "Let it run?" % (why, tool)}
    return None
