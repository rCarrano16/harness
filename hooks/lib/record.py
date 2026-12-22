"""The work record: one Markdown file per branch plus one per project. Format rules live here only."""
import hashlib
import os
import re
import time
from contextlib import contextmanager
from datetime import date
from pathlib import Path

from common import branch, common_dir

# (English, Portuguese): a file keeps the language it was born in.
WORK = {"what": ("What it is", "O que é"), "done": ("Done", "Pronto"), "left": ("Left", "Falta"),
        "step": ("Current step", "Passo atual"), "decision": ("Decisions", "Decisões"),
        "question": ("Open questions", "Perguntas abertas"), "user": ("Questions for the user", "Dúvidas para quem usa"),
        "resolved": ("Resolved", "Resolvido")}
PROJECT = {"what": WORK["what"], "decision": ("Project decisions", "Decisões do projeto"), "backlog": ("Backlog", "Backlog"),
           "waiting": ("Waiting on", "Esperando"), "risk": ("Risks and warnings", "Riscos e avisos"),
           "question": WORK["question"], "resolved": WORK["resolved"]}
OPEN = ("left", "question", "user", "backlog", "waiting", "risk")
NOTHING = re.compile(r"^-?\s*(nenhuma?|nada|none|nothing)\s*(\(|\.?$)", re.I)
ITEM_ID = re.compile(r"\[([a-z0-9][a-z0-9-]{1,40})\]")
DELIVERED = re.compile(r"(delivered in|entregue n[oa]|entregue em) (commit|pr)", re.I)
LIMIT = 220


def folder(cwd, cfg):
    if cfg.get("record_dir"):
        return Path(os.path.expanduser(cfg["record_dir"]))
    common = (common_dir(cwd) or Path(cwd)).as_posix()
    base = Path(os.environ.get("HARNESS_RECORDS") or Path.home() / ".harness" / "records")
    return base / ("%s-%s" % (Path(common).parent.name, hashlib.sha1(common.lower().encode()).hexdigest()[:6]))


def work_file(dir_, name):
    return Path(dir_) / (re.sub(r"[^\w.-]+", "-", name).strip("-") + ".md")


def project_file(dir_):
    pt = Path(dir_) / "projeto.md"
    return pt if pt.is_file() else Path(dir_) / "project.md"


def language(text):
    return 1 if re.search(r"^papel:", text, re.M) else 0


def new_work(branch_, title, what):
    parts = ["---\nrole: work in progress\nwork: %s\nbranch: %s\n---\n# %s\n" % (title, branch_, title)]
    parts += ["## %s\n%s\n" % (en, what if key == "what" else "") for key, (en, _) in WORK.items()]
    return "\n".join(parts)


def new_project(name):
    return "---\nrole: project\n---\n# %s\n\n" % name + "\n".join("## %s\n" % en for en, _ in PROJECT.values())


def _bounds(lines, titles):
    names = [t.lower() for t in titles]
    start = next((i for i, l in enumerate(lines) if l.startswith("## ") and l[3:].strip().lower() in names), None)
    if start is None:
        return None
    end = next((i for i in range(start + 1, len(lines)) if lines[i].startswith("## ")), len(lines))
    return start, end


def section(text, titles):
    lines = text.splitlines()
    b = _bounds(lines, titles)
    return [l for l in lines[b[0] + 1:b[1]] if l.strip()] if b else []


def items(text, titles):
    return [l for l in section(text, titles) if l.startswith("- ") and not NOTHING.match(l)]


def add(text, titles, line):
    """Append one item; a 'none' line leaves when the first real item arrives."""
    lines = text.splitlines()
    b = _bounds(lines, titles)
    if b is None:
        return text.rstrip("\n") + "\n\n## %s\n%s\n" % (titles[language(text)], line)
    body = [l for l in lines[b[0] + 1:b[1]] if l.strip() and not NOTHING.match(l)]
    return "\n".join(lines[:b[0] + 1] + body + [line, ""] + lines[b[1]:]).rstrip("\n") + "\n"


def replace(text, titles, line):
    lines = text.splitlines()
    b = _bounds(lines, titles)
    if b is None:
        return add(text, titles, line)
    return "\n".join(lines[:b[0] + 1] + [line, ""] + lines[b[1]:]).rstrip("\n") + "\n"


def remove_id(text, sections, id_):
    """Take the open item with this id out; return (text, the line or None)."""
    lines = text.splitlines()
    for key in OPEN:
        b = _bounds(lines, sections[key]) if key in sections else None
        for i in range(b[0] + 1, b[1]) if b else ():
            m = ITEM_ID.search(lines[i])
            if lines[i].startswith("- ") and m and m.group(1) == id_:
                gone = lines.pop(i)
                return "\n".join(lines).rstrip("\n") + "\n", gone
    return text, None


def make_id(text, taken):
    words = [w for w in re.sub(r"[^a-z0-9]+", " ", text.lower()).split() if len(w) > 2][:4]
    base = "-".join(words)[:34].strip("-")
    base, n = base if len(base) > 1 else "item", 2
    out = base
    while out in taken:
        out, n = "%s-%d" % (base, n), n + 1
    return out


def entry(text, id_=None):
    return "- %s%s: %s" % (date.today().isoformat(), " [%s]" % id_ if id_ else "", " ".join(text.split()))


@contextmanager
def lock(dir_):
    """One writer at a time: two worktrees share the project file."""
    dir_ = Path(dir_)
    dir_.mkdir(parents=True, exist_ok=True)
    f, until = dir_ / ".lock", time.time() + 10
    while True:
        try:
            os.close(os.open(f, os.O_CREAT | os.O_EXCL))
            break
        except (FileExistsError, PermissionError):
            try:
                if time.time() - f.stat().st_mtime > 30:      # left behind by a session that died
                    f.unlink()
                    continue
            except OSError:
                pass
            if time.time() > until:
                raise SystemExit("the record is locked by another session; try again")
            time.sleep(0.05)
    try:
        yield
    finally:
        f.unlink(missing_ok=True)


def save(path, text):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(text, encoding="utf-8", newline="\n")
    os.replace(tmp, path)


def current_step(dir_, branch_):
    f = work_file(dir_, branch_)
    if not branch_ or not f.is_file():
        return ""
    s = section(f.read_text(encoding="utf-8-sig"), WORK["step"])
    return s[0].lstrip("- ").strip() if s else ""
