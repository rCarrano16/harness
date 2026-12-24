"""Keep secrets, data files and production out of the session."""
import glob
import json
import os
import re

import shell
from common import git, is_protected, matches, norm, read_rule, relative, resolve, split_git

# Commands that name a file without showing what is inside.
_SAFE = {"ls", "dir", "stat", "test", "[", "[[", "mkdir", "rmdir", "touch", "which", "where",
         "get-childitem", "gci", "test-path", "cd", "pushd", "set-location", "echo", "write-host",
         "write-output", "printf", "basename", "dirname", "realpath", "wc", "rm", "del", "remove-item"}
_READ = {"cat", "get-content", "gc", "type", "head", "tail", "more", "less", "bat", "sed", "awk"}
_LIST = {"find", "fd", "ls", "dir", "get-childitem", "gci"}
_SAFE_GIT = {"add", "rm", "mv", "status", "ls-files", "check-ignore", "checkout", "restore",
             "commit", "tag", "branch", "switch", "update-index"}
_SEARCH = {"grep", "egrep", "fgrep", "rg", "findstr", "select-string", "sls", "ag", "ack"}
_REMOTE = {"sqlcmd", "osql", "bcp", "invoke-sqlcmd", "psql", "mysql", "ssh", "scp", "sftp", "curl", "wget",
           "invoke-webrequest", "invoke-restmethod", "iwr", "irm", "az", "azcopy", "databricks",
           "kubectl", "helm", "terraform", "docker", "python", "python3", "node", "dotnet",
           "sqlpackage", "func", "enter-pssession", "invoke-command"}
_DB = {"sqlcmd", "osql", "bcp", "invoke-sqlcmd", "psql", "mysql", "sqlpackage"}
_HOST = {"sqlcmd": r"^(-S|/S)(.+)?$", "osql": r"^(-S|/S)(.+)?$", "bcp": r"^(-S|/S)(.+)?$",
         "psql": r"^(-h|--host)=?(.+)?$", "mysql": r"^(-h|--host)=?(.+)?$", "invoke-sqlcmd": r"(?i)^(-serverinstance):?(.+)?$"}


def _server(prog, argv):
    """The server a database client names, or None when it uses the local default."""
    for i, a in enumerate(argv[1:], 1):
        m = prog in _HOST and re.match(_HOST[prog], a)
        if m and (m.group(2) or i + 1 < len(argv)):
            return m.group(2) or argv[i + 1]
        m = re.search(r"(?i)(?:server|data source|host)\s*=\s*([^;\s'\"]+)", a) or re.search(r"(?i)://(?:[^@/\s]*@)?([^/:\s?]+)", a)
        if m:
            return m.group(1)
    return None


_PATHS = re.compile(r"[^\s'\"()=,;<>|{}\[\]]+")


def _protected(path, cwd, root, cfg):
    rel = relative(resolve(path, cwd), root)
    if is_protected(rel, cfg):
        return rel
    # A link with a secret-looking name is refused too.
    plain = os.path.normpath(os.path.join(str(cwd), norm(path))).replace("\\", "/")
    rel = relative(plain, root)
    return rel if is_protected(rel, cfg) else None


def _why(rel):
    return ("Blocked: '%s' may hold secrets or real data, so its content stays out of the session. "
            "Work from the structure (key names, schema) that the user describes. If a human has "
            "checked this file and it is clean, they can add it to allow_paths in "
            ".claude/harness.json." % rel)


def _check_file(path, cwd, root, cfg):
    hit = _protected(path, cwd, root, cfg)
    return _why(hit) if hit else None


def _production(text, cfg):
    low = text.lower()
    return next((m for m in cfg["production_markers"] if m.lower() in low), None)


def _under(folder, root, cfg, files, deep=True):
    """Protected files inside a folder (full path)."""
    top = os.path.realpath(str(root)).replace("\\", "/").lower().rstrip("/")
    folder = resolve(folder, root)
    low = folder.lower().rstrip("/")
    prefix = "" if low == top or top.startswith(low + "/") else relative(folder, root).lower().rstrip("/") + "/"
    return [f for f in files if f.lower().startswith(prefix) and (deep or "/" not in f[len(prefix):])
            and is_protected(f, cfg)]


