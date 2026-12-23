"""First contact: find secrets and real data in a repository BEFORE any AI session opens it.

Runs without a model and without network. Never prints a value, only where it is.
    python first_contact.py <repo> [--history] [--json out.json]
"""
import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "hooks" / "lib"))
from common import DEFAULTS, git, load_config, matches, repo_root
from secrets_rules import PERSONAL, SECRETS, find

MAX = 5_000_000
DATA_EXT = {".csv", ".tsv", ".xlsx", ".xls", ".parquet", ".avro", ".sqlite", ".db", ".jsonl"}
HOST = re.compile(r"(?i)\b(?=[\w.-]*(?:\bprod(?:uction)?\b|prod[-.]|-prd\b))[a-z0-9][\w-]*(?:\.[\w-]+)+\b")
INSERTS = re.compile(r"(?i)^\s*insert\s+(?:into\s+)?", re.M)


def read(path):
    if path.stat().st_size > MAX:
        return None
    raw = path.read_bytes()
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):          # common in old .NET files
        return raw.decode("utf-16", "replace")
    return None if b"\0" in raw[:8000] else raw.decode("utf-8", "replace")


def scan(root):
    """Return (findings, production hosts, number of files)."""
    tracked = (git(root, "ls-files", "-z") or "").split("\0")
    others = (git(root, "ls-files", "-z", "-o", "--exclude-standard") or "").split("\0")
    ignored = [f for f in (git(root, "ls-files", "-z", "-o", "-i", "--exclude-standard") or "").split("\0")
               if f and matches(f, DEFAULTS["default_deny"])]
    found, hosts, names = [], {}, sorted({f for f in tracked + others + ignored if f})
    for rel in names:
        p, where = root / rel, "tracked" if rel in set(tracked) else "local"
        if not p.is_file():
            continue

        def add(level, kind, line=0):
            found.append({"level": level, "kind": kind, "file": rel, "line": line, "where": where})

        text = read(p)
        if matches(rel, DEFAULTS["default_deny"]) and not matches(rel, DEFAULTS["never_deny"]):
            add("review", "sensitive file name")
        if p.suffix.lower() in DATA_EXT:
            add("review", "data file")
        if text is None:
            if p.stat().st_size > MAX:
                add("review", "too large to scan")
            continue
        for kind, a, _ in find(text, SECRETS):
            add("secret", kind, text.count("\n", 0, a) + 1)
        for kind, a, _ in find(text, PERSONAL):
            add("personal", kind, text.count("\n", 0, a) + 1)
        if p.suffix.lower() == ".sql" and len(INSERTS.findall(text)) >= 20:
            add("review", "SQL file that loads many rows")
        for m in HOST.finditer(text):
            hosts.setdefault(m.group(0).lower(), "%s:%d" % (rel, text.count("\n", 0, m.start()) + 1))
    return found, hosts, len(names)


def scan_history(root):
    """Secrets that were removed from the files but are still in the git history."""
    p = subprocess.Popen(["git", "-C", str(root), "-c", "core.quotepath=off", "log", "--all", "-p", "-U0",
                          "--no-color", "--no-ext-diff", "--format=commit %h"], stdout=subprocess.PIPE)
    commit = path = ""
    hits = {}
    for raw in p.stdout:
        line = raw.decode("utf-8", "replace")
        if line.startswith("commit "):
            commit = line.split()[1]
        elif line.startswith("+++ "):
            path = line[6:].strip()
        elif line.startswith("+") and len(line) < 20000:
            for kind, _, _ in find(line, SECRETS):
                hits[(kind, path)] = commit              # ends with the oldest commit
    p.stdout.close()
    if p.wait():
        raise SystemExit("git log failed; the history was NOT checked")
    return [{"level": "secret", "kind": k, "file": f, "commit": c, "where": "history"} for (k, f), c in hits.items()]


def proposal(found, hosts):
    """What goes into harness.json. Sensitive names stay blocked until a human clears them."""
    deny = {f["file"] for f in found if f["level"] in ("secret", "personal") and f["where"] != "history"}
    deny |= {f["file"] for f in found if f["kind"] in ("data file", "SQL file that loads many rows")}
    # The first label is enough, and also covers tables or addresses the code does not mention yet.
    marks = {h.split(".")[0] if re.search(r"prod", h.split(".")[0]) and h.split(".")[0] not in ("prod", "production")
             else h for h in hosts}
    return {"deny_paths": sorted(deny), "production_markers": sorted(marks)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("repo", nargs="?", default=".")
    ap.add_argument("--history", action="store_true", help="also scan every commit (slower)")
    ap.add_argument("--json")
    a = ap.parse_args()
    if git(a.repo, "rev-parse") is None:
        raise SystemExit("not a git repository: %s" % a.repo)
    root = repo_root(a.repo)
    found, hosts, n = scan(root)
    if a.history:
        found += scan_history(root)
    cfg = load_config(root)
    print("First contact: %s (%d files%s)" % (root.name, n, ", with history" if a.history else ", history NOT scanned"))
    for level, title in (("secret", "SECRETS"), ("personal", "PERSONAL DATA"), ("review", "A HUMAN SHOULD LOOK")):
        rows = [f for f in found if f["level"] == level]
        print("\n%s: %d" % (title, len(rows)))
        for f in rows:
            at = "commit " + f["commit"] if "commit" in f else "line %d" % f["line"] if f["line"] else f["where"]
            clear = " [cleared]" if level == "review" and matches(f["file"], cfg["allow_paths"]) else ""
            print("  %-28s %s (%s)%s" % (f["kind"], f["file"], at, clear))
    print("\nPRODUCTION HOSTS: %d" % len(hosts))
    for h, at in sorted(hosts.items()):
        print("  %s (%s)" % (h, at))
    if any(f["level"] == "secret" and f["where"] != "local" for f in found):
        print("\nA committed secret is already exposed. Tell the team lead; the owner should rotate it.")
    if a.json:
        Path(a.json).write_text(json.dumps({"repo": root.name, "files": n, "history": a.history, "findings": found,
                                            "proposal": proposal(found, hosts)}, indent=1), encoding="utf-8")
    sys.exit(1 if any(f["level"] == "secret" for f in found) else 0)


if __name__ == "__main__":
    main()
