"""Integration belongs to people: no push to shared branches, no force push, no merge."""
import os

import phase
import shell
from common import branch as _branch, repo_root, resolve, split_git


def _shared(name, cfg):
    name = name.lower()
    for p in ("refs/heads/", "heads/"):
        if name.startswith(p):
            name = name[len(p):]
    from fnmatch import fnmatchcase
    return any(fnmatchcase(name, p.lower()) for p in cfg["protected_branches"])


def _push(args, cwd, cfg):
    flags = [a for a in args if a.startswith("-")]
    refs = [a for a in args if not a.startswith("-")][1:]
    for f in flags:
        if f.startswith("--force") or f == "--mirror" or (f[1:2] != "-" and "f" in f):
            return "Blocked: force push rewrites history that others may have. Push a new commit instead."
        if f in ("--all", "--branches", "--delete", "-d", "--prune"):
            return "Blocked: 'git push %s' can change shared branches. Push only your feature branch." % f
        if f == "--no-verify":
            return "Blocked: --no-verify skips the checks of the repository."
    current = _branch(cwd)
    for r in refs or [current]:
        if r.startswith("+"):
            return "Blocked: '+%s' is a force push. Push a new commit instead." % r[1:]
        if r.startswith(":"):
            return "Blocked: ':%s' deletes a remote branch." % r[1:]
        target = r.rsplit(":", 1)[-1]
        target = current if target in ("HEAD", "@") else target
        if _shared(target, cfg) or "*" in target:
            return ("Blocked: '%s' is a shared branch. Push your feature branch and open a pull "
                    "request, so the team reviews it." % target)
    return None


def check(data, cwd, root, cfg, get_files):
    tool = data.get("tool_name", "")
    if tool not in ("Bash", "PowerShell"):
        return None
    here, branch = str(cwd), None
    for argv in shell.commands((data.get("tool_input") or {}).get("command") or "", tool == "PowerShell"):
        prog = shell.program(argv)
        low = [a.lower() for a in argv]
        if prog in ("cd", "pushd", "set-location", "sl") and len(argv) > 1:
            here, branch = resolve(argv[-1], here), None
        elif prog == "gh" and low[1:3] == ["pr", "merge"]:
            return "Blocked: a person merges the pull request, after the team's review."
        elif (prog == "gh" and low[1:2] == ["api"] and "merge" in " ".join(low)
              or prog == "az" and ("invoke" in low or "rest" in low)
              and any(v in " ".join(low) for v in ("patch", "put", "post", "delete"))):
            return "Blocked: a direct API call can complete a pull request. Use the normal commands, or ask a person."
        elif prog == "az" and "pr" in low and (
                "completed" in " ".join(low) or any(a.startswith("--auto-complete") and not a.endswith("false") for a in low)
                or "set-vote" in low or "--bypass-policy" in low):
            return "Blocked: a person votes on and completes the pull request, after the team's review."
        elif prog == "git":
            sub, args, where = split_git(argv, here)
            msg = None
            if any("core.hookspath" in a for a in low) and not {"--get", "--get-all", "--show-origin"} & set(low):
                return "Blocked: the hooks of git are the last lock of the push. A person changes where they are, in their own terminal."
            if sub == "push":
                msg = _push(args, where, cfg)
                why = None if msg else phase.why_not_push(repo_root(where), cfg)
                msg = msg or (why and "Blocked: %s." % why)
                if not msg and phase.load(repo_root(where)) and not phase.push_called(repo_root(where)):
                    msg = {"ask": "Push this branch of another repository (%s)? The command you called answers for the repository of "
                                  "this session only." % os.path.basename(str(repo_root(where)))} if os.path.realpath(
                        str(repo_root(where))) != os.path.realpath(str(root)) else {"ask": "Push this branch? It goes without this question only as the direct answer to /harness:end-phase or /harness:end-worktree; you said something else since, so the yes is asked again."}
            elif sub in ("switch", "checkout") and args:
                # The rest of the line runs on the new branch.
                new = [a for a in args if not a.startswith("-")]
                branch = new[0] if new and "--" not in args else branch
                st = phase.load(repo_root(where))
                if new and "--" not in args and st and st["stage"] != "closed" and not os.path.exists(os.path.join(where, new[0])):
                    msg = {"ask": "Leave this branch? Its flow (%s) stays here, and the other branch has none: nothing there asks for "
                                  "a plan, a test or a review until a flow begins on it." % st["stage"]}
            elif sub in ("merge", "rebase", "commit", "cherry-pick", "revert", "am", "pull"):
                if "--no-verify" in args or (sub == "commit" and "-n" in args):
                    msg = "Blocked: --no-verify skips the checks of the repository."
                elif not {"--abort", "--continue", "--quit"} & set(args):
                    b = branch or _branch(where)
                    if b and _shared(b, cfg) and not (sub == "pull" and "--ff-only" in args):
                        msg = ("Blocked: 'git %s' on the shared branch '%s'. Create a feature branch "
                               "first (git switch -c feature/...)." % (sub, b))
            if msg:
                return msg
    return None