_EXCLUDE = re.compile(r"(?i)^(?:--(?:exclude|exclude-dir)=|:\((?:top,)?exclude\)|:!|:\^|!)(.+)$")


def _excluded(f, argv):
    """True when the command itself leaves this file out."""
    pats, nxt = [], False
    for k, a in enumerate(argv):
        low = a.lower()
        m = _EXCLUDE.match(a)
        if nxt or m:
            pats += (a if nxt else m.group(1)).split(",")
        nxt = low in ("-exclude", "--exclude") or (low in ("-name", "-iname", "-path") and argv[k - 1] in ("!", "-not"))
    pats = [p.strip("/ ") for p in pats if p.strip("/ ")]
    return matches(f, pats) or any(f.lower().startswith(p.lower() + "/") for p in pats)


def _recursive_msg(f):
    name = f.rsplit("/", 1)[-1]
    return ("Blocked: this command would read '%s', which is protected. Use the Grep tool, or leave it out: "
            "rg -g '!%s', grep --exclude='%s', Get-ChildItem -Exclude '%s' or -Filter '*.cs', "
            "find . -name '*.py'." % (f, name, name, name))


def _listed(argv, base, root, cfg, get_files):
    """Protected files whose names this command hands to the next one."""
    prog, args = shell.program(argv), argv[1:]
    low = [a.lower() for a in args]
    if prog == "git" and "ls-files" in low:
        args, deep = args[low.index("ls-files") + 1:], True
        only = [a for a in args if not a.startswith("-")]
    elif prog == "rg" and "--files" in low:
        deep, only = True, []
    elif prog in _LIST:
        deep = prog in ("find", "fd") or any(re.match(r"^(-r|-re\w*|-depth|-s|/s|-[a-z]*R[a-zA-Z]*)$", a if a.startswith("-") and "R" in a and len(a) < 5 else a.lower()) for a in args)
        only = []
        for k, a in enumerate(low[:-1]):
            if a in ("-filter", "-include") or a in ("-name", "-iname") and prog == "find" and low[k - 1] not in ("!", "-not"):
                only += args[k + 1].split(",")
    else:
        return []
    folders = []
    for a in args:
        if a.startswith("-"):
            if prog == "find":
                break
            continue
        head, _, tail = norm(a).rpartition("/")
        if any(c in tail for c in "*?["):
            if a not in only:
                only.append(tail)
                folders.append(resolve(head or ".", base))
        elif os.path.isdir(resolve(a, base)):
            folders.append(resolve(a, base))
    found = []
    for folder in folders or [resolve(".", base)]:
        found += _under(folder, root, cfg, get_files(True), deep)
    return [f for f in found if (not only or matches(f, [o.replace("\\", "/").rsplit("/", 1)[-1] for o in only]))
            and not _excluded(f, argv)]


def _check_pipe(cmds, k, base, powershell, root, cfg, get_files):
    """Commands that read the files another command lists."""
    argv = cmds[k]
    prog, args = shell.program(argv), argv[1:]
    sources = []
    if prog == "find" and any(a in ("-exec", "-execdir", "-ok") for a in args):
        i = next(i for i, a in enumerate(args) if a in ("-exec", "-execdir", "-ok"))
        if shell.program(args[i + 1:] or ["ls"]) not in _SAFE:
            sources = [argv]
    elif argv.xargs and prog not in _SAFE:
        sources = argv.feeds
    elif prog in _READ | _SEARCH:
        files = [a for a in args if a and os.path.exists(resolve(a, base))]
        if any(re.match(r"^\$[\w{]", a) for a in args):          # cat "$f", Get-Content $_.FullName
            sources = cmds
        elif not files and not argv.feeds and not any(a.startswith(("<", ">")) for a in args):
            sources = cmds[k + 1:]                              # cat $(find ...), gc (gci ...)
        elif powershell and not files and argv.feeds:
            names = any(re.match(r"(?i)^(-expand\w*|-name|fullname|name)$", a) for c in argv.feeds for a in c[1:])
            if prog in _READ - {"head", "tail", "more", "less", "sed", "awk"} or not names:
                sources = argv.feeds
    elif re.search(r"(?i)readall(text|lines|bytes)|opentext|streamreader", " ".join(argv)):
        sources = cmds
    for s in sources:
        hit = _listed(s, base, root, cfg, get_files)
        if hit:
            return _recursive_msg(hit[0])
    return None


