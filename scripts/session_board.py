"""The board of this repository, for any tool that can run a command.

  session_board.py                              who is on what, files changed in two places, reservations
  session_board.py inbox                        messages for this branch (each one is shown once)
  session_board.py send <branch|all> "<text>"
  session_board.py name "<name of this session>" so the others can message it directly
  session_board.py reserve "<name>" ["<why>"]   something only one session may use: a migration number, a test database, a port
  session_board.py release "<name>"
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "hooks" / "lib"))
import board
import record
from common import load_config, repo_root
from secrets_rules import redact


def status(cwd, cfg):
    dir_, me, named = record.folder(cwd, cfg), board.here(cwd), board.names(cwd)
    print("this session: %s | %s" % (me, record.current_step(dir_, me) or "no record yet"))
    for o in board.refresh(cwd, cfg):
        step = record.current_step(dir_, o["branch"]) or "no record yet"
        print("%s | %s | %d file(s) changed | %s | session: %s" % (
            o["branch"], step, len(o["files"]), o["path"], named.get(o["branch"], "not named")))
        for f in o["both"]:
            print("  changed here too: %s" % f)
    for r in board.reservations(cwd):
        print("reserved: %s by %s%s" % (r["name"], r["by"], " (%s)" % r["why"] if r["why"] else ""))


def send(cwd, to, text):
    names = [t["branch"] for t in board.worktrees(cwd)]
    if redact(text)[1]:
        raise SystemExit("this message looks like it has a secret; it was not sent")
    if len(text) > 600:
        raise SystemExit("keep it under 600 characters; put the detail in the record and point to it")
    if to != "all" and to not in names:
        raise SystemExit("no worktree on '%s'. Branches here: %s" % (to, ", ".join(names)))
    board.send(cwd, to, text)
    print("sent to %s; it arrives at that session's next step" % to)


def main():
    for s in (sys.stdout, sys.stderr):
        s.reconfigure(encoding="utf-8")
    a, cwd = sys.argv[1:], repo_root(".")
    cmd = a[0] if a else "status"
    if cmd == "status":
        status(cwd, load_config(cwd))
    elif cmd == "inbox":
        print(board.as_text(board.inbox(cwd)) or "no new messages")
    elif cmd == "send" and len(a) >= 3:
        send(cwd, a[1], " ".join(" ".join(a[2:]).split()))
    elif cmd == "name" and len(a) >= 2:
        board.set_name(cwd, " ".join(a[1:]))
        print("this session is '%s' on the board" % " ".join(a[1:]))
    elif cmd == "reserve" and len(a) >= 2:
        old = board.reserve(cwd, a[1], " ".join(a[2:]))
        if old:
            raise SystemExit("taken: '%s' is reserved by %s%s" % (old["name"], old["by"], " (%s)" % old["why"] if old["why"] else ""))
        print("reserved: %s" % a[1])
    elif cmd == "release" and len(a) == 2:
        why = board.release(cwd, a[1])
        if why:
            raise SystemExit(why)
        print("released: %s" % a[1])
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main()
