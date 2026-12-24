"""Put the harness in a repository and prove it works there. One command, no questions; run it again to complete or update.

    python install.py [repo]

It decides by what the repository already uses, and stops only for what is a person's to say:
    --reviewed                 you looked at the secrets or personal data it listed (they stay blocked for the assistant)
    --test-command "<cmd>"     the tests of the whole project; it does not guess when a test could reach something real
    --no-tests                 there is no command that can run here
    --record-dir <folder>      keep the work record in the log this repository already has
    --own-record               this repository has session commands of its own, and the harness keeps its own record

Exit code 0 only with READY: every part was seen working, the guards in a real session. No file that git tracks is changed.
"""
import argparse
import hashlib
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

KIT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(KIT / "hooks" / "lib"), str(KIT / "scripts")]
import doctor
import first_contact
import git_hook
import phase
import worktree
from common import git, in_agent, load_config, matches, outside, repo_root
from secrets_rules import redact

PLUGIN, MARKET, OLDEST = "harness@engineering", "engineering", (2, 1, 295)
PERSONAL = ("CLAUDE.local.md", ".claude/settings.local.json", ".claude/harness.local.json")
# What a test can use to reach a real system without a word of it in the code.
TOUCHES = re.compile(r"(?i)^(ConnectionStrings__.*|DATABASE_URL|AWS_.*|AZURE_.*|ARM_.*|GOOGLE_APPLICATION_CREDENTIALS)$")
DATABASE = re.compile(r"(?im)^\s*image:.*(postgres|mysql|mariadb|mssql|sql-?server|azure-sql|oracle|mongo|redis)")
REAL_TESTS = re.compile(r"(?i)(integration|e2e|functional)")
# A connection needs no password to be real: the login of the machine is enough.
CONNECTS = [re.compile(r"(?i)(?:\b(?:server|data source|address|addr|network address|host|endpoint))\s*=\s*([^;\"'\s]+)\s*;"),
            re.compile(r"(?i)\b(?:postgres(?:ql)?(?:\+\w+)?|mysql(?:\+\w+)?|mssql(?:\+\w+)?|mongodb(?:\+srv)?|rediss?|amqps?|sb)://(?:[^@/\s\"']*@)?([^/\s\"'?]+)"),
            re.compile(r"(?im)^\s*[\"']?\w*(?:db|database|sql|pg|mongo|redis)\w*(?:host|server)[\"']?\s*[:=]\s*[\"']?([^\s\"',;#]+)")]
HERE = {"localhost", "127.0.0.1", "::1", "[::1]", "(localdb)", ".", "(local)", "host.docker.internal", "0.0.0.0", ""}
SETTINGS = (".json", ".config", ".yml", ".yaml", ".toml", ".ini", ".cfg", ".env", ".properties", ".xml")
CODE = (".py", ".cs", ".vb", ".js", ".ts", ".java", ".go", ".rb", ".php")
BUILT = {"node_modules", ".venv", "venv", "site-packages", ".git"}
AREAS = "## Read line by line"


class Stop(Exception):
    pass


def claude(cwd, *args, text=None, limit=120):
    """Run the claude command as a session of its own, even when this script was called from inside one."""
    exe = shutil.which("claude")
    if not exe:
        return 127, "the claude command was not found"
    try:
        r = subprocess.run([exe, *args], cwd=cwd, env=outside(), input=(text or "").encode("utf-8"), capture_output=True, timeout=limit)
    except subprocess.TimeoutExpired:
        return 124, "no answer in %d seconds" % limit
    out = r.stdout.decode("utf-8", "replace")
    return r.returncode, out if r.returncode == 0 or out.strip().startswith("{") else out + r.stderr.decode("utf-8", "replace")


def proof(root, sid):
    """The verdict comes from the marks the hooks left in that session, not from what the model says about it."""
    r = subprocess.run([sys.executable, str(KIT / "scripts/doctor.py"), str(root)], cwd=root, env=outside(sid), capture_output=True)
    bad = [l for l in r.stdout.decode("utf-8", "replace").splitlines() if l.startswith(("FAIL", "     ->"))
           or (l.startswith("--") and "not seen yet" not in l and "company setting" not in l)]
    return r.returncode, "\n".join(bad) or r.stderr.decode("utf-8", "replace")[-500:]