_NO_CONTENT = re.compile(r"^(--stat.*|--name-only|--name-status|--numstat|--shortstat|--dirstat.*|--summary|--quiet|--raw|-s|--no-patch|--check)$")
_PATCH = re.compile(r"^(-p|-u|--patch|--patch-with-stat|--patch-with-raw|-U\d*|--unified.*|-c|--cc|-m)$")


def _check_git(argv, cwd, root, cfg, get_files):
    """show, diff, log -p and stash show print file content without naming the files."""
    sub, args, where = split_git(argv, cwd)
    if sub == "stash" and args[:1] == ["show"]:
        pre, args = ["stash", "show"], args[1:]
    elif sub in ("show", "diff", "log", "whatchanged", "format-patch", "reflog"):
        pre = [sub]
    else:
        return None
    end = args.index("--") if "--" in args else len(args)
    opts, paths = args[:end], args[end:]
    patch = any(_PATCH.match(a) for a in opts)
    if not patch and (any(_NO_CONTENT.match(a) for a in opts) or sub in ("log", "stash", "whatchanged", "reflog")
                      or sub == "format-patch" and "--stdout" not in opts):
        return None
    if sub == "format-patch":
        pre = ["log"]
    if any(a.startswith("-L") for a in opts):
        return None                                             # names its file, checked above
    blobs = [a for a in opts if ":" in a and not a.startswith(("-", ":"))]
    if sub == "show" and blobs:
        opts = [a for a in opts if a not in blobs]
        if not [a for a in opts if not a.startswith("-")]:
            return None
    keep = [a for a in opts if not _PATCH.match(a) and not _NO_CONTENT.match(a) and not re.match(
        r"^--(format|pretty|oneline|graph|relative|color|word-diff|stdout|output|ext-diff|textconv)", a)]
    extra = [] if sub == "diff" or sub == "stash" else ["--format="]
    out = None
    if not any("$" in a or "`" in a for a in keep + paths):
        out = git(where, *pre, "--name-only", "--no-renames", "--no-color", "--no-ext-diff", *extra, *keep, *paths)
    names = out.splitlines() if out is not None else get_files()   # unknown range: assume every file
    hit = sorted({f for f in names if f and is_protected(f, cfg) and not _excluded(f, argv)})
    if hit:
        return ("Blocked: this git output would include protected content (%s). Leave it out by adding: "
                "-- . %s" % (", ".join(hit[:5]), " ".join("':(top,exclude)%s'" % f for f in hit[:5])))
    return None


def _check_folder(folder, root, cfg, get_files):
    """Grep skips protected files only when the permission rules from setup are in place."""
    inside = _under(folder, root, cfg, get_files())
    if not inside:
        return None
    rules = set()
    for name in ("settings.json", "settings.local.json"):
        p = os.path.join(str(root), ".claude", name)
        if os.path.isfile(p):
            with open(p, encoding="utf-8-sig") as fh:
                rules |= set((json.load(fh).get("permissions") or {}).get("deny") or [])
    covered = [d for d in cfg["default_deny"] if read_rule(d) in rules]
    for f in inside:
        if read_rule(f) not in rules and not matches(f, covered):
            return ("Blocked: this search would read '%s', and the rule that hides it is missing here. "
                    "Search a narrower folder, or ask the user to run /harness:setup." % f)
    return None


