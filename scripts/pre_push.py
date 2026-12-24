"""Called by git before a push, from the copy the setup left in .git/harness/pre-push. It reads the refs on stdin and
refuses a branch whose phase is open, or whose commits are not the code that was tested and reviewed.

It also refuses a push to a shared branch, whatever wrote the command: the guard of the tool reads the text of a
command, and a command can be written in endless ways.

It does not know who asked for the push: that question stays with the guard of the tool. A feature branch with no flow
passes. The person can still go around it with `git push --no-verify` in their own terminal.
"""
import os
import sys
from pathlib import Path

for v in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_PREFIX", "GIT_COMMON_DIR"):      # git sets them inside a hook
    os.environ.pop(v, None)
here = Path(__file__).parent
sys.path.insert(0, str(here / "lib" if (here / "lib").is_dir() else here.parent / "hooks" / "lib"))
import phase  # noqa: E402
from guard_git import _shared  # noqa: E402
from common import branch, git, in_agent, load_config, repo_root  # noqa: E402


def main():
    root = repo_root(os.getcwd())
    cfg, bad = load_config(root), 0
    head = (git(root, "rev-parse", "HEAD") or "").strip()
    for line in sys.stdin.read().splitlines():
        parts = line.split()
        if len(parts) != 4:
            continue
        local, sha, remote = parts[0], parts[1], parts[2]
        if remote.startswith("refs/heads/") and _shared(remote, cfg):
            bad += 1
            print("harness: the push of '%s' was refused: it is a shared branch. Push your feature branch and open a pull "
                  "request.%s" % (remote[11:], "" if in_agent() else " If you mean it, in your own terminal: git push --no-verify"),
                  file=sys.stderr)
            continue
        if not sha.strip("0"):                                       # a feature branch being removed
            continue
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
