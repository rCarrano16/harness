"""SessionStart and UserPromptSubmit: say what this session cannot see by itself. Never blocks."""
import json
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "lib"))
import board
import phase
import record
from common import emit, fired, git, is_doc, load_config, matches, read_input, repo_root, state_dir

STALE = 900                                    # seconds of code changes the record may lag behind


FIRST, STEP = 140_000, 60_000                  # tokens read again at every call: where it starts to weigh on cost


def size_note(data, root):
    """Say once per step that the conversation got long."""
    try:
        with open(os.path.expanduser(data.get("transcript_path") or ""), "rb") as f:
            f.seek(0, 2)
            f.seek(max(0, f.tell() - 400_000))
            lines = f.read().decode("utf-8", "replace").splitlines()
    except OSError:
        return ""
    total = 0
    for line in reversed(lines):
        if '"usage"' not in line or '"assistant"' not in line:
            continue
        try:
            d = json.loads(line)
        except ValueError:
            continue
        u = (d.get("message") or {}).get("usage")
        if u and not d.get("isSidechain"):
            total = sum(u.get(k) or 0 for k in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"))
            break
    level = 0 if total < FIRST else 1 + (total - FIRST) // STEP
    f = alive(data, root)
    before = int(f.read_text() or 0) if f.is_file() else 0
    f.write_text(str(level))
    if level <= before:
        return ""
    return ("This conversation holds about %d thousand tokens, read again at every call. At the next natural stop, bring the work "
            "record up to date and suggest /compact, or /harness:end-session and a new session." % round(total / 1000))


def alive(data, root):
    d = state_dir(root) / "alive"
    d.mkdir(parents=True, exist_ok=True)
    return d / (re.sub(r"[^\w-]", "", data.get("session_id") or "") or "unknown")


def record_note(root, cfg, me, work):
    if matches(me, cfg["protected_branches"]):
        return ""
    code = [Path(root) / f for f in board.dirty(root) if not is_doc(f, cfg) and not f.startswith(".claude/")]
    newest = max((f.stat().st_mtime for f in code if f.is_file()), default=0)
    if newest and not work.is_file():
        return "Code changed on '%s' and it has no work record. Start one (skill harness:record)." % me
    if newest and newest - work.stat().st_mtime > STALE:
        return "Code changed after the last update of the work record. Update it in this answer (skill harness:record)."
    return ""


def notes(data, starting):
    root = repo_root(data.get("cwd") or ".")
    if git(root, "rev-parse", "HEAD") is None:
        return []
    phase.forget(root)
    phase.prompt(root, None if starting else data.get("prompt"))
    if starting or not alive(data, root).is_file():
        alive(data, root).write_text("0")
    cfg, out = load_config(root), []
    dir_, me = record.folder(root, cfg), board.here(root)
    others = board.refresh(root, cfg)
    if starting:
        step = record.current_step(dir_, me)
        out.append("Work record of '%s', current step: %s" % (me, step) if step else "")
        if others:
            out.append("Other worktrees of this repository:\n" + "\n".join(
                "- %s: %s" % (o["branch"], record.current_step(dir_, o["branch"]) or "no record") for o in others[:10]))
    both = ["%s (also in %s)" % (f, o["branch"]) for o in others for f in o["both"]]
    if both:
        out.append("Files changed here and in another worktree: %s. If the user does not know yet, say it and agree "
                   "on the order with the other session (skill harness:sessions)." % ", ".join(both[:10]))
    out.append(board.as_text(board.inbox(root)))
    if not starting:
        out.append(record_note(root, cfg, me, record.work_file(dir_, me)))
        out.append(size_note(data, root))
    try:                                       # last and apart: it is for the status line, and must not take the notes away
        st = phase.load(root)
        if st and st["stage"] == "build":
            phase.note_left(root, cfg, st)
    except Exception:
        pass
    return [o for o in out if o]


if __name__ == "__main__":
    data = read_input()
    event = data.get("hook_event_name")
    fired(data, event)
    try:
        text = "\n\n".join(notes(data, event == "SessionStart"))
    except Exception as e:                     # a helper, not a guard: say it failed and let the work go on
        text = "The harness could not read the board (%s). Tell the user to run /harness:doctor." % type(e).__name__
    if text:
        emit({"hookSpecificOutput": {"hookEventName": event, "additionalContext": text}})
