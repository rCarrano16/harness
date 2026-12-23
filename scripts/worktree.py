"""Give a worktree the personal settings of the main folder. Without them the plugin is off there, and so is every guard.

    python worktree.py [folder]      what git runs after `git worktree add`; the installer calls sync() for those that exist

It stands alone: the setup copies this file to .git/harness/worktree, so it works wherever the kit is.
Nothing git tracks is touched, and what the worktree added for itself stays.
"""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

SETTINGS = ".claude/settings.local.json"
PLUGIN = "harness@engineering"


def git(cwd, *args):
    r = subprocess.run(["git", "-C", str(cwd), *args], capture_output=True)
    return r.stdout.decode("utf-8", "replace") if r.returncode == 0 else None


def main_of(tree):
    out = git(tree, "rev-parse", "--path-format=absolute", "--git-common-dir")
    return Path(out.strip()).parent if out else None


def tracked(root, rel):
    return bool((git(root, "ls-files", "--", rel) or "").strip())


def mix(own, new):
    """Lists grow and missing keys enter; a value the worktree already has stays."""
    for k, v in new.items():
        if isinstance(v, dict):
            own[k] = mix(own[k] if isinstance(own.get(k), dict) else {}, v)
        elif isinstance(v, list):
            have = own[k] if isinstance(own.get(k), list) else []
            own[k] = have + [x for x in v if x not in have]
        else:
            own.setdefault(k, v)
    return own


def sync(main, tree):
    """Bring the worktree up to date. Return the files that were missing or different."""
    main, tree, changed = Path(main), Path(tree), []
    src, dst = main / SETTINGS, tree / SETTINGS
    if src.is_file() and not tracked(tree, SETTINGS):
        new = json.loads(src.read_text(encoding="utf-8-sig"))
        old = json.loads(dst.read_text(encoding="utf-8-sig")) if dst.is_file() else {}
        out = mix(json.loads(json.dumps(old)), new)
        if PLUGIN in (new.get("enabledPlugins") or {}):
            out["enabledPlugins"][PLUGIN] = new["enabledPlugins"][PLUGIN]
        if out != old:
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
            changed.append(SETTINGS)
    for f in [main / "CLAUDE.local.md", *sorted((main / ".claude/rules").glob("harness-*.md"))]:
        rel = f.relative_to(main).as_posix()
        to = tree / rel
        if f.is_file() and not tracked(tree, rel) and (not to.is_file() or to.read_bytes() != f.read_bytes()):
            to.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(f, to)
            changed.append(rel)
    return changed


def main():
    tree = Path(sys.argv[1] if len(sys.argv) > 1 else os.getcwd()).resolve()
    home = main_of(tree)
    if not home or home.resolve() == tree or not (home / SETTINGS).is_file():
        return
    done = sync(home, tree)
    if done:
        print("harness: this worktree received %s" % ", ".join(done), file=sys.stderr)


if __name__ == "__main__":
    try:
        main()
    except Exception as e:             # never in the way of git
        print("harness: this worktree did not receive the personal settings (%s). Run install.py again" % e, file=sys.stderr)
