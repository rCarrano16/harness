"""Shared helpers for every hook: input, config, paths, git and state."""
import json
import os
import re
import subprocess
import sys
from fnmatch import fnmatchcase
from pathlib import Path

DEFAULTS = {
    # File names or paths whose content must never reach the model.
    "default_deny": [
        ".env", ".env.*", "*.pfx", "*.p12", "*.pem", "*.key", "id_rsa*", "id_ed25519*",
        "web.config", "web.*.config", "app.config", "app.*.config",
        "appsettings.prod*.json", "secrets.json", "local.settings.json", "*.publishsettings",
        "*.bak", "*.bacpac", "*.mdf", "*.ldf", "*.dmp", "*.dump", "*.tfstate", "*.tfvars",
        ".netrc", ".pgpass", "credentials", "credentials.json", ".credentials.json",
        "**/.aws/**", "**/.azure/**", "**/.ssh/**",
    ],
    "never_deny": ["*.example", "*.sample", "*.template", "*.pub"],
    "deny_paths": [],            # confirmed by first-contact; always wins
    "allow_paths": [],           # cleared by a human after first-contact
    "production_markers": [],    # host or database names that mean production
    "database_ok": ["localhost", "127.0.0.1", "::1", "(local)", "(localdb)", "host.docker.internal"],   # servers with no real data
    "personal_patterns": [],     # regular expressions of what this business must hide in tool output
    "protected_branches": ["main", "master", "production", "develop", "development", "dev",
                           "staging", "qa", "release/*", "release-*", "sprint/*", "sprint-*"],
    "test_paths": ["tests/**", "**/tests/**", "test/**", "**/*.Tests/**", "**/test_*.py",
                   "**/*_test.py", "**/*Tests.cs", "**/conftest.py"],
    "doc_paths": ["docs/**", "**/docs/**", "**/*.md", "**/openapi*.yaml", "**/openapi*.yml",
                  "**/openapi*.json"],
    # Money, imports and security: a person reads a change in these files line by line.
    "risk_paths": ["*fee*", "*pric*", "*payment*", "*interest*", "*commission*", "*payoff*", "*balance*", "*ledger*",
                   "*amortiz*", "*import*", "*ingest*", "*auth*", "*login*", "*permission*", "*security*", "*crypt*", "*token*",
                   "**/migrations/**", "**/accepted.json", "*.sql"],
    "format": [],                # personal file only: "*.py: ruff format {file}"
    "test_command": [],          # the tests of the whole project, as a list: ["python", "-m", "pytest"]
    "record_dir": "",            # where the work record lives; empty: ~/.harness/records/<repository>
}
# Left behind by running tests or builds. Nobody wrote them, so they are never a change to judge.
GENERATED = ["*.pyc", "**/__pycache__/**", "**/.pytest_cache/**", "**/.mypy_cache/**", "**/.ruff_cache/**", "**/*.egg-info/**",
             "**/node_modules/**", "**/obj/**", "**/bin/debug/**", "**/bin/release/**", "**/TestResults/**", ".coverage"]
CONFIG_FILES = (".claude/harness.json", ".claude/harness.local.json")


def in_agent():
    """True inside a session of an AI tool. This, session_id() and outside() are the only places that name a tool:
    the adapter of another tool sets HARNESS_AGENT and HARNESS_SESSION."""
    return bool(os.environ.get("HARNESS_AGENT") or os.environ.get("CLAUDECODE"))


def session_id():
    return os.environ.get("HARNESS_SESSION") or os.environ.get("CLAUDE_CODE_SESSION_ID") or ""


def outside(sid=""):
    """The environment without the marks of this session, for a session of its own; with an id, as seen from inside that one.
    What chooses the account or the provider stays."""
    own = re.compile(r"^(HARNESS_(AGENT|SESSION)|CLAUDECODE|CLAUDE_(PID|EFFORT)|CLAUDE_CODE_(CHILD|SESSION|MESSAGING|BRIDGE|ENTRYPOINT|EXECPATH|STARTER)\w*)$")
    env = {k: v for k, v in os.environ.items() if not own.match(k)}
    return dict(env, CLAUDECODE="1", CLAUDE_CODE_SESSION_ID=sid) if sid else env


def read_input():
    data = json.loads(sys.stdin.buffer.read().decode("utf-8"))
    if not isinstance(data, dict):
        raise ValueError("hook input is not an object")
    return data