def _check_shell(cmd, powershell, cwd, root, cfg, get_files):
    where, ask = [str(cwd)], None
    cmds = shell.commands(cmd, powershell)
    for k, argv in enumerate(cmds):
        prog = shell.program(argv)
        if prog in ("cd", "pushd", "set-location", "sl") and len(argv) > 1:
            where.append(resolve(argv[-1], where[-1]))
            continue
        args = argv[1:]
        if prog in _REMOTE:
            mark = _production(" ".join(argv), cfg)
            if mark:
                return ("Blocked: this command reaches production ('%s'). The harness never touches "
                        "production. Use a development or disposable environment." % mark)
            server = prog in _DB and _server(prog, argv)
            if server and not any(ok.lower() in server.lower() for ok in cfg["database_ok"]):
                ask = ask or {"ask": "Rows from the database on '%s' would reach the model. Is it free of real customer or "
                                     "merchant data? If it always is, add it to database_ok in .claude/harness.local.json." % server[:80]}
        msg = _check_pipe(cmds, k, where[-1], powershell, root, cfg, get_files)
        if not msg and prog == "git":
            msg = _check_git(argv, where[-1], root, cfg, get_files)
        if msg:
            return msg
        if prog in _SAFE and not any(">" in a or a.startswith("<") for a in args):
            continue
        sub = next((a for a in args if not a.startswith("-")), "")
        if prog == "git" and sub in _SAFE_GIT:
            continue
        for a in argv:             # argv[0] too: in PowerShell, f('.env') leaves '.env' on its own
            if prog in _SEARCH | {"git"} and _EXCLUDE.match(a):
                continue
            words = [a] + _PATHS.findall(a)
            if prog == "git":
                words += [w.split(":", 1)[1] for w in words if ":" in w]
                words += [w.split(")", 1)[1] for w in words if w.startswith(":(") and ")" in w]
            for w in words:
                w = w.lstrip("@<>").rstrip(":")
                if prog in _DB and w == "*" and w != a:        # the star of a query, not of a folder
                    continue
                if not w or w.startswith("-") and "=" not in w:
                    continue
                for base in where:
                    if any(c in w for c in "*?["):
                        pat = norm(w) if os.path.isabs(norm(w)) else os.path.join(glob.escape(base), norm(w))
                        try:
                            found = glob.glob(pat, include_hidden=True)[:500]
                        except (OSError, ValueError, re.error):
                            found = []
                        for f in found:
                            if os.path.isfile(f):
                                msg = _check_file(f, base, root, cfg)
                                if msg:
                                    return msg
                        continue
                    hit = _protected(w, base, root, cfg)
                    # Only a real file counts: a name inside a message or a search term is fine.
                    if hit and (prog == "git" and ":" in a or "$" in w
                                or os.path.isfile(resolve(w, base))):
                        return _why(hit)
        named = [resolve(a, where[-1]) for a in args if a and os.path.exists(resolve(a, where[-1]))]
        always = prog in ("rg", "ag", "ack") and "--files" not in args and not argv.feeds and not argv.xargs
        flag = prog in ("grep", "egrep", "fgrep") and any(re.match(r"^(-[a-zA-Z]*[rR][a-zA-Z]*|--(dereference-)?recursive)$", a) for a in args) \
            or prog == "findstr" and any(a.lower() == "/s" for a in args)
        if always or flag or prog == "git" and sub == "grep":
            hidden = prog not in ("rg", "ag") or any(a in ("--hidden", "-.", "-uu", "-uuu", "--no-ignore") for a in args)
            for b in [n for n in named if os.path.isdir(n)] or ([] if named else [where[-1]]):
                for f in _under(b, root, cfg, get_files(hidden)):
                    if not hidden and any(part.startswith(".") for part in f.split("/")):
                        continue
                    if not _excluded(f, argv):
                        return _recursive_msg(f)
    return ask


def check(data, cwd, root, cfg, get_files):
    tool, ti = data.get("tool_name", ""), data.get("tool_input") or {}
    if tool in ("Read", "Edit", "Write", "NotebookEdit", "MultiEdit"):
        return _check_file(ti.get("file_path") or ti.get("notebook_path") or "", cwd, root, cfg)
    if tool == "Grep":
        if ti.get("path") and os.path.isfile(resolve(ti["path"], cwd)):
            return _check_file(ti["path"], cwd, root, cfg)
        g = ti.get("glob") or ""
        if g and not g.startswith("!") and is_protected(g.replace("*", "x") if g.startswith("*") and "." not in g else g, cfg):
            return _why(g)
        return _check_folder(resolve(ti.get("path") or ".", cwd), root, cfg, get_files)
    if tool in ("Bash", "PowerShell"):
        return _check_shell(ti.get("command") or "", tool == "PowerShell", cwd, root, cfg, get_files)
    if tool.startswith("mcp__") or tool == "WebFetch":
        mark = _production(str(ti), cfg)
        if mark:
            return "Blocked: this call reaches production ('%s')." % mark
    return None
