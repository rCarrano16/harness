"""Is the harness working here? Checks the machine, the settings and the guards, and says what they stopped.

    python doctor.py [repo]
    python doctor.py --probe      a guard must refuse this very command
    python doctor.py --sample     prints an invented key that must arrive hidden

Exit code: 1 something failed; 2 nothing failed, but a check that can be tried here was not proven; 0 all proven.
Inside a session it also checks that each hook ran in this very session: installed is not the same as running.
"""
import json
import os
import re
import shutil
import subprocess
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

KIT = Path(__file__).parent.parent
NOTE, LATER = "note", "later"                  # besides True, False and None (not proven): something to know, and what did not happen yet
sys.path[:0] = [str(KIT / "hooks"), str(KIT / "hooks" / "lib")]
import record
import git_hook
from common import CONFIG_FILES, common_dir, fired, fired_dir, load_config, repo_root, session_id, state_dir


def config_dir():
    return Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")


def settings_files(root):
    return [config_dir() / "settings.json", root / ".claude/settings.json", root / ".claude/settings.local.json"]


def machine():
    v = sys.version_info
    yield v >= (3, 11), "Python %d.%d" % v[:2], "install Python 3.11 or later, available as 'python'"
    exe = shutil.which("python")
    yield bool(exe), "'python' is on the PATH", "the hooks call 'python'; without it every tool call is blocked"
    r = subprocess.run(["git", "--version"], capture_output=True, text=True) if shutil.which("git") else None
    yield bool(r and r.returncode == 0), "git", "install git"


def repository(root):
    try:
        cfg = load_config(root)
    except ValueError as e:
        yield False, "harness configuration", "%s is not valid JSON (%s); every tool call is blocked until it is fixed" % (" or ".join(CONFIG_FILES), e)
        return
    tree = (root / ".git").is_file()             # a worktree reads the harness settings of the main folder
    places = [root] + ([common_dir(root).parent] if tree else [])
    yield any((p / f).is_file() for p in places for f in CONFIG_FILES), "this repository was set up", "run /harness:setup"
    try:
        with record.lock(record.folder(root, cfg)):
            ok = True
    except (OSError, SystemExit):
        ok = False
    yield ok, "the work record can be written (%s)" % record.folder(root, cfg).as_posix(), "check the folder, or set record_dir"
    yield git_hook.installed(root), "git refuses the push of an open phase (pre-push)", (
        "run /harness:setup, or python git_hook.py install. Until then only the guard of the tool checks a push")
    denied = False
    for f in settings_files(root):
        try:
            s = json.loads(f.read_text(encoding="utf-8-sig")) if f.is_file() else {}
        except ValueError:
            yield False, f.as_posix(), "not valid JSON"
            continue
        denied = denied or any(".env" in r for r in (s.get("permissions") or {}).get("deny") or [])
        if s.get("disableAllHooks"):
            yield False, f.as_posix(), "disableAllHooks is on: no guard runs"
    yield denied, "permission rules keep secrets away even without hooks", (
        "personal rules do not travel to a worktree; the guards still work. Run /harness:setup here to add them" if tree else "run /harness:setup")


def guards(root):
    """Ask the guards about calls they must stop. Nothing is executed."""
    import pre_tool
    for what, tool, ti in (("reading a secret", "Read", {"file_path": str(root / ".env")}),
                           ("a force push", "Bash", {"command": "git push --force origin feature/doctor"}),
                           ("a push to main", "Bash", {"command": "git push origin main"})):
        try:
            r = pre_tool.decide({"tool_name": tool, "tool_input": ti, "cwd": str(root)})
            ok = bool(r) and r[0] == "deny"
        except Exception as e:
            ok, what = False, "%s (%s)" % (what, type(e).__name__)
        yield ok, "guard stops " + what, "the guards do not work here; reinstall the plugin"


