"""Citations of a map, and parity between an old and a new system."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from helpers import KIT

ECHO = "import sys, json\nfor l in sys.stdin:\n    c = json.loads(l)\n    print(json.dumps(%s))\n"


class Folder(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.dir = Path(t.name)

    def run_(self, script, *args):
        r = subprocess.run([sys.executable, "-B", str(KIT / "scripts" / script), *map(str, args)], cwd=self.dir,
                           capture_output=True, text=True, encoding="utf-8")
        self.assertNotIn("Traceback", r.stderr)
        return r.returncode, r.stdout


class Citations(Folder):
    def page(self, text, *args):
        (self.dir / "a.sql").write_text("one\nSET @X = @A - @B;\nthree\ntwice\ntwice\n")
        (self.dir / "p.md").write_text(text, encoding="utf-8")
        return self.run_("check_citations.py", "p.md", *args)

    def test_true_citations_pass(self):
        code, out = self.page("- R1 `a.sql:2` `set @X = @A  - @B` and `a.sql:1-3`: `@B; three`\n- R2 `a.sql:3`\n")
        self.assertEqual((code, out.strip()), (0, "bare: 1, ok: 2"))

    def test_wrong_ones_fail(self):
        for text in ("`b.sql:1` `x`", "`a.sql:9` `one`", "`a.sql:2` `SET @X = @A + @B`", "`a.sql:1` `twice`", "`../a.sql:1`", "no citation"):
            with self.subTest(text):
                self.assertEqual(self.page(text)[0], 1)

    def test_moved_code_is_found_and_fixed(self):
        code, out = self.page("`a.sql:1` `SET @X = @A - @B`")
        self.assertEqual(code, 1)
        self.assertIn("now at line 2", out)
        self.assertEqual(self.page("R1 `a.sql:1` `SET @X = @A - @B` end", "--fix")[0], 0)
        self.assertEqual((self.dir / "p.md").read_text(), "R1 `a.sql:2` `SET @X = @A - @B` end")


class Parity(Folder):
    def setUp(self):
        super().setUp()
        self.cases({"id": "a", "why": "normal", "in": {"v": "1.50"}}, {"id": "b", "why": "limit", "in": {"v": "2"}})

    def cases(self, *rows):
        (self.dir / "cases.jsonl").write_text("\n".join(map(json.dumps, rows)) + "\n")

    def side(self, what, expr):
        (self.dir / "side.py").write_text(ECHO % expr)
        return self.run_("parity.py", what, ".", "--", sys.executable, "side.py")

    def test_equal_and_different(self):
        same = '{"id": c["id"], "out": {"v": c["in"]["v"]}}'
        self.assertEqual(self.side("old", same)[0], 0)
        code, out = self.side("compare", same)
        self.assertEqual(code, 1)                           # equal, and never seen catching an error: not a proof yet
        self.assertIn("NOT A PROOF YET", out)
        code, out = self.side("compare", '{"id": c["id"], "out": {"v": "1.51" if c["id"] == "a" else "2"}}')
        self.assertEqual(code, 1)
        self.assertIn("a | v | old 1.50 | new 1.51 | normal", out)
        self.assertIn("1.51", json.loads((self.dir / "caught.json").read_text())["first"])
        self.assertEqual(self.side("compare", '{"id": c["id"], "out": {"v": c["in"]["v"].rstrip("0")}}')[0], 0)     # 1.5 is 1.50
        self.assertEqual(self.side("compare", '{"id": c["id"], "out": {"v": c["in"]["v"], "more": None}}')[0], 1)
        self.assertEqual(self.side("compare", '{"id": c["id"], "error": "ValueError"}')[0], 1)

    def test_an_accepted_difference_holds_for_those_values_only(self):
        self.side("old", '{"id": c["id"], "out": {"v": c["in"]["v"]}}')
        new = lambda v: self.side("compare", '{"id": c["id"], "out": {"v": "%s" if c["id"] == "a" else "2"}}' % v)
        entry = {"id": "a", "field": "v", "old": "1.50", "new": "1.49", "why": "agreed rule"}
        (self.dir / "accepted.json").write_text(json.dumps([entry]))
        self.assertIn("who", new("1.49")[1])
        (self.dir / "accepted.json").write_text(json.dumps([dict(entry, who="the owner of the rule")]))
        self.assertEqual(new("1.49")[0], 0)
        self.assertEqual(new("1.48")[0], 1)
        self.assertIn("no longer happens", new("1.50")[1])

    def test_never_passes_by_accident(self):
        ok = '{"id": c["id"], "out": {"v": "1"}}'
        self.assertIn("missing", self.side("compare", ok)[1])
        self.assertIn("weak: 'v'", self.side("old", ok)[1])
        self.assertIn("no answer", self.side("compare", '{"id": "a", "out": {"v": "1"}} if c["id"] == "a" else {"id": "z", "out": {}}')[1])
        self.assertIn("failed with code", self.side("compare", "sys.exit(3)")[1])
        self.assertIn("appears twice", self.side("compare", '{"id": "a", "out": {"v": "1"}}')[1])
        self.assertEqual(self.side("compare", '{"id": c["id"], "out": {"v": None}}')[0], 1)
        self.cases({"id": "a", "in": {"v": "9"}})
        code, out = self.side("compare", ok)
        self.assertEqual(code, 1)
        self.assertIn("Record it again", out)

    def test_a_spreadsheet_gives_the_same_cases(self):
        (self.dir / "cases.jsonl").unlink()
        both = '{"id": c["id"], "out": c["in"]}'
        (self.dir / "cases.csv").write_text('\ufeffid;why;v;paid;note\r\na;normal;1.50;["2", "3"];\r\n', encoding="utf-8")      # as a spreadsheet saves it here
        (self.dir / "caught.json").write_text("{}")
        self.assertEqual(self.side("old", both)[0], 0)
        self.assertEqual(json.loads((self.dir / "old.jsonl").read_text().splitlines()[1])["out"], {"v": "1.50", "paid": ["2", "3"], "note": None})
        self.assertEqual(self.side("compare", both)[0], 0)
        (self.dir / "cases.csv").write_text("id,v\na,1\n")
        self.assertIn("columns id and why", self.side("compare", both)[1])

    def test_old_code_that_changed_is_recorded_again(self):
        (self.dir / "side.py").write_text(ECHO % '{"id": c["id"], "out": c["in"]}')
        (self.dir / "rule.sql").write_text("a\n")
        run = lambda *a: self.run_("parity.py", *a, "--", sys.executable, "side.py")
        (self.dir / "caught.json").write_text("{}")
        self.assertEqual(run("old", ".", "--source", "rule.sql")[0], 0)
        self.assertEqual(run("compare", ".")[0], 0)
        (self.dir / "rule.sql").write_text("b\n")
        self.assertIn("old code changed", run("compare", ".")[1])
        (self.dir / "rule.sql").unlink()                            # in the pipeline the old code is not there
        self.assertEqual(run("compare", ".")[0], 0)


if __name__ == "__main__":
    unittest.main()
