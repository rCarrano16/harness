"""Prepare a repository for the harness. The model writes only CLAUDE.md; the rest is here.

    python setup_repo.py <repo>            personal: nothing the team sees changes
    python setup_repo.py <repo> --shared   files to commit, once the team adopts the harness
    python setup_repo.py <repo> --clear Web.config   a human checked this file and it is clean
"""
import argparse
import json
import shutil
import sys
from fnmatch import fnmatchcase
from pathlib import Path

KIT = Path(__file__).parent.parent
sys.path[:0] = [str(KIT / "hooks" / "lib"), str(KIT / "scripts")]
import first_contact
import git_hook
from common import DEFAULTS, git, matches, read_rule, repo_root

STACKS = {
    "dotnet": ["*.csproj", "*.sln", "*.vbproj"],
    "fastapi": ["requirements*.txt", "pyproject.toml"],
    "sql": ["*.sql"],
    "databricks": ["databricks.yml"],
}


def detect(root, files):
    found = []
    for stack, pats in STACKS.items():
        hits = [f for f in files if matches(f, pats)]
        if stack == "fastapi":
            hits = [f for f in hits if "fastapi" in (root / f).read_text(encoding="utf-8", errors="replace").lower()]
        if hits:
            found.append(stack)
    return found


def merge(path, new):
    """Add to a JSON file without dropping what is already there."""
    old = json.loads(path.read_text(encoding="utf-8-sig")) if path.is_file() else {}

    def mix(a, b):
        for k, v in b.items():
            if isinstance(v, dict):
                a[k] = mix(a.get(k) or {}, v)
            elif isinstance(v, list):
                a[k] = (a.get(k) or []) + [x for x in v if x not in (a.get(k) or [])]
            else:
                a.setdefault(k, v)
        return a

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(mix(old, new), indent=2) + "\n", encoding="utf-8")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("repo", nargs="?", default=".")
    ap.add_argument("--shared", action="store_true")
    ap.add_argument("--clear", nargs="*", default=[])
    ap.add_argument("--protect", nargs="*", default=[], help="more shared branches, such as develop-v2")
    ap.add_argument("--copilot", action="store_true", help="also tell GitHub Copilot how to talk to the other sessions")
    ap.add_argument("--record-dir", help="folder of a work log that already exists")
    ap.add_argument("--statusline", action="store_true", help="show branch, step, cost and context under the prompt")
    a = ap.parse_args()
    if git(a.repo, "rev-parse") is None:
        raise SystemExit("not a git repository: %s" % a.repo)
    root = repo_root(a.repo)
    tail = "" if a.shared else ".local"
    cfg_file, set_file = root / (".claude/harness%s.json" % tail), root / (".claude/settings%s.json" % tail)
    files = [f for f in (git(root, "ls-files", "-z") or "").split("\0") if f]

    found, hosts, _ = first_contact.scan(root)
    plan = first_contact.proposal(found, hosts)
    risky = {f["file"] for f in found if f["level"] in ("secret", "personal")}
    for c in a.clear:
        c = c.replace("\\", "/")
        if c in risky:
            raise SystemExit("%s has a secret or personal data in it; it cannot be cleared" % c)
        if c not in files:
            raise SystemExit("%s is not a tracked file (use the path from the repository root)" % c)
    plan["allow_paths"] = [c.replace("\\", "/") for c in a.clear]
    default = (git(root, "symbolic-ref", "--short", "refs/remotes/origin/HEAD") or "").strip().removeprefix("origin/")
    plan["protected_branches"] = a.protect + ([default] if default else [])
    plan["deny_paths"] = [p for p in plan["deny_paths"] if p not in plan["allow_paths"]]
    merge(cfg_file, plan)
    if a.record_dir:
        own = root / ".claude/harness.local.json"      # a path of this machine: never in the team's file
        c = json.loads(own.read_text(encoding="utf-8-sig")) if own.is_file() else {}
        own.write_text(json.dumps(dict(c, record_dir=a.record_dir.replace("\\", "/")), indent=2) + "\n", encoding="utf-8")
    if a.statusline:
        merge(root / ".claude/settings.local.json", {"statusLine": {"type": "command", "command": 'python "%s"' % (KIT / "scripts/statusline.py").as_posix()}})
    if a.copilot:
        dst = root / ".github/instructions/harness-sessions.instructions.md"
        dst.parent.mkdir(parents=True, exist_ok=True)
        text = (KIT / "templates/copilot-sessions.instructions.md").read_text(encoding="utf-8")
        dst.write_text(text.replace("{{SCRIPTS}}", (KIT / "scripts").as_posix()), encoding="utf-8")
    cfg = json.loads(cfg_file.read_text(encoding="utf-8"))
    cfg["deny_paths"] = [p for p in cfg["deny_paths"] if p not in cfg["allow_paths"]]
    cfg_file.write_text(json.dumps(cfg, indent=2) + "\n", encoding="utf-8")

    # A permission deny has no exceptions, so a pattern that hits a cleared file stays with the hook only.
    deny = [p for p in DEFAULTS["default_deny"] if not any(matches(f, [p]) for f in cfg["allow_paths"])]
    merge(set_file, {"permissions": {"deny": [read_rule(p) for p in deny + cfg["deny_paths"]]},
                     "worktree": {"baseRef": "head"}})
    if a.clear:                                        # drop rules written before the file was cleared
        s = json.loads(set_file.read_text(encoding="utf-8"))
        stale = {read_rule(p) for p in DEFAULTS["default_deny"] if p not in deny} | {read_rule(p) for p in cfg["allow_paths"]}
        s["permissions"]["deny"] = [r for r in s["permissions"]["deny"] if r not in stale]
        set_file.write_text(json.dumps(s, indent=2) + "\n", encoding="utf-8")

    stacks, rules = detect(root, files), []
    for s in stacks + ["tests"]:
        src = KIT / "templates" / "rules" / (s + ".md")
        dst = root / ".claude" / "rules" / ("harness-%s.md" % s)
        if src.is_file() and not dst.exists():
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, dst)
        rules.append(dst.name)
    if not a.shared or a.record_dir or a.copilot or a.statusline:      # these hold paths of this machine
        ex = Path(git(root, "rev-parse", "--path-format=absolute", "--git-path", "info/exclude").strip())
        ex.parent.mkdir(exist_ok=True)
        have = ex.read_text(encoding="utf-8") if ex.is_file() else ""
        want = [".claude/harness.local.json", ".claude/settings.local.json", ".github/instructions/harness-sessions.instructions.md"] if a.shared else [
                ".claude/harness.local.json", ".github/instructions/harness-sessions.instructions.md", ".claude/settings.local.json", ".claude/rules/harness-*.md",
                ".claude/worktrees/", "CLAUDE.local.md", "__pycache__/", ".pytest_cache/"]
        add = [w for w in want if w not in have.splitlines()]
        if add:
            ex.write_text(have.rstrip("\n") + "\n# engineering harness (personal)\n" + "\n".join(add) + "\n", encoding="utf-8")
    shared = DEFAULTS["protected_branches"] + cfg["protected_branches"]
    remote = [b.strip().removeprefix("origin/") for b in (git(root, "branch", "-r", "--format=%(refname:short)") or "").splitlines()]
    remote = [b for b in remote if b not in ("origin", "HEAD")]
    pending = sorted({f["file"] for f in found if f["kind"] == "sensitive file name"} - set(cfg["allow_paths"]) - risky)
    own_cmds = sorted({n for n in ("start-session", "start-area", "end-phase", "end-session", "end-worktree")
                       for d in ("skills", "commands") if list((root / ".claude" / d).glob(n + "*"))})
    print(json.dumps({"repo": root.name, "mode": "shared" if a.shared else "personal", "stacks": stacks, "rules": rules,
                      "secrets": sorted({f["file"] for f in found if f["level"] == "secret"}),
                      "blocked_data": [p for p in cfg["deny_paths"] if p not in risky],
                      "blocked_until_a_human_looks": pending, "production": plan["production_markers"],
                      "shared_branches": [b for b in remote if any(fnmatchcase(b.lower(), p.lower()) for p in shared)],
                      "other_branches": [b for b in remote if not any(fnmatchcase(b.lower(), p.lower()) for p in shared)][:30],
                      "session_commands_already_here": own_cmds, "push_check": git_hook.install(root),
                      "write_next": "CLAUDE.md" if a.shared else "CLAUDE.local.md"}, indent=1))


if __name__ == "__main__":
    main()