def company():
    return list(doctor.company())


def words(text):
    """A command line as a list. On Windows a backslash is part of a path."""
    if os.name != "nt":
        return shlex.split(text)
    return [w[1:-1] if len(w) > 1 and w[0] == w[-1] and w[0] in "\"'" else w for w in shlex.split(text, posix=False)]


def content(root, name):
    f = root / name
    return f.read_text(encoding="utf-8", errors="replace") if f.is_file() and f.stat().st_size < 1_000_000 else ""


def python_of(root):
    """The Python that has the packages of this repository."""
    for home in (root / ".venv", root / "venv", os.environ.get("VIRTUAL_ENV")):
        for exe in ("Scripts/python.exe", "bin/python"):
            if home and (Path(home) / exe).is_file():
                return (Path(home) / exe).as_posix()
    return "python"


def detect_tests(root, files):
    """Every runner this repository declares."""
    found = []
    declared = " ".join(content(root, f) for f in files if matches(f, ["requirements*.txt", "pyproject.toml", "setup.cfg", "tox.ini"]))
    if any(matches(f, ["test_*.py", "*_test.py"]) for f in files) and ("pytest" in declared or any(f.endswith("pytest.ini") for f in files)):
        found.append([python_of(root), "-m", "pytest"])
    try:
        script = (json.loads(content(root, "package.json") or "{}").get("scripts") or {}).get("test") or ""
    except (ValueError, AttributeError):
        script = ""
    if script and "no test specified" not in script:
        found.append(["npm", "test"])
    solutions = [f for f in files if f.lower().endswith((".sln", ".slnx"))]
    if len(solutions) == 1 and any(re.search(r"(?i)tests?\.\w+proj$", f) for f in files):
        found.append(["dotnet", "test", solutions[0]])
    return found


def detect_format(root, has=shutil.which):
    """A formatter only where the repository already uses it: anywhere else it would rewrite the code of others."""
    project, commit = content(root, "pyproject.toml"), content(root, ".pre-commit-config.yaml")
    if ("[tool.ruff.format]" in project or "ruff-format" in commit) and has("ruff"):
        return ["*.py: ruff format {file}"]
    if ("[tool.black]" in project or "psf/black" in commit) and has("black"):
        return ["*.py: black -q {file}"]
    return []


def connections(root, files):
    """(file, host) of each connection to another machine, in settings and in code, ignored files too. Not in pages of text."""
    ignored = (git(root, "ls-files", "-z", "-o", "-i", "--exclude-standard") or "").split("\0")
    for f in sorted(set(files) | {f for f in ignored if f.lower().endswith(SETTINGS)}):
        if not (f.lower().endswith(SETTINGS + CODE) or "/.env" in "/" + f.lower()) or BUILT & set(f.split("/")):
            continue
        text = content(root, f)
        for rx in CONNECTS:
            for m in rx.finditer(text):
                host = re.sub(r"(?i)^(tcp|np|lpc):", "", m.group(1)).split("\\")[0].split(",")[0]
                host = host if host.startswith("[") or host.count(":") > 1 else host.split(":")[0]
                if host.lower() not in HERE and not re.search(r"[$<>{}%]", host):
                    yield f, host


def may_touch(root, files, found, hosts):
    """Signs that running the tests could reach a real system. Only when there is none do the tests run without being asked."""
    out = []
    if found:
        out.append("the scan found files to look at")
    if hosts:
        out.append("the code names production hosts")
    out += ["%s uses secrets kept outside the repository" % f for f in files if f.lower().endswith("proj") and "UserSecretsId" in content(root, f)]
    out += ["%s starts a database" % f for f in files if matches(f, ["*compose*.yml", "*compose*.yaml"]) and DATABASE.search(content(root, f))]
    out += ["%s connects to %s" % c for c in sorted(set(connections(root, files)))]
    real = sorted({part for f in files for part in f.split("/") if REAL_TESTS.search(part)})
    if real:
        out.append("there are tests called %s" % ", ".join(real[:3]))
    names = sorted(k for k in os.environ if TOUCHES.match(k))
    if names:
        out.append("this terminal has %s" % ", ".join(names[:5]))
    return out


