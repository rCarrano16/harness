"""Write the work record without getting the format wrong: date, id, section and lock are done here.

  work_record.py start "<the work in one sentence>" --what "<what changes and for whom>"
  work_record.py done|step "<text>"
  work_record.py decision "<what>" --why "<reason>" [--project]
  work_record.py left|question|user "<text>" [--id <id>]         open item of this branch
  work_record.py waiting|risk|backlog "<text>" [--id <id>]       open item of the project
  work_record.py resolve <id> "<how, and by whom>"
  work_record.py delivered commit|PR <hash or number>            what is still open moves to the project file
  work_record.py show [--all] | path
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "hooks" / "lib"))
import record as r
from common import common_dir, load_config, repo_root
from secrets_rules import redact

ACTIONS = ["start", "done", "step", "decision", "left", "question", "user", "waiting", "risk", "backlog", "resolve",
           "delivered", "show", "path"]


def read(path):
    return path.read_text(encoding="utf-8-sig") if path.is_file() else ""


def resolve(files, id_, how):
    if not how:
        raise SystemExit("say how it was resolved, and by whom")
    for path, sections in files:
        body, line = r.remove_id(read(path), sections, id_)
        if line:
            r.save(path, r.add(body, sections["resolved"], r.entry(how, id_)))
            return print("resolved [%s]" % id_)
    raise SystemExit("no open item [%s] in this branch or in the project" % id_)


def deliver(work, project, args):
    """A delivered file stops being read as current, so what is open moves to the project file first."""
    if len(args) != 2 or args[0].lower() not in ("commit", "pr"):
        raise SystemExit("use: delivered commit <hash>, or delivered PR <number>")
    body, pbody, moved = read(work), read(project), 0
    for key, dest in (("question", "question"), ("left", "backlog"), ("user", "waiting")):
        for line in r.items(body, r.WORK[key]):
            pbody, moved = r.add(pbody, r.PROJECT[dest], line), moved + 1
        body = r.replace(body, r.WORK[key], "- none (%s)" % r.date.today().isoformat())
    r.save(project, pbody)                     # first, so nothing is lost if the next write fails
    kind = "PR" if args[0].lower() == "pr" else "commit"
    r.save(work, r.add(body, r.WORK["done"], r.entry("delivered in %s %s" % (kind, args[1]))))
    print("delivered; %d open item(s) moved to the project file" % moved)


def write(a, text, dir_, work, project):
    to_project = a.action in ("waiting", "risk", "backlog") or a.project
    path, sections = (project, r.PROJECT) if to_project else (work, r.WORK)
    body = read(path)
    if a.action == "step":
        body = r.replace(body, r.WORK["step"], " ".join(text.split()))
    elif a.action == "decision":
        line = r.entry("%s. Why: %s" % (text.rstrip("."), a.why or "no reason given"))
        body = r.add(body, sections["decision"], line)
    elif a.action == "done":
        if r.DELIVERED.search(text):
            raise SystemExit("use 'delivered', so open items are not lost")
        body = r.add(body, r.WORK["done"], r.entry(text))
    else:
        if a.id and not r.ITEM_ID.fullmatch("[%s]" % a.id):
            raise SystemExit("id: lowercase letters, digits and hyphens, 2 to 41 characters")
        taken = {m for f in dir_.glob("*.md") for m in r.ITEM_ID.findall(read(f))}
        if a.id in taken:
            raise SystemExit("id [%s] already exists; an id is never reused" % a.id)
        id_ = a.id or r.make_id(text, taken)
        body = r.add(body, sections[a.action], r.entry(text, id_))
        print("[%s]" % id_)
    r.save(path, body)
    if len(text) > r.LIMIT:
        print("note: over %d characters; readers may cut the end" % r.LIMIT)


def main():
    for s in (sys.stdout, sys.stderr):
        s.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("action", choices=ACTIONS)
    ap.add_argument("text", nargs="*")
    for o in ("--what", "--why"):
        ap.add_argument(o, default="")
    ap.add_argument("--id")
    ap.add_argument("--project", action="store_true")
    ap.add_argument("--all", action="store_true")
    a = ap.parse_args()
    root = repo_root(".")
    dir_, branch = r.folder(root, load_config(root)), r.branch(root)
    work, project = r.work_file(dir_, branch), r.project_file(dir_)
    if a.action == "path":
        return print(work.as_posix())
    if a.action == "show":
        for f in sorted(dir_.glob("*.md")) if a.all else [project, work]:
            if f.is_file():
                print("=== %s\n%s" % (f.name, read(f)))
        return
    text = " ".join(a.text)
    if not branch:
        raise SystemExit("detached HEAD: create a branch first, the record is named after it")
    if not text:
        raise SystemExit("%s needs a text" % a.action)
    if redact(" ".join([text, a.what, a.why]))[1]:
        raise SystemExit("this text looks like it has a secret or personal identifier; the record never holds one")
    with r.lock(dir_):
        if not project.is_file():
            r.save(project, r.new_project((common_dir(root) or root / "x").parent.name))
        if a.action == "start":
            if work.is_file():
                return print("already there: %s" % work.name)
            r.save(work, r.new_work(branch, " ".join(text.split()), " ".join(a.what.split())))
            return print("created %s" % work.name)
        if a.action == "resolve":
            return resolve(((work, r.WORK), (project, r.PROJECT)), a.text[0].strip("[]"), " ".join(a.text[1:]))
        if not work.is_file() and a.action not in ("waiting", "risk", "backlog") and not a.project:
            raise SystemExit("no record for '%s' yet: use start" % branch)
        if a.action == "delivered":
            return deliver(work, project, a.text)
        write(a, text, dir_, work, project)


if __name__ == "__main__":
    main()