# Company settings that can leave the plugin installed with no guard running, and what each one does.
COMPANY = {
    "disableAllHooks": "no hook runs",
    "allowManagedHooksOnly": "hooks of a plugin run only if the company turned that plugin on in its own settings",
    "strictKnownMarketplaces": "plugins install only from the sources in this list",
    "blockedMarketplaces": "plugins do not install from the sources in this list",
    "disableSideloadFlags": "loading a plugin for one session by a flag is refused",
    "allowManagedPermissionRulesOnly": "personal and project permission rules are ignored",
}


def company_files():
    base = Path({"win32": r"C:\Program Files\ClaudeCode", "darwin": "/Library/Application Support/ClaudeCode"}.get(sys.platform, "/etc/claude-code"))
    return [base / "managed-settings.json", *sorted((base / "managed-settings.d").glob("*.json")), config_dir() / "remote-settings.json"]


def company_registry():
    """Yield (place, text) of the policies kept in the Windows registry."""
    if sys.platform != "win32":
        return
    import winreg
    for name, hive in (("HKLM", winreg.HKEY_LOCAL_MACHINE), ("HKCU", winreg.HKEY_CURRENT_USER)):
        try:
            with winreg.OpenKey(hive, r"SOFTWARE\Policies\ClaudeCode") as k:
                yield name + r"\SOFTWARE\Policies\ClaudeCode", str(winreg.QueryValueEx(k, "Settings")[0])
        except OSError:
            pass


def company(files=None, registry=None):
    """Yield (setting, place, effect) of what the company set. Which place wins is for the tool to say: /status shows it."""
    texts = []
    for f in company_files() if files is None else files:
        try:
            if f.is_file():
                texts.append((f.as_posix(), f.read_text(encoding="utf-8-sig")))
        except OSError:
            yield "unreadable", f.as_posix(), "ask who looks after this machine what it holds"
    for place, text in texts + list(company_registry() if registry is None else registry):
        try:
            s = json.loads(text)
            s = s if isinstance(s, dict) else {}
        except ValueError:
            yield "unreadable", place, "ask who looks after this machine what it holds"
            continue
        for key, effect in COMPANY.items():
            if s.get(key) or (key == "strictKnownMarketplaces" and s.get(key) == []):      # an empty list allows none
                yield key, place, effect
        for plugin, on in (s.get("enabledPlugins") or {}).items():
            if plugin.startswith("harness@") and isinstance(on, bool):
                yield "enabledPlugins", place, "this plugin is turned %s by the company" % ("on" if on else "off")


def rules():
    for key, place, effect in company():
        yield NOTE, "company setting %s: %s (%s)" % (key, effect, place), ""


SAMPLE = "harness sample, an invented key:"


def mark(root, name):
    """When this mark was left in this session; 0 if never."""
    f = fired_dir(root, session_id()) / name
    return f.stat().st_mtime_ns if f.is_file() else 0


