"""The same invented cases on the old system and on the new one, compared to the cent.

    python parity.py old <folder> [--source <old code file> ...] -- <command that runs the old system>       records old.jsonl
    python parity.py compare <folder> -- <command that runs the new system>   needs no access to the old one

<folder>/cases.jsonl has one JSON per line: {"id": "half-cent", "why": "...", "in": {...}}
Or <folder>/cases.csv, to edit in a spreadsheet: columns id and why, then one per input. An empty cell is null, a cell that
starts with [ or { is JSON, and everything else is text.
With --source, the old code is remembered: when it changes on this machine, compare asks to record again.
Each command reads those lines on its standard input and writes one line per case: {"id": "...", "out": {...}} or
{"id": "...", "error": "<kind>"}. Amounts go as text ("10.50"), so nothing is lost on the way.
<folder>/accepted.json lists the differences a person accepted: [{"id", "field", "old", "new", "why", "who"}]
<folder>/caught.json is written by the first compare that shows a difference. Until it exists, an equal compare fails:
a comparison never seen catching an error proves nothing.
"""
import csv
import hashlib
import io
import json
import shutil
import subprocess
import sys
import time
from decimal import Decimal, InvalidOperation
from pathlib import Path


def stop(text):
    print(text)
    sys.exit(1)


def load(text, what):
    rows = {}
    for n, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            continue
        try:
            r = json.loads(line, parse_float=Decimal)
            key = r["id"]
        except (ValueError, KeyError, TypeError):
            stop("%s, line %d is not a JSON object with an id: %s" % (what, n, line[:200]))
        if key in rows:
            stop("%s: the id '%s' appears twice" % (what, key))
        rows[key] = r
    return rows


def table(text):
    """The spreadsheet as the same lines a person would otherwise write by hand."""
    head = text.splitlines()[0] if text.strip() else ""
    rows = list(csv.reader(io.StringIO(text), delimiter=";" if head.count(";") > head.count(",") else ","))
    names = [c.strip() for c in rows[0]] if rows else []
    if "id" not in names or "why" not in names or len(set(names)) < len(names):
        stop("cases.csv needs the columns id and why, and no name twice")
    out = []
    for n, r in enumerate(rows[1:], 2):
        if not any(c.strip() for c in r):
            continue
        if len(r) != len(names):
            stop("cases.csv, line %d has %d cells, not %d" % (n, len(r), len(names)))
        c = dict(zip(names, r))
        try:
            data = {k: None if v == "" else json.loads(v) if v[0] in "[{" else v for k, v in c.items() if k not in ("id", "why")}
        except ValueError:
            stop("cases.csv, line %d has a cell that is not valid JSON" % n)
        out.append(json.dumps({"id": c["id"], "why": c["why"], "in": data}, ensure_ascii=False))
    return ("\n".join(out) + "\n").encode("utf-8")


