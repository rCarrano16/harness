import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

KIT = Path(__file__).parent.parent
sys.path[:0] = [str(KIT / "hooks"), str(KIT / "hooks" / "lib"), str(KIT / "scripts")]
sys.dont_write_bytecode = True

# Assembled at run time, so this file itself never looks like it holds a secret.
FAKE = {
    "conn": "Data Source=db1;Initial Catalog=Loans;User ID=app;Pass" + "word=Sup3r-Fake-Pw!;",
    "aws": "AKIA" + "ABCDEFGHIJKLMNOP",
    "gh": "ghp_" + "a1B2" * 9,
    "ssn": "123-45" + "-6789",
}


def sh(cwd, *args):
    r = subprocess.run(args, cwd=cwd, capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0, (args, r.stderr)
    return r.stdout


def hook(script, data):
    """Run a hook the way Claude Code does: JSON in, exit code and JSON out."""
    r = subprocess.run([sys.executable, str(KIT / "hooks" / script)], input=json.dumps(data).encode(),
                       capture_output=True)
    return r.returncode, json.loads(r.stdout) if r.stdout else None, r.stderr.decode()


def _writable(func, path, _):
    os.chmod(path, stat.S_IWRITE)
    func(path)


class Repo(unittest.TestCase):
    """A disposable git repository on a feature branch."""
    files = {
        "README.md": "read Web.config first",
        "src/Web/Web.config": FAKE["conn"],
        "src/Web/packages.config": "<packages/>",
        "src/app.py": "x = 1\n",
        "tests/test_app.py": "def test(): pass\n",
        "docs/design.md": "# design\n",
        "data/customers.csv": "name\nInvented\n",
        ".env": "A=1",
        ".env.example": "A=",
    }
    config = {"deny_paths": ["src/Web/Web.config", "data/customers.csv"], "production_markers": ["db-prod.corp.example"]}

    def setUp(self):
        self.dir = Path(os.path.realpath(tempfile.mkdtemp(prefix="harness-")))
        self.addCleanup(shutil.rmtree, self.dir, onerror=_writable)
        self.root = self.dir / "repo"
        before = os.environ.get("HARNESS_RECORDS")       # nothing a test writes may land in the person's own folder
        os.environ["HARNESS_RECORDS"] = str(self.dir / "records")
        self.addCleanup(lambda: os.environ.pop("HARNESS_RECORDS", None) if before is None else os.environ.__setitem__("HARNESS_RECORDS", before))
        for name, text in self.files.items():
            f = self.root / name
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(text, encoding="utf-8")
        for c in (["init", "-q", "-b", "main"], ["config", "user.name", "t"], ["config", "user.email", "t@example.com"],
                  ["config", "core.autocrlf", "false"], ["add", "-f", "."], ["commit", "-qm", "start"], ["switch", "-qc", "feature/x"]):
            sh(self.root, "git", *c)
        if self.config:
            (self.root / ".claude").mkdir(exist_ok=True)
            (self.root / ".claude/harness.json").write_text(json.dumps(self.config), encoding="utf-8")

    def ask(self, tool, agent=None, cwd=None, **ti):
        import pre_tool
        d = {"tool_name": tool, "tool_input": ti, "cwd": str(cwd or self.root)}
        if agent:
            d.update(agent_id="a1", agent_type="harness:" + agent)
        r = pre_tool.decide(d)
        return r[0] if r else "pass"
