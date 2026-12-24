"""What a secret or a personal identifier looks like. Used to scan and to redact."""
import re

# (kind, regex). The group named "v" is the value to hide.
_P = [
    ("private-key", r"(?P<v>-----BEGIN (?:[A-Z]+ )?PRIVATE KEY-----[\s\S]*?(?:-----END (?:[A-Z]+ )?PRIVATE KEY-----|\Z))"),
    ("connection-password", r"(?i)(?:data source|server|host|user id|uid|database|initial catalog)\s*=[^\r\n]{0,400}?;\s*(?:password|pwd)\s*=\s*(?P<v>[^;\"'<>\r\n]{3,})"),
    ("connection-password", r"(?i)(?:password|pwd)\s*=\s*(?P<v>[^;\"'<>\s]{3,})\s*;[^\r\n]{0,200}?(?:data source|server|user id|uid|database|initial catalog)\s*="),
    ("url-password", r"(?i)\b[a-z][a-z0-9+.-]{2,20}://[^\s:/@\"']{1,80}:(?P<v>[^\s@/\"'{}$<>]{3,})@"),
    ("literal-secret", r"(?i)(?:password|passwd|pwd|secret|api[_-]?key|access[_-]?key|client[_-]?secret|auth[_-]?token)[\w-]{0,20}[\"']?\s*[:=]\s*[\"'](?P<v>[^\"'\s<>{}$]{8,})[\"']"),
    ("config-secret", r"(?i)<add\s+key=\"[^\"]*(?:password|pwd|secret|apikey|api_key|token|accesskey)[^\"]*\"\s+value=\"(?P<v>[^\"{}$]{6,})\""),
    ("azure-key", r"(?i)(?:AccountKey|SharedAccessKey)\s*=\s*(?P<v>[A-Za-z0-9+/]{30,}={0,2})"),
    ("azure-sas", r"(?i)[?&]sig=(?P<v>[A-Za-z0-9%+/=]{20,})"),
    ("aws-key", r"\b(?P<v>(?:AKIA|ASIA)[0-9A-Z]{16})\b"),
    ("github-token", r"\b(?P<v>gh[pousr]_[A-Za-z0-9]{30,})\b"),
    ("databricks-token", r"\b(?P<v>dapi[0-9a-f]{32}(?:-\d)?)\b"),
    ("api-token", r"\b(?P<v>(?:sk|rk|pk)[-_](?:live|test|ant|proj)[-_][A-Za-z0-9_-]{16,})"),
    ("slack-token", r"\b(?P<v>xox[abprs]-[A-Za-z0-9-]{10,})"),
    ("jwt", r"\b(?P<v>eyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,})"),
]
_D = [
    ("ssn", r"(?<![\d-])(?P<v>(?!000|666|9\d\d)\d{3}-(?!00)\d{2}-(?!0000)\d{4})(?![\d-])"),
]
# Hidden in what a tool prints, not searched for in files: as a file scan it would stop on every order number.
_O = [
    ("ein", r"(?<![\d-])(?P<v>\d{2}-\d{7})(?![\d-])"),
]
SECRETS = [(k, re.compile(p)) for k, p in _P]
PERSONAL = [(k, re.compile(p)) for k, p in _D]
OUTPUT = [(k, re.compile(p)) for k, p in _O]
PLACEHOLDER = re.compile(r"(?i)^(?:x{3,}|\*{3,}|\.{3,}|changeme|change_me|placeholder|your[_-].*|example.*|redacted.*|\[redacted.*|#\{.*|%\w+%)$")


def find(text, rules=None):
    """Yield (kind, start, end) of each value, skipping obvious placeholders."""
    for kind, rx in rules or SECRETS + PERSONAL:
        for m in rx.finditer(text):
            if not PLACEHOLDER.match(m.group("v").strip()):
                yield kind, m.start("v"), m.end("v")


def own(cfg):
    """The patterns this repository adds (`personal_patterns`): account numbers, internal ids. A broken one raises."""
    return [("personal", re.compile(p if "(?P<v>" in p else "(?P<v>%s)" % p)) for p in (cfg or {}).get("personal_patterns") or []]


def redact(text, cfg=None):
    """Return (clean text, kinds found)."""
    spans = sorted(find(text, SECRETS + PERSONAL + OUTPUT + own(cfg)), key=lambda s: (s[1], -s[2]))
    out, pos, kinds = [], 0, []
    for kind, a, b in spans:
        if a < pos:
            continue
        out += [text[pos:a], "[REDACTED:%s]" % kind]
        pos = b
        kinds.append(kind)
    return "".join(out) + text[pos:], kinds
