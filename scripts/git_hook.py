"""Put the push check in git itself, so it holds whatever tool pushes.

    python git_hook.py install [repo]     once per repository: every worktree shares it
    python git_hook.py status [repo]

A hook that is already there keeps running first, as <name>.before-harness. Hooks the team keeps in a folder
of the repository (core.hooksPath, husky) are never written: the person adds one line there.
The second hook, post-checkout, gives a new worktree the personal settings: without them the plugin is off there.
"""
import os
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "hooks" / "lib"))
from common import common_dir, git, installed_mark, repo_root

KIT = Path(__file__).parent.parent
MARK = "# engineering harness: pre-push"
HOOK = """#!/bin/sh
%s
# Written by the setup of the harness. It runs the copy in .git/harness/pre-push.
input=$(cat)
here=$(cd "$(dirname "$0")" && pwd)
if [ -x "$here/pre-push.before-harness" ]; then
  printf '%%s\\n' "$input" | "$here/pre-push.before-harness" "$@" || exit $?
fi
check="$(git rev-parse --git-common-dir)/harness/pre-push/pre_push.py"
py="%s"
command -v "$py" >/dev/null 2>&1 || py=python
if [ ! -f "$check" ] || ! command -v "$py" >/dev/null 2>&1; then
  echo "harness: the push check could not run (python or its copy in .git/harness/pre-push is missing). Run the setup of the harness again. To push without it, in your own terminal: git push --no-verify" >&2
  exit 1
fi
printf '%%s\\n' "$input" | "$py" "$check" "$@"
"""

TREE_MARK = "# engineering harness: post-checkout"
TREE_HOOK = """#!/bin/sh
%s
# Written by the setup of the harness. Git runs it after `git worktree add`; a switch of branch is left alone.
here=$(cd "$(dirname "$0")" && pwd)
code=0
if [ -x "$here/post-checkout.before-harness" ]; then
  "$here/post-checkout.before-harness" "$@" || code=$?
fi
case "$1" in *[!0]*) exit $code ;; esac
py="%s"
command -v "$py" >/dev/null 2>&1 || py=python
"$py" "$(git rev-parse --git-common-dir)/harness/worktree/worktree.py" ||
  echo "harness: this worktree did not receive the personal settings, so the plugin may be off here. Run install.py again" >&2
exit $code
"""


def place(root):
    """(folder of the hooks, True when it is the personal one inside .git)."""
    hooks = Path(os.path.realpath(git(root, "rev-parse", "--path-format=absolute", "--git-path", "hooks").strip()))
    common = Path(os.path.realpath(common_dir(root)))
    return hooks, common in hooks.parents


def copy(root):
    dst = common_dir(root) / "harness" / "pre-push"
    (dst / "lib").mkdir(parents=True, exist_ok=True)
    for f in (KIT / "hooks" / "lib").glob("*.py"):
        shutil.copyfile(f, dst / "lib" / f.name)
    shutil.copyfile(KIT / "scripts" / "pre_push.py", dst / "pre_push.py")
    return dst


def installed(root):
    hooks, personal = place(root)
    f = hooks / "pre-push"
    return f.is_file() and "pre_push.py" in f.read_text(encoding="utf-8", errors="replace") and (
        not personal or (common_dir(root) / "harness/pre-push/pre_push.py").is_file())


def install(root):
    hooks, personal = place(root)
    check = copy(root) / "pre_push.py"
    if not personal:
        return ("not installed: this repository keeps its hooks in %s, which is not this tool's to write. To have the push check, "
                "add this line to the pre-push there, yourself:\n  python \"%s\" \"$@\"" % (hooks.as_posix(), check.as_posix()))
    bad = write(hooks, "pre-push", MARK, HOOK)
    if not bad:
        mark = installed_mark(root)
        mark.parent.mkdir(parents=True, exist_ok=True)
        mark.write_text(str(hooks / "pre-push"), encoding="utf-8")
    return bad or "installed: git refuses the push of an open phase%s" % (
        " (the pre-push that was there runs first)" if (hooks / "pre-push.before-harness").exists() else "")


def write(hooks, name, mark, text):
    """Put the hook in place, keeping the one that was there. Return what prevented it, or None."""
    hooks.mkdir(parents=True, exist_ok=True)
    f, before = hooks / name, hooks / (name + ".before-harness")
    if f.is_file() and mark not in f.read_text(encoding="utf-8", errors="replace"):
        if before.exists():
            return "not installed: %s and %s are both there and neither is from the harness. Look at them first" % (f.name, before.name)
        f.rename(before)
    f.write_text(text % (mark, Path(sys.executable).as_posix()), encoding="utf-8", newline="\n")
    os.chmod(f, 0o755)


def install_tree(root):
    hooks, personal = place(root)
    dst = common_dir(root) / "harness" / "worktree"
    dst.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(KIT / "scripts" / "worktree.py", dst / "worktree.py")
    if not personal:
        return ("not installed: this repository keeps its hooks in %s, which is not this tool's to write. For a new worktree to have the "
                "guards, add this line to the post-checkout there, yourself, or run install.py after each `git worktree add`:\n  python \"%s\""
                % (hooks.as_posix(), (dst / "worktree.py").as_posix()))
    return write(hooks, "post-checkout", TREE_MARK, TREE_HOOK) or "installed: a new worktree receives the personal settings"


if __name__ == "__main__":
    what, root = (sys.argv[1:2] or ["status"])[0], repo_root(sys.argv[2] if len(sys.argv) > 2 else ".")
    if git(root, "rev-parse") is None:
        sys.exit("not a git repository")
    print(install(root) if what == "install" else "installed" if installed(root) else "not installed")
