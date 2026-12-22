"""Run the person's formatter on a file that was just edited, and hand its errors back."""
import os
import shlex
import shutil
import subprocess

from common import load_config, matches, relative, repo_root, resolve


def after_edit(data):
    if data.get("tool_name") not in ("Edit", "Write"):
        return ""
    cwd = data.get("cwd") or "."
    root = repo_root(cwd)
    rules = load_config(root)["format"]
    full = resolve((data.get("tool_input") or {}).get("file_path") or "", cwd)
    rel = relative(full, root)
    if not rules or os.path.isabs(rel) or not os.path.isfile(full):
        return ""
    for rule in rules:
        pattern, _, command = rule.partition(":")
        if not matches(rel, [pattern.strip()]):
            continue
        argv = [full if a == "{file}" else a for a in shlex.split(command)]
        exe = shutil.which(argv[0])
        if not exe:
            return "The formatter '%s' is not installed. Tell the user once." % argv[0]
        try:
            r = subprocess.run([exe, *argv[1:]], cwd=root, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=30)
        except subprocess.TimeoutExpired:
            return "The formatter took over 30 seconds on %s and was stopped." % rel
        if r.returncode:
            return "The formatter refused %s. Fix it:\n%s" % (rel, r.stdout.decode("utf-8", "replace")[-1500:])
        return ""
    return ""