def emit(obj):
    sys.stdout.buffer.write(json.dumps(obj).encode("utf-8"))


def git(cwd, *args):
    """Run git; return stdout, or None when git fails."""
    try:
        r = subprocess.run(["git", "-C", str(cwd), "-c", "core.quotepath=off", *args],
                           capture_output=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return r.stdout.decode("utf-8", "replace") if r.returncode == 0 else None


def split_git(argv, cwd):
    """Return (subcommand, its arguments, folder) of a git command line."""
    i = 1
    while i < len(argv):
        a = argv[i]
        if a == "-C" and i + 1 < len(argv):
            cwd = resolve(argv[i + 1], cwd)
            i += 2
        elif a in ("-c", "--git-dir", "--work-tree", "--namespace") and i + 1 < len(argv):
            i += 2
        elif a.startswith("-"):
            i += 1
        else:
            return a, argv[i + 1:], cwd
    return "", [], cwd


def _layout(cwd):
    """(root, private git folder, common git folder) read from disk: starting git costs 30 ms, on every tool call.

    None when the layout is not the usual one; the caller then asks git.
    """
    if any(os.environ.get(v) for v in ("GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR")):
        return None
    here = Path(os.path.realpath(str(cwd)))
    for root in (here, *here.parents):
        dot = root / ".git"
        try:
            if dot.is_dir() and (dot / "HEAD").is_file():
                return root, dot, dot
            if dot.is_file():
                own = Path(os.path.normpath(root / dot.read_text(encoding="utf-8").split("gitdir:", 1)[1].strip()))
                common = own / "commondir"
                return root, own, Path(os.path.normpath(own / common.read_text(encoding="utf-8").strip())) if common.is_file() else own
        except (OSError, IndexError, ValueError):
            return None
    return None


def branch(cwd):
    """The current branch; empty on a detached HEAD."""
    found = _layout(cwd)
    if found:
        try:
            head = (found[1] / "HEAD").read_text(encoding="utf-8").strip()
            if head != "ref: refs/heads/.invalid":           # reftable repositories keep HEAD elsewhere
                return head[16:] if head.startswith("ref: refs/heads/") else ""
        except OSError:
            pass
    return (git(cwd, "symbolic-ref", "--short", "HEAD") or "").strip()


def common_dir(cwd):
    """The git folder all worktrees share, or None outside a repository."""
    found = _layout(cwd)
    if found:
        return found[2]
    out = git(cwd, "rev-parse", "--path-format=absolute", "--git-common-dir")
    return Path(out.strip()) if out else None


def repo_root(cwd):
    found = _layout(cwd)
    if found:
        return found[0]
    out = git(cwd, "rev-parse", "--show-toplevel")
    return Path(out.strip()) if out else Path(cwd)


def state_dir(cwd):
    """One place for evidence and logs, shared by all worktrees and never versioned."""
    shared = common_dir(cwd)
    base = shared / "harness" if shared else Path.home() / ".claude" / "harness-state"
    base.mkdir(parents=True, exist_ok=True)
    return base


def fired(data, what):
    """Leave a mark that this hook ran in this session, with the path of the conversation: the doctor reads both. Losing a mark never stops a call."""
    try:
        d = fired_dir(data.get("cwd") or ".", data.get("session_id"))
        d.mkdir(parents=True, exist_ok=True)
        (d / re.sub(r"[^\w-]", "", what or "unknown")).write_text(str(data.get("transcript_path") or ""), encoding="utf-8")
    except (OSError, TypeError):
        pass


def fired_dir(cwd, sid):
    return state_dir(cwd) / "fired" / (re.sub(r"[^\w-]", "", sid or "") or "unknown")


def read_rule(p):
    """The permission rule that keeps the built-in Read and Grep away from a path."""
    return "Read(%s)" % (p if p.startswith("**/") else "**/" + p if "/" not in p else "/" + p)


def load_config(root):
    cfg = {k: list(v) if isinstance(v, list) else v for k, v in DEFAULTS.items()}
    main = None
    if (Path(root) / ".git").is_file():        # a worktree: ignored files did not travel with it
        shared = common_dir(root)
        main = shared.parent if shared else None
    for name in CONFIG_FILES:
        f = Path(root) / name
        if main and not f.is_file():
            f = main / name
        if f.is_file():
            own = name.endswith(".local.json")
            # A broken config raises: the guard then blocks instead of running unprotected.
            for k, v in json.loads(f.read_text(encoding="utf-8-sig")).items():
                if k == "format" and not own:
                    continue
                if isinstance(cfg.get(k), str) and isinstance(v, str):
                    cfg[k] = v
                elif k in cfg and isinstance(v, list):
                    cfg[k] = v if k in ("test_paths", "doc_paths", "test_command") else cfg[k] + v
    return cfg


def installed_mark(root):
    """Where the note 'this repository has the push check' lives: outside .git, so it does not vanish with the hooks."""
    import hashlib
    base = Path(os.environ.get("HARNESS_RECORDS") or Path.home() / ".harness" / "records").parent / "installed"
    return base / hashlib.sha1(os.path.realpath(common_dir(root) or root).lower().encode()).hexdigest()[:16]


def push_check_gone(root):
    """The reason every call stops: the push check was installed here and is not there any more. None otherwise."""
    mark = installed_mark(root)
    if not mark.is_file():
        return None
    hook = Path(mark.read_text(encoding="utf-8").strip())
    try:
        ok = "pre_push.py" in hook.read_text(encoding="utf-8", errors="replace")
    except OSError:
        ok = False
    return None if ok else ("Blocked: the push check that the harness put in git (%s) is gone, so nothing runs here. A person runs "
                            "install.py again in their own terminal, or removes %s if they took the harness out." % (hook.as_posix(), mark.as_posix()))


def norm(path):
    """Forward slashes, and /c/x or /mnt/c/x written as c:/x on Windows."""
    p = str(path).replace("\\", "/")
    if os.name == "nt":
        m = re.match(r"^/(?:mnt/)?([a-zA-Z])(/|$)", p)
        if m:
            p = m.group(1) + ":/" + p[m.end():]
    return p


def resolve(path, cwd):
    p = os.path.expanduser(norm(path))
    full = p if os.path.isabs(p) else os.path.join(str(cwd), p)
    try:
        full = os.path.realpath(full)      # follow links, so a link cannot hide a secret
    except OSError:
        full = os.path.normpath(full)
    return full.replace("\\", "/")


def relative(full, root):
    r = os.path.realpath(str(root)).replace("\\", "/").rstrip("/")
    if full.lower().startswith(r.lower() + "/"):
        return full[len(r) + 1:]
    return full


PROSE = ("md", "markdown", "rst", "adoc", "png", "jpg", "jpeg", "gif", "svg", "webp", "pdf", "drawio", "mmd", "puml")


def is_doc(rel, cfg):
    """A document: a file doc_paths names, or prose and pictures in a folder it names. A script, a query or a contract
    kept in a folder of documents is code: it is tested, reviewed and read like the rest. A pattern names a folder when
    its last part is only wildcards (docs/**, docs/*, wiki/**/*.*); with any letter there (*.md, openapi*.yaml) it names files."""
    name = rel.replace("\\", "/").rsplit("/", 1)[-1].lower()
    prose = "." in name and name.rsplit(".", 1)[-1] in PROSE
    return any(matches(rel, [p]) and (prose or re.sub(r"\[[^\]]*\]|[*.?]", "", p.replace("\\", "/").rsplit("/", 1)[-1]) != "") for p in cfg["doc_paths"])


def matches(rel, patterns):
    """gitignore-like: a pattern without a slash matches the file name at any depth."""
    rel = rel.replace("\\", "/").lower()
    name = rel.rsplit("/", 1)[-1]
    for pat in patterns:
        p = pat.replace("\\", "/").lower()
        if "/" not in p:
            if fnmatchcase(name, p):
                return True
            continue
        p = p[2:] if p.startswith("./") else p
        if fnmatchcase(rel, p) or (p.startswith("**/") and fnmatchcase("/" + rel, p[2:])):
            return True
    return False


def is_protected(rel, cfg):
    if matches(rel, cfg["deny_paths"]):
        return True
    if matches(rel, cfg["allow_paths"]) or matches(rel, cfg["never_deny"]):
        return False
    return matches(rel, cfg["default_deny"])


def role(data):
    """Short agent name: 'harness:implementer' -> 'implementer'. Empty for the main session."""
    return (data.get("agent_type") or "").rsplit(":", 1)[-1] if data.get("agent_id") else ""
