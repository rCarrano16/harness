"""What a newcomer needs to know about a repository, in one read. No model, no network, secrets removed.

    python repo_facts.py [repo]
"""
import re
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "hooks" / "lib"))
from common import DEFAULTS, GENERATED, git, load_config, matches, repo_root
from secrets_rules import redact

WHOLE = ["readme*", "*.sln", "pyproject.toml", "requirements*.txt", "package.json", "global.json", "makefile", "justfile", "tox.ini", "pytest.ini",
         "azure-pipelines*.yml", "**/azure-pipelines*.yml", "**/*pipeline*.yml", ".github/workflows/*", "dockerfile", "docker-compose*.yml",
         "databricks.yml", "contributing*", ".editorconfig", "ruff.toml", ".pre-commit-config.yaml"]
SIGNS = [("money", r"(?i)\b(decimal|money|round(ing)?)\b.{0,80}(amount|payment|fee|rate|balance|price|commission|total)"),
         ("import", r"(?i)\b(bulk insert|openrowset|csvreader|read_csv|read_excel|httpclient|webrequest|requests\.(get|post)|httpx|staging)"),
         ("security", r"(?i)(\[authorize|\[allowanonymous|depends\(|password|encrypt|decrypt|ssn|taxid|tax_id|\bgrant (select|execute))"),
         ("settings", r"(?i)(configurationmanager|appsettings\[|os\.environ|getenv|basesettings|systemsettings)"),
         ("ignored tests", r"(\[Ignore|\[Skip|pytest\.mark\.skip|xfail)")]
LIMIT = 6000


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    root = repo_root(sys.argv[1] if len(sys.argv) > 1 else ".")
    cfg = load_config(root)
    files = [f for f in (git(root, "ls-files", "-z") or "").split("\0") if f and not matches(f, GENERATED)]
    closed = lambda f: matches(f, cfg["deny_paths"]) or (matches(f, DEFAULTS["default_deny"]) and not matches(f, DEFAULTS["never_deny"] + cfg["allow_paths"]))
    folders = Counter("/".join(f.split("/")[:-1][:3]) or "(root)" for f in files)
    print("# %s: %d tracked files" % (root.name, len(files)))
    print("\n## Folders (files)\n" + "\n".join("%s  %d" % kv for kv in sorted(folders.items())[:80]))
    print("\n## Types\n" + ", ".join("%s %d" % kv for kv in Counter(Path(f).suffix or "(none)" for f in files).most_common(15)))
    print("\n## Last commits\n" + (git(root, "log", "-12", "--format=%h %ad %s", "--date=short") or ""))
    print("## Branches\n" + ", ".join((git(root, "branch", "-a", "--format=%(refname:short)") or "").split()[:40]))
    signs, read = {}, []
    for f in files:
        p = root / f
        if closed(f) or not p.is_file() or p.stat().st_size > 400_000:
            continue
        raw = p.read_bytes()
        if b"\0" in raw[:4000] and raw[:2] not in (b"\xff\xfe", b"\xfe\xff"):
            continue
        text = raw.decode("utf-16" if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8", "replace")
        if matches(f, WHOLE):
            read.append((f, redact(text)[0]))
        elif not matches(f, cfg["doc_paths"]):
            for name, rx in SIGNS:
                m = re.search(rx, text)
                if m:
                    signs.setdefault(name, []).append("%s:%d" % (f, text.count("\n", 0, m.start()) + 1))
    print("\n## Where the sensitive code seems to be (a word matched; confirm before you state it)")
    for name, hits in signs.items():
        print("- %s: %s%s" % (name, ", ".join(hits[:40]), " and %d more" % (len(hits) - 40) if len(hits) > 40 else ""))
    print("- blocked for the assistant: %s" % (", ".join(f for f in files if closed(f)) or "none"))
    for f, text in read[:14]:
        print("\n## File %s\n%s%s" % (f, text[:LIMIT], "\n(cut)" if len(text) > LIMIT else ""))


if __name__ == "__main__":
    main()