def picture(root):
    """Each tracked file that differs from the last commit, and its content."""
    names = [f for f in (git(root, "diff", "HEAD", "--name-only", "-z") or "").split("\0") if f]
    return {f: hashlib.sha256((root / f).read_bytes()).hexdigest() if (root / f).is_file() else "" for f in names}


def changed(before, after):
    return sorted(f for f in set(before) | set(after) if before.get(f) != after.get(f))


def page_of(text):
    """The page in the answer, without a fence or words around it."""
    lines = text.strip().splitlines()
    start = next((n for n, l in enumerate(lines) if l.startswith("# ")), None)
    if start is None:
        return ""
    end = len(lines)
    if start and lines[start - 1].startswith("```"):
        end = max([n for n, l in enumerate(lines) if n > start and l.strip() == "```"] or [end])
    return "\n".join(lines[start:end]).rstrip() + "\n"


def areas(page):
    part = page.split(AREAS, 1)[1].split("\n## ", 1)[0] if AREAS in page else ""
    return [l.strip()[2:] for l in part.splitlines() if l.strip().startswith("- ")]


class Install:
    def __init__(self, root, a, say):
        self.root, self.a, self.say, self.bad, self.cost, self.areas = root, a, say, 0, 0.0, []
        self.own = root / ".claude/harness.local.json"

    def ok(self, text):
        self.say("ok     " + text)

    def note(self, text):
        self.say("--     " + text)

    def look(self, text):
        self.say("check  " + text)

    def fail(self, text, fix):
        self.bad += 1
        self.say("FAIL   %s\n       -> %s" % (text, fix))

    def stop(self, text, fix):
        self.fail(text, fix)
        raise Stop

    def answers(self):
        return json.loads(self.own.read_text(encoding="utf-8-sig")) if self.own.is_file() else {}

    def keep(self, drop=(), **kw):
        c = {k: v for k, v in self.answers().items() if k not in drop}
        self.own.write_text(json.dumps(dict(c, **kw), indent=2) + "\n", encoding="utf-8")

    def ask(self, *args, text, limit):
        """One session of the model. Return (its result, None) or (None, why not)."""
        code, out = claude(self.root, "-p", "--output-format", "json", "--strict-mcp-config", "--max-budget-usd", "2",
                           "--model", self.a.model, *args, text=text, limit=limit)
        try:
            d = json.loads(out)
        except ValueError:
            d = {}
        self.cost += d.get("total_cost_usd") or 0
        if code == 0 and not d.get("is_error") and d.get("session_id"):
            return d, ""
        return None, " ".join(str(d.get("result") or d.get("subtype") or out).split())[-300:]

    def steps(self):
        for part in (self.tracked, self.scan, self.setup, self.markers, self.record, self.tests, self.plugin, self.page, self.live, self.trees):
            part()

    def markers(self):
        if not load_config(self.root)["production_markers"]:
            self.look("no production server is named, so the guard cannot refuse a command that reaches one. Add their names "
                      "to production_markers in .claude/harness.local.json, and to database_ok the servers that hold no real data")

    def tracked(self):
        held = [f for f in PERSONAL if worktree.tracked(self.root, f)]
        if held:
            self.stop("the team keeps %s in git, and this would write there" % ", ".join(held), "agree with the team what to do with it. Nothing was written")

    def scan(self):
        self.found, self.hosts, n = first_contact.scan(self.root)
        if git(self.root, "rev-parse", "--verify", "HEAD"):
            self.found += first_contact.scan_history(self.root)
        self.held = sorted({"%s%s (%s)" % (f["file"], ":%d" % f["line"] if f.get("line") else "",
                                           f["kind"] + (", in commit " + f["commit"] if f.get("commit") else ""))
                            for f in self.found if f["level"] in ("secret", "personal")})
        if not self.held:
            self.ok("no secret and no personal data in %d files and in the history" % n)

    def setup(self):
        files = [doctor.config_dir() / "settings.json", self.root / ".claude/settings.json", self.root / ".claude/settings.local.json"]
        line = any('"statusLine"' in f.read_text(encoding="utf-8", errors="replace") for f in files if f.is_file())
        args = ([] if line else ["--statusline"]) + (["--record-dir", self.a.record_dir] if self.a.record_dir else [])
        r = subprocess.run([sys.executable, str(KIT / "scripts/setup_repo.py"), str(self.root), *args], capture_output=True)
        if r.returncode:
            self.stop("the setup did not run", (r.stderr or r.stdout).decode("utf-8", "replace").strip()[-400:])
        d = self.facts = json.loads(r.stdout.decode("utf-8", "replace"))
        self.ok("guard rails for %s; status line %s" % (", ".join(d["stacks"]) or "any language", "kept as it was" if line else "on"))
        hidden = d["blocked_until_a_human_looks"] + d["blocked_data"]
        if hidden:
            self.look("blocked for the assistant until you clear them (setup_repo.py --clear <file>): %s" % ", ".join(hidden[:10]))
        if d["production"]:
            self.note("commands that name these are stopped: %s" % ", ".join(d["production"][:10]))
        if d["other_branches"]:
            self.look("does the team share any of these branches? Protect it with setup_repo.py --protect: %s" % ", ".join(d["other_branches"][:8]))
        for what in (d["push_check"], git_hook.install_tree(self.root)):
            (self.ok if what.startswith("installed") else self.look)("git: " + what.removeprefix("installed: "))
        if self.held and not self.a.reviewed:
            self.stop("secrets or personal data. They are blocked, and no AI session was opened:\n         " + "\n         ".join(self.held[:20]),
                      "look at each one. A committed secret is already exposed: tell its owner. Then run this again with --reviewed, in your terminal")
        if self.held:
            self.note("secrets or personal data you reviewed, still blocked: %d" % len(self.held))

    def record(self):
        if self.a.own_record:
            self.keep(own_record=True)
        said, own = self.answers(), self.facts["session_commands_already_here"]
        if own and not said.get("record_dir") and not said.get("own_record"):
            self.stop("this repository has session commands of its own (%s), and the same work would be recorded twice" % ", ".join(own),
                      "run this again with --record-dir <the folder of its log>, or with --own-record to keep both apart")
        folder = load_config(self.root)["record_dir"]
        if folder and not Path(folder).expanduser().is_dir():
            self.stop("the folder of the work record does not exist: %s" % folder, "give the right one with --record-dir")

    def tests(self):
        self.ran = ""
        given, have = words(self.a.test_command) if self.a.test_command else None, load_config(self.root)["test_command"]
        if self.a.no_tests:
            self.keep(no_tests=True)
        if have and not given:
            self.ran = " ".join(have)
            return self.ok("tests: %s (already set)" % self.ran)
        if self.answers().get("no_tests") and not given:
            return self.note("tests: you said none can run here. Each phase closes with its own")
        how = "run this again, in your terminal, with --test-command \"<command>\" if you know it is safe to run here, or with --no-tests"
        files = [f for f in (git(self.root, "ls-files", "-z", "-co", "--exclude-standard") or "").split("\0") if f]
        found = [given] if given else detect_tests(self.root, files)
        if not found:
            return self.fail("tests: no command found for the whole project", how)
        risk = [] if given else may_touch(self.root, files, self.found, self.hosts)
        if risk:
            return self.fail("tests: not run, because they could reach something real: " + "; ".join(risk[:6]), how)
        if len(found) > 1:
            return self.fail("tests: more than one runner (%s)" % " | ".join(" ".join(c) for c in found), how)
        cmd, before = found[0], picture(self.root)
        if cmd[0] == "python":
            cmd = [python_of(self.root), *cmd[1:]]
        try:
            r = subprocess.run([shutil.which(cmd[0]) or cmd[0], *cmd[1:]], cwd=self.root, env=dict(os.environ, CI="1"), stdin=subprocess.DEVNULL,
                               stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=900)
            code, out = r.returncode, redact(r.stdout.decode("utf-8", "replace"))[0]
        except subprocess.TimeoutExpired:
            code, out = 1, "more than 15 minutes"
        except OSError as e:
            code, out = 1, str(e)
        touched, failed, line = changed(before, picture(self.root)), phase.failures(out), " ".join(cmd)
        if touched:
            return self.fail("tests: %s changed files of the team: %s" % (line, ", ".join(touched[:8])),
                             "see them with git diff and restore what you do not want. Then " + how)
        if code and not failed:
            return self.fail("tests: %s did not run: %s" % (line, " ".join(out.split())[-300:]), "fix what is missing, or " + how)
        self.keep(drop=["no_tests"], test_command=cmd)
        self.ran = line
        if failed:
            self.look("tests: %s is set. These already fail, and do not count against new work: %s" % (line, ", ".join(failed[:10])))
        else:
            self.ok("tests: %s passes, and a phase closes only with it" % line)

    def plugin(self):
        have = load_config(self.root)["format"]
        fmt = have or detect_format(self.root)
        if fmt and not have:
            self.keep(format=fmt)
        self.note("formatter: %s" % (", ".join(fmt) or "off, because this repository declares none that is installed here"))
        code, out = claude(self.root, "--version")
        v = re.search(r"(\d+)\.(\d+)\.(\d+)", out) if code == 0 else None
        if not v or tuple(map(int, v.groups())) < OLDEST:
            self.stop("Claude Code: %s" % out.strip()[:200], "install version %d.%d.%d or later" % OLDEST)
        rows = company()
        on = any(k == "enabledPlugins" and e.endswith("turned on by the company") for k, _, e in rows)
        off = [r for r in rows if r[0] == "disableAllHooks" or (r[0] == "allowManagedHooksOnly" and not on)
               or (r[0] == "enabledPlugins" and "turned off" in r[2])]
        ask = "ask whoever looks after this machine to allow the plugin %s, from %s, with its hooks. Do not go around it" % (PLUGIN, KIT.as_posix())
        if off:
            self.stop("company policy: " + "; ".join("%s, %s (%s)" % (k, e, p) for k, p, e in off), ask)
        try:
            logged = json.loads(claude(self.root, "auth", "status")[1]).get("loggedIn")
        except (ValueError, AttributeError):
            logged = None
        if logged is False:
            self.stop("Claude Code is not signed in", "run claude auth login, then this again")
        if not self.enabled(self.root):
            self.market(ask if rows else None)
            code, out = claude(self.root, "plugin", "install", PLUGIN, "--scope", "local")
            if code or not self.enabled(self.root):
                self.stop("the plugin did not install: %s" % " ".join(out.split())[-300:],
                          ask if rows else "claude plugin install %s --scope local shows why" % PLUGIN)
        self.ok("plugin on in this repository")

    def market(self, ask):
        """The source is this very folder: nothing is fetched from the internet."""
        try:
            rows = json.loads(claude(self.root, "plugin", "marketplace", "list", "--json")[1])
        except ValueError:
            rows = []
        here = next((m for m in rows if m.get("name") == MARKET), None)
        if here:
            place = Path(here.get("installLocation") or here.get("path") or ".").resolve()
            if place != KIT and not KIT.is_relative_to((doctor.config_dir() / "plugins").resolve()):
                self.stop("the name '%s' already points to another place: %s" % (MARKET, here.get("path") or here.get("repo") or here.get("url") or place),
                          "if this copy should take its place: claude plugin marketplace remove %s, then run this again" % MARKET)
            return
        code, out = claude(self.root, "plugin", "marketplace", "add", str(KIT))
        if code:
            self.stop("this folder was not accepted as a source of plugins: %s" % " ".join(out.split())[-300:],
                      ask or "claude plugin marketplace add \"%s\" shows why" % KIT)

    def enabled(self, folder):
        try:
            return any(p.get("enabled") for p in json.loads(claude(folder, "plugin", "list", "--json")[1]) if p.get("id") == PLUGIN)
        except (ValueError, AttributeError):
            return False

    def page(self):
        dst = self.root / "CLAUDE.local.md"
        if dst.is_file():
            self.ok("CLAUDE.local.md is there, kept as it was")
        else:
            facts = subprocess.run([sys.executable, str(KIT / "scripts/repo_facts.py"), str(self.root)], capture_output=True).stdout.decode("utf-8", "replace")
            read = lambda f: (KIT / "templates" / f).read_text(encoding="utf-8")
            prompt = "\n\n".join([read("first-page.md"), "# Template\n" + read("CLAUDE.md"), "# Command that was run\n" + (self.ran or "none"), "# Facts\n" + facts])
            d, why = self.ask("--tools", "Read,Grep,Glob", "--permission-mode", "dontAsk", text=prompt, limit=900)
            text = page_of(d.get("result") or "") if d else ""
            whole = (self.root / "CLAUDE.md").is_file() or ("## Commands" in text and AREAS in text)
            if not text or not whole or len(text.splitlines()) > 120:
                return self.fail("CLAUDE.local.md: no page that can be used came back. %s" % why, "run this again")
            dst.write_text(redact(text)[0], encoding="utf-8", newline="\n")
            self.ok("CLAUDE.local.md written from the code")
        r = subprocess.run([sys.executable, str(KIT / "scripts/check_citations.py"), str(dst), "--root", str(self.root), "--fix"], capture_output=True)
        wrong = [l for l in r.stdout.decode("utf-8", "replace").splitlines()[:-1] if l.strip()]
        if wrong:
            self.look("lines of the page that do not match the code. Correct or remove them:\n         " + "\n         ".join(wrong[:8]))
        self.areas = areas(dst.read_text(encoding="utf-8", errors="replace"))

    def live(self):
        allow = ["%s(python *doctor.py*)" % t for t in ("Bash", "PowerShell")]
        d, why = self.ask("--permission-mode", "default", "--allowedTools", *allow, text="/harness:doctor", limit=600)
        if not d:
            return self.fail("the live check did not finish: %s" % why, "run this again. In a session, /harness:doctor shows the same")
        code, bad = proof(self.root, d["session_id"])
        if code:
            return self.fail("the guards were not all seen working in a real session:\n         " + bad.replace("\n", "\n         "),
                             "correct the lines above and run this again")
        self.ok("guards seen working in a real session")

    def trees(self):
        for block in (git(self.root, "worktree", "list", "--porcelain") or "").split("\n\n"):
            tree = Path(block.strip().split("\n", 1)[0].removeprefix("worktree ").strip())
            if not block.strip() or not tree.is_dir() or tree.resolve() == self.root.resolve():
                continue
            try:
                new = worktree.sync(self.root, tree)
            except (OSError, ValueError) as e:
                self.fail("worktree %s: %s" % (tree.name, e), "correct its .claude/settings.local.json and run this again")
                continue
            if self.enabled(tree):
                self.ok("worktree %s: plugin on%s" % (tree.name, ", updated: " + ", ".join(new) if new else ""))
            else:
                self.fail("worktree %s: the plugin is off there" % tree.name, "look at its .claude/settings.local.json")


