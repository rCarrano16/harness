"""Just enough shell parsing to know which commands a line really runs."""
import re

_OPS = ("&&", "||", ";", "|", "&", "\n", "(", ")", "{", "}", "`")
_SHELLS = {"bash", "sh", "zsh", "dash", "cmd", "powershell", "pwsh"}
_PREFIX = {"sudo", "env", "time", "nohup", "command", "exec", "xargs", "winpty", "then", "do",
           "else", "if", "while", "!", "&", "iex", "invoke-expression", "eval", "timeout", "nice"}


class Command(list):
    """argv, plus how the command gets its input."""
    xargs = False        # its arguments come from the pipe
    feeds = ()           # commands before it in the same pipeline


def _strip_heredocs(cmd):
    """Drop heredoc bodies that are plain text; keep those fed to a shell."""
    lines, out, i = cmd.split("\n"), [], 0
    while i < len(lines):
        line = lines[i]
        out.append(line)
        m = re.search(r"<<-?\s*([\"']?)(\w+)\1", line)
        i += 1
        if m:
            keep = re.search(r"\b(bash|sh|zsh|pwsh|powershell|python3?|node)\b", line[:m.start()] + line[m.end():])
            while i < len(lines) and lines[i].strip() != m.group(2):
                if keep:
                    out.append(lines[i])
                i += 1
            i += 1
    return "\n".join(out)


def _tokens(cmd, powershell):
    """Yield words and operators, honouring quotes. Words keep their unquoted text."""
    buf, has, i, n = "", False, 0, len(cmd)
    esc = "`" if powershell else "\\"
    while i < n:
        c = cmd[i]
        if c == esc and i + 1 < n and (cmd[i + 1] in " \"'$\n;&|()" or powershell):
            if cmd[i + 1] != "\n":
                buf, has = buf + cmd[i + 1], True
            i += 2
            continue
        if c in "\"'":
            j = i + 1
            while j < n and cmd[j] != c:
                j += 2 if (cmd[j] == esc and c == '"') else 1
            part = cmd[i + 1:j]
            buf, has = buf + part, True
            if c == '"':                          # commands inside "$( )" still run
                for sub in re.findall(r"\$\(([^()]*)\)|`([^`]*)`", part):
                    yield "sub", sub[0] or sub[1]
            i = j + 1
            continue
        if c in " \t\r":
            if has:
                yield "word", buf
            buf, has = "", False
            i += 1
            continue
        op = next((o for o in _OPS if cmd.startswith(o, i)), None)
        if op == "&" and (buf.endswith((">", "<")) or cmd[i + 1:i + 2] == ">"):
            op = None                             # 2>&1 and &> are redirections
        if op and not (op in "{}" and not powershell):
            if has:
                yield "word", buf.rstrip("$")
            buf, has = "", False
            yield "op", op
            i += len(op)
            continue
        if c == "#" and not has:
            while i < n and cmd[i] != "\n":
                i += 1
            continue
        buf, has = buf + c, True
        i += 1
    if has:
        yield "word", buf


def commands(cmd, powershell=False, depth=0):
    """List of argv for every simple command, including the ones nested in other shells."""
    out, cur, nested, chain = [], Command(), [], []
    for kind, val in _tokens(_strip_heredocs(cmd), powershell):
        if kind == "word":
            cur.append(val)
        elif kind == "sub":
            nested.append(val)
        else:
            if cur:
                cur.feeds = tuple(chain)
                out.append(cur)
                chain.append(cur)
                cur = Command()
                if val not in "|{(":
                    chain = []
            elif val in (";", "&&", "||"):
                chain = []
    if cur:
        cur.feeds = tuple(chain)
        out.append(cur)
    result = []
    for argv in out:
        while argv and (re.match(r"^\w+=", argv[0]) or argv[0].lower() in _PREFIX):
            first = argv[0].lower()
            argv.xargs = argv.xargs or first == "xargs"
            del argv[0]
            while first in _PREFIX and argv and (argv[0].startswith("-") or argv[0].isdigit()):
                del argv[0]
        if not argv:
            continue
        name = program(argv)
        if name in _SHELLS and depth < 4:
            for k, a in enumerate(argv[1:], 1):
                if a.lower() in ("-c", "/c", "-command", "/k", "-lc", "-ic") and k + 1 < len(argv):
                    nested.append(" ".join(argv[k + 1:]))
                    break
        elif " " in argv[0] and depth < 4:
            nested.append(argv[0])                # eval "git push"
        result.append(argv)
    for s in nested:
        if depth < 4:
            result += commands(s, powershell, depth + 1)
    return result


def program(argv):
    if not argv:
        return ""
    name = argv[0].replace("\\", "/").rsplit("/", 1)[-1].lower()
    return re.sub(r"\.(exe|cmd|bat|ps1)$", "", name)