def digest(path):
    return hashlib.sha256(Path(path).read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def run(cmd, cases):
    exe = shutil.which(cmd[0]) if cmd else None
    if not exe:
        stop("give a command that exists after --")
    r = subprocess.run([exe, *cmd[1:]], input=cases, stdout=subprocess.PIPE)
    if r.returncode:
        stop("the command failed with code %d; nothing was compared" % r.returncode)
    return r.stdout.decode("utf-8", "replace")


def complete(rows, cases, what):
    gone, extra = [i for i in cases if i not in rows], [i for i in rows if i not in cases]
    if gone or extra:
        stop("%s: no answer for %s; unknown ids %s" % (what, gone[:10], extra[:10]))
    for i, r in rows.items():
        if ("out" in r) == ("error" in r) or ("out" in r and not isinstance(r["out"], dict)):
            stop("%s: case '%s' needs either out (an object) or error" % (what, i))


def same(a, b):
    """1.5 equals 1.50. Anything that is not a number compares as it is: None is not zero."""
    if isinstance(a, bool) or isinstance(b, bool) or a is None or b is None:
        return a is b
    try:
        return Decimal(str(a)) == Decimal(str(b))
    except InvalidOperation:
        return a == b


def flat(row):
    if "error" in row:
        return {"(error)": row["error"]}
    out = {}

    def walk(v, at):
        if isinstance(v, dict) and v:
            for k, x in v.items():
                walk(x, at + "." + k if at else k)
        elif isinstance(v, list) and v:
            for n, x in enumerate(v):
                walk(x, "%s[%d]" % (at, n))
        else:
            out[at] = v
    walk(row["out"], "")
    return out


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    argv = sys.argv[1:]
    cut = argv.index("--") if "--" in argv else 0
    sources = argv[3:cut]
    if cut < 2 or argv[0] not in ("old", "compare") or (cut > 2 and (argv[0] != "old" or argv[2] != "--source" or not sources)):
        stop(__doc__)
    what, folder, cmd = argv[0], Path(argv[1]), argv[cut + 1:]
    sheet = folder / "cases.csv"
    if sheet.is_file() and (folder / "cases.jsonl").is_file():
        stop("there is a cases.csv and a cases.jsonl. Keep one")
    raw = table(sheet.read_text(encoding="utf-8-sig")) if sheet.is_file() else (folder / "cases.jsonl").read_bytes()
    cases = load(raw.decode("utf-8"), "cases")
    if not cases:
        stop("there is no case")
    stamp = hashlib.sha256(raw.replace(b"\r\n", b"\n")).hexdigest()
    kept = folder / "old.jsonl"
    if what == "old":
        text = run(cmd, raw)
        rows = load(text, "old system")
        complete(rows, cases, "old system")
        head = {"id": "(recorded)", "cases": stamp, "command": cmd, "on": time.strftime("%Y-%m-%d"),
                "source": {Path(s).resolve().as_posix(): digest(s) for s in sources}}
        kept.write_text("\n".join([json.dumps(head)] + [json.dumps(rows[i], default=str, ensure_ascii=False) for i in cases]) + "\n",
                        encoding="utf-8", newline="\n")
        fields = {}
        for r in rows.values():
            for k, v in flat(r).items():
                fields.setdefault(k, set()).add(str(v))
        print("recorded %d cases, %d of them errors" % (len(rows), sum("error" in r for r in rows.values())))
        for k, v in fields.items():
            if len(v) == 1 and len(rows) > 1 and k != "(error)":
                print("weak: '%s' is always %s, so no case tests it" % (k, next(iter(v))))
        return
    if not kept.is_file():
        stop("old.jsonl is missing: record the old system first")
    old = load(kept.read_text(encoding="utf-8"), "old.jsonl")
    head = old.pop("(recorded)", {})
    if head.get("cases") != stamp:
        stop("the cases changed after the old system was recorded. Record it again")
    moved = [s for s, h in (head.get("source") or {}).items() if Path(s).is_file() and digest(s) != h]
    if moved:
        stop("the old code changed after it was recorded: %s. Record it again" % ", ".join(moved))
    complete(old, cases, "old.jsonl")
    new = load(run(cmd, raw), "new system")
    complete(new, cases, "new system")
    f = folder / "accepted.json"
    accepted = json.loads(f.read_text(encoding="utf-8"), parse_float=Decimal) if f.is_file() else []
    for x in accepted:
        if not all(str(x.get(k) or "").strip() for k in ("id", "field", "why", "who")) or "old" not in x or "new" not in x:
            stop("accepted.json: each entry needs id, field, old, new, why and who: %s" % x)
    used, diffs, equal = [], [], 0
    for i in cases:
        a, b, clean = flat(old[i]), flat(new[i]), True
        for k in list(a) + [k for k in b if k not in a]:
            va, vb = a.get(k, "(absent)"), b.get(k, "(absent)")
            if same(va, vb):
                continue
            clean = False
            hit = next((n for n, x in enumerate(accepted) if x["id"] == i and x["field"] == k and same(x["old"], va) and same(x["new"], vb)), None)
            if hit is None:
                diffs.append("%s | %s | old %s | new %s | %s" % (i, k, va, vb, cases[i].get("why", "")))
            else:
                used.append(hit)
        equal += clean
    for d in diffs:
        print("DIFFERENT " + d)
    for n, x in enumerate(accepted):
        if n not in used:
            print("accepted but no longer happens: %s | %s. Remove it" % (x["id"], x["field"]))
    print("%d cases: %d equal, %d differences accepted, %d open" % (len(cases), equal, len(used), len(diffs)))
    caught = folder / "caught.json"
    if diffs or used:
        if not caught.is_file():      # the first difference this comparison ever showed: from here on, an equal run means something
            caught.write_text(json.dumps({"when": time.strftime("%Y-%m-%d"), "cases": len(cases), "first": (diffs or ["an accepted difference"])[0]}, indent=1) + "\n", encoding="utf-8")
    elif not caught.is_file():
        print("NOT A PROOF YET: this comparison was never seen showing a difference, so nobody knows that it can. Break one rule "
              "of the new code on purpose, run it again to see it fail, and undo it. That run writes caught.json; keep it with the cases")
        sys.exit(1)
    sys.exit(1 if diffs or len(used) < len(accepted) else 0)


if __name__ == "__main__":
    main()