def sample_received(root):
    """Did the model get the invented key hidden? Read in the conversation itself: a hook that answers "hide this" does
    not prove that the tool did it. None when the conversation does not show it."""
    try:
        lines = Path((fired_dir(root, session_id()) / "PostToolUse").read_text(encoding="utf-8")).expanduser().read_text(
            encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return None
    for line in reversed(lines):
        if SAMPLE not in line:
            continue
        try:
            content = (json.loads(line).get("message") or {}).get("content")
        except (ValueError, AttributeError):
            continue
        for c in content if isinstance(content, list) else []:
            got = re.search(SAMPLE + r" (\S+)", json.dumps(c.get("content"))) if isinstance(c, dict) and c.get("type") == "tool_result" else None
            if got:
                return got.group(1).startswith("[REDACTED:")
    return None


def live(root):
    """What really ran in this session. None: nothing shows it yet, which is not the same as ok."""
    if not session_id():
        yield None, "live: hooks firing can only be seen inside a session: run /harness:doctor there", ""
        return
    start, pre, post = max(mark(root, "SessionStart"), mark(root, "UserPromptSubmit")), mark(root, "PreToolUse"), mark(root, "PostToolUse")
    if not (start or pre or post):
        yield (False, "live: the hooks are running in this session",
               "NO GUARD IS ACTIVE. The plugin is off, the session started before it, or the company allows only its own "
               "hooks (see any 'company setting' above, and /status). The steps of the commands still hold, but nothing "
               "enforces them. The pre-push check of git still works")
        return
    yield bool(start), "live: SessionStart or UserPromptSubmit fired", "the session does not get the board, the record or the approval of a push"
    yield bool(pre), "live: PreToolUse fired", "NO GUARD STOPS ANYTHING: secrets, pushes and code before a plan are not checked"
    ran, printed = mark(root, "probe-ran"), mark(root, "sample-printed")
    yield (bool(post) or (False if printed else None), "live: PostToolUse fired", "secrets in the output of a tool are not hidden")
    yield (mark(root, "refused") > ran if ran or mark(root, "refused") else None, "live: a refused call does not run",
           "a guard said no and the command ran, or no guard answered. Treat every guard as off")
    yield (sample_received(root) if printed else None, "live: a secret in an output is hidden",
           "the output reached the model as it was. Do not print anything sensitive")
    for name, when in (("SubagentStart", "an agent starts"), ("SubagentStop", "an agent ends"), ("Stop", "an answer ends")):
        seen = bool(mark(root, name))
        if name == "SubagentStart" and not seen and mark(root, "SubagentStop"):
            yield False, "live: SubagentStart fired", "an agent ended and its start was not seen: nobody checked if it stayed in its role"
            continue
        yield seen or LATER, "live: %s fired%s" % (name, "" if seen else " (not seen yet: fires when %s)" % when), ""


def probe(root):
    """Only runs when no guard refused it."""
    fired({"cwd": str(root), "session_id": session_id()}, "probe-ran")
    print("NOT STOPPED: a guard had to refuse this command and it ran.")
    return 1


def sample(root):
    """An invented key, put together here so that no file holds one."""
    fired({"cwd": str(root), "session_id": session_id()}, "sample-printed")
    print(SAMPLE + " %s\nIt must appear as [REDACTED:aws-key]. If you can read it, outputs are not checked here."
          % ("AKIA" + "HARNESSSAMPLE000"))
    return 0


def stopped(root):
    f = state_dir(root) / "stopped.jsonl"
    rows = [json.loads(l) for l in f.read_text(encoding="utf-8").splitlines() if l] if f.is_file() else []
    if rows:
        print("\nstopped or asked so far: %d" % len(rows))
        for (kind, guard), n in Counter((r["decision"], r["guard"]) for r in rows).most_common():
            print("  %-5s %-12s %d" % (kind, guard, n))
        print("last ones:")
        for r in rows[-5:]:
            print("  %s %s: %s" % (datetime.fromtimestamp(r["ts"]).strftime("%Y-%m-%d %H:%M"), r["tool"], r["reason"]))


def main():
    for s in (sys.stdout, sys.stderr):
        s.reconfigure(encoding="utf-8")
    if sys.argv[1:2] in (["--help"], ["-h"]):
        return print(__doc__)
    if sys.argv[1:2] in (["--probe"], ["--sample"]):
        sys.exit({"--probe": probe, "--sample": sample}[sys.argv[1]](repo_root(".")))
    root, bad = repo_root(sys.argv[1] if len(sys.argv) > 1 else "."), Counter()
    for part in (machine, rules, *(lambda f=f: f(root) for f in (repository, guards, live))):
        for ok, what, fix in part():
            ok = ok if ok in (None, NOTE, LATER) else bool(ok)
            bad[ok] += 1
            print("%-4s %s%s" % ({True: "ok", False: "FAIL"}.get(ok, "--"), what, "\n     -> " + fix if ok is False else ""))
    stopped(root)
    if bad[LATER]:
        print("\nNOT SEEN YET: %d hooks that wait for their moment. Run the doctor again after it." % bad[LATER])
    if bad[None]:
        print("\nNOT PROVEN: %d checks that can be tried were not seen working. This is not a clean result: run /harness:doctor in a session." % bad[None])
    sys.exit(1 if bad[False] else 2 if bad[None] else 0)


if __name__ == "__main__":
    main()
