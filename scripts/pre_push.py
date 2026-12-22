"""Called by git before a push, from the copy the setup left in .git/harness/pre-push. It reads the refs on stdin and
refuses a branch whose phase is open, or whose commits are not the code that was tested and reviewed.

It does not know who asked for the push: that question stays with the guard of the tool. A branch with no flow passes.
The person can still go around it with `git push --no-verify` in their own terminal.
"""
import os
import sys
from pathlib import Path

for v in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_PREFIX", "GIT_COMMON_DIR"):      # git sets them inside a hook
    os.environ.pop(v, None)
here = Path(__file__).parent
sys.path.insert(0, str(here / "lib" if (here / "lib").is_dir() else here.parent / "hooks" / "lib"))
import phase  # noqa: E402
from common import branch, git, load_config, repo_root  # noqa: E402


def main():
    root = repo_root(os.getcwd())
    cfg, bad = load_config(root), 0
    head = (git(root, "rev-parse", "HEAD") or "").strip()
    for line in sys.stdin.read().splitlines():
        parts = line.split()
        if len(parts) != 4 or not parts[1].strip("0"):               # a branch being removed
            continue
        local, sha, remote = parts[0], parts[1], parts[2]
        names = [r[11:] for r in (local, remote) if r.startswith("refs/heads/")]
        if not local.startswith("refs/heads/") and sha == head and branch(root):
            names.insert(0, branch(root))
        for name in dict.fromkeys(names):
            why = phase.why_not_push(root, cfg, name, sha)
            if why:
                bad += 1
                print("harness: the push of '%s' was refused: %s." % (name, why), file=sys.stderr)
                break
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
