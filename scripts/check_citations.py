"""Check that what a page cites is really there. Runs without a model.

    python check_citations.py <page.md> [--root <repo> ...] [--fix]

A citation is `path:12` or `path:12-15`, inside backticks. With the code right after it, as in `path:12` `SET @x = 1`,
the text is compared too. --fix corrects the line when that code moved and now exists in one single place.
"""
import argparse
import re
import sys
from pathlib import Path

CITE = re.compile(r"`(?P<path>[^`\n:]*\.\w+):(?P<a>\d+)(?:-(?P<b>\d+))?`(?:\s*:?\s*`(?P<code>[^`\n]+)`)?")


def flat(text):
    return re.sub(r"\s+", "", text).lower()


def lines_of(roots, path, cache={}):
    for r in roots:
        f = (r / path).resolve()
        if f.is_file() and f.is_relative_to(r.resolve()):
            if f not in cache:
                raw = f.read_bytes()
                cache[f] = raw.decode("utf-16" if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8", "replace").splitlines()
            return cache[f]
    return None


def check(m, roots):
    """(state, detail, new line or None)"""
    a, b = int(m["a"]), int(m["b"] or m["a"])
    lines = lines_of(roots, m["path"])
    if lines is None:
        return "broken", "file not found", None
    if not 1 <= a <= b <= len(lines):
        return "broken", "the file has %d lines" % len(lines), None
    if not m["code"]:
        return "bare", "no code beside it, so only the line was checked", None
    want = flat(m["code"])
    if want in flat("".join(lines[a - 1:b])):
        return "ok", "", None
    size = b - a + 1
    hits = [i + 1 for i in range(len(lines)) if want in flat("".join(lines[i:i + size]))]
    if size > 1 and hits:                      # several windows may hold the same code: keep the first of one run
        hits = [h for n, h in enumerate(hits) if n == 0 or h != hits[n - 1] + 1]
    if len(hits) == 1:
        return "moved", "that code is now at line %d" % hits[0], hits[0]
    return "broken", "that code is not there" + (" (found at %s)" % ", ".join(map(str, hits[:5])) if hits else ""), None


def main():
    for s in (sys.stdout, sys.stderr):
        s.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("page")
    ap.add_argument("--root", action="append", default=[])
    ap.add_argument("--fix", action="store_true")
    a = ap.parse_args()
    page, roots, count, bad = Path(a.page), [Path(r) for r in a.root or ["."]], {}, []
    text = page.read_text(encoding="utf-8")

    def one(m):
        state, why, line = check(m, roots)
        if state == "moved" and a.fix:
            state, size = "fixed", int(m["b"] or m["a"]) - int(m["a"])
            new = "%s:%d%s" % (m["path"], line, "-%d" % (line + size) if m["b"] else "")
            count[state] = count.get(state, 0) + 1
            return m.group(0).replace("%s:%s%s" % (m["path"], m["a"], "-" + m["b"] if m["b"] else ""), new, 1)
        count[state] = count.get(state, 0) + 1
        if state in ("broken", "moved"):
            bad.append("%s line %d: %s:%s %s" % (page.name, text.count("\n", 0, m.start()) + 1, m["path"], m["a"], why))
        return m.group(0)

    new = CITE.sub(one, text)
    if new != text:
        page.write_text(new, encoding="utf-8", newline="\n")
    print("\n".join(bad))
    print(", ".join("%s: %d" % kv for kv in sorted(count.items())) or "no citation found")
    sys.exit(1 if bad or not count else 0)


if __name__ == "__main__":
    main()