def run(argv, say=print):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("repo", nargs="?", default=".")
    ap.add_argument("--reviewed", action="store_true")
    ap.add_argument("--no-tests", action="store_true")
    ap.add_argument("--own-record", action="store_true")
    ap.add_argument("--test-command")
    ap.add_argument("--record-dir")
    ap.add_argument("--model", default="sonnet", help="the model of the two sessions this script opens (default: sonnet)")
    a = ap.parse_args(argv)
    if in_agent() and (a.reviewed or a.no_tests or a.test_command):
        raise SystemExit("this answer belongs to the user. Ask them to run it in their own terminal:\n  python \"%s\" %s" % (
            Path(__file__).as_posix(), " ".join('"%s"' % x if " " in x else x for x in argv)))
    if git(a.repo, "rev-parse") is None:
        raise SystemExit("not a git repository: %s" % a.repo)
    root = repo_root(a.repo)
    if (root / ".git").is_file():
        raise SystemExit("this is a worktree. Run it on the main folder, and every worktree receives the same: %s" % worktree.main_of(root))
    say("harness: %s\n" % root.name)
    before, job = picture(root), Install(root, a, say)
    try:
        job.steps()
    except Stop:
        pass
    touched = changed(before, picture(root))
    if touched and not job.bad:
        job.fail("files of the team changed while this ran: %s" % ", ".join(touched[:8]), "see them with git diff")
    if job.areas:
        say("check  a person reads every change here. Is the list right? It is in CLAUDE.local.md\n         " + "\n         ".join(job.areas))
    if job.cost:
        say("\nmodel use at list price: US$ %.2f" % job.cost)
    if job.bad:
        say("\nNOT READY: %d to solve above. What was done stays. Run this again after it." % job.bad)
        return 1
    say("\nREADY. Open a new session in %s%s" % (
        root.as_posix(), ". The guards do not work in this session, which started before them" if in_agent() else ""))
    return 0


if __name__ == "__main__":
    for s in (sys.stdout, sys.stderr):
        s.reconfigure(encoding="utf-8", line_buffering=True)
    sys.exit(run(sys.argv[1:]))
