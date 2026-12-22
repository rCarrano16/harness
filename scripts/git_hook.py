"""Put the push check in git itself, so it holds whatever tool pushes.

    python git_hook.py install [repo]     once per repository: every worktree shares it
    python git_hook.py status [repo]

A pre-push that is already there keeps running first, as pre-push.before-harness. Hooks the team keeps in a folder
of the repository (core.hooksPath, husky) are never written: the person adds one line there.
"""
import os
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "hooks" / "lib"))
from common import common_dir, git, repo_root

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
    hooks.mkdir(parents=True, exist_ok=True)
    f, before = hooks / "pre-push", hooks / "pre-push.before-harness"
    if f.is_file() and MARK not in f.read_text(encoding="utf-8", errors="replace"):
        if before.exists():
            return "not installed: %s and %s are both there and neither is from the harness. Look at them first" % (f.name, before.name)
        f.rename(before)
    f.write_text(HOOK % (MARK, Path(sys.executable).as_posix()), encoding="utf-8", newline="\n")
    os.chmod(f, 0o755)
    return "installed: git refuses the push of an open phase%s" % (" (the pre-push that was there runs first)" if before.exists() else "")


if __name__ == "__main__":
    what, root = (sys.argv[1:2] or ["status"])[0], repo_root(sys.argv[2] if len(sys.argv) > 2 else ".")
    if git(root, "rev-parse") is None:
        sys.exit("not a git repository")
    print(install(root) if what == "install" else "installed" if installed(root) else "not installed")
