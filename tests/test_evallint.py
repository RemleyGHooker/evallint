import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from evallint import lint, wilson_interval
from evallint.core import load_records, tally


def make_repo(tmp: Path, readme: str, files: dict[str, str] | None = None, git: bool = False) -> Path:
    (tmp / "README.md").write_text(readme, encoding="utf-8")
    for name, content in (files or {}).items():
        path = tmp / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    if git:
        subprocess.run(["git", "init", "-q", str(tmp)], check=True)
    return tmp


def samples(spec: dict[str, tuple[int, int, int]]) -> list[dict]:
    """spec[class] = (n, full hits, summarized hits)"""
    rows = []
    for cls, (n, full, summ) in spec.items():
        for i in range(n):
            rows.append({"intended_class": cls, "full": i < full, "summarized": i < summ})
    return rows


def codes(findings):
    return [f.code for f in findings]


class ReferenceTests(unittest.TestCase):
    def test_missing_and_present_files(self):
        with tempfile.TemporaryDirectory() as d:
            root = make_repo(
                Path(d),
                "Results are in `runs/agg.json` and `runs/real.json`.\n"
                "![fig](figs/missing.png)\n[paper](paper.pdf)\n[site](https://example.com/x.json)\n"
                "Writes `report.json` and `out/<name>.json`.\n"
                "```\ncat `runs/in_code_block.json`\n```\n",
                {"runs/real.json": "[]"},
            )
            found = [f for f in lint(root)[0] if f.code == "E101"]
            msgs = " ".join(f.message for f in found)
            self.assertEqual(len(found), 3)
            for expected in ("runs/agg.json", "figs/missing.png", "paper.pdf"):
                self.assertIn(expected, msgs)
            self.assertNotIn("real.json", msgs)
            self.assertNotIn("report.json", msgs)
            self.assertNotIn("in_code_block", msgs)

    def test_untracked_file(self):
        with tempfile.TemporaryDirectory() as d:
            root = make_repo(Path(d), "See `runs/a.json` and `runs/b.json`.\n",
                             {"runs/a.json": "[]", "runs/b.json": "[]"}, git=True)
            subprocess.run(["git", "-C", str(root), "add", "README.md", "runs/a.json"], check=True)
            found = [f for f in lint(root)[0] if f.code == "E102"]
            self.assertEqual(len(found), 1)
            self.assertIn("runs/b.json", found[0].message)

    def test_tex_includegraphics(self):
        with tempfile.TemporaryDirectory() as d:
            root = make_repo(Path(d), "ok\n", {"paper.tex": "\\includegraphics[width=1in]{figs/a.png}\n\\includegraphics{figs/b}\n",
                                                 "figs/b.pdf": "x"})
            found = [f for f in lint(root)[0] if f.code == "E101"]
            self.assertEqual(len(found), 1)
            self.assertIn("figs/a.png", found[0].message)


class ReportingTests(unittest.TestCase):
    def test_rates_without_counts(self):
        with tempfile.TemporaryDirectory() as d:
            root = make_repo(Path(d), "Detection drops from 100% to 17% under summarization.\n\n"
                                      "Detection was 5/6 (83%) at full context.\n\n"
                                      "We report 95% confidence intervals.\n\n"
                                      "This exciting result matters.\n")
            f = lint(root)[0]
            self.assertEqual(codes(f).count("W201"), 1)
            self.assertEqual(codes(f).count("W202"), 1)
            self.assertEqual(codes(f).count("I203"), 1)
            self.assertEqual([x.line for x in f if x.code == "W201"], [1])

    def test_ignore(self):
        with tempfile.TemporaryDirectory() as d:
            root = make_repo(Path(d), "An exciting 50% rate.\n")
            self.assertEqual(codes(lint(root, ignore=["I203", "W201"])[0]), [])


class SuppressionTests(unittest.TestCase):
    def test_line_directive_with_code(self):
        with tempfile.TemporaryDirectory() as d:
            root = make_repo(Path(d), "<!-- evallint: ignore W201 -->\nAn exciting 50% rate.\n\nAnother 40% rate.\n")
            f = lint(root)[0]
            self.assertEqual([(x.code, x.line) for x in f], [("W201", 4), ("I203", 1)])

    def test_line_directive_without_code_silences_all(self):
        with tempfile.TemporaryDirectory() as d:
            root = make_repo(Path(d), "An exciting 50% rate. <!-- evallint: ignore -->\n\nSee `runs/none.json`.\n")
            self.assertEqual(codes(lint(root)[0]), ["E101"])

    def test_directive_skips_blank_lines(self):
        with tempfile.TemporaryDirectory() as d:
            root = make_repo(Path(d), "<!-- evallint: ignore E101 -->\n\nSee `runs/none.json`.\n")
            self.assertEqual(codes(lint(root)[0]), [])

    def test_file_directive(self):
        with tempfile.TemporaryDirectory() as d:
            root = make_repo(Path(d), "<!-- evallint: ignore-file W201 I203 -->\nAn exciting 50% rate.\n\nSee `runs/none.json`.\n",
                             {"notes.md": "A 30% rate.\n"})
            f = lint(root)[0]
            self.assertEqual(sorted((x.code, x.file) for x in f), [("E101", "README.md"), ("W201", "notes.md")])

    def test_tex_comment_directive(self):
        with tempfile.TemporaryDirectory() as d:
            root = make_repo(Path(d), "ok\n", {"paper.tex": "% evallint: ignore E101\n\\includegraphics{figs/a.png}\n"})
            self.assertEqual(codes(lint(root)[0]), [])


class ResultsTests(unittest.TestCase):
    def test_wilson(self):
        lo, hi = wilson_interval(1, 6)
        self.assertAlmostEqual(lo, 0.0301, places=3)
        self.assertAlmostEqual(hi, 0.5635, places=3)

    def test_small_n_provenance_and_table_mismatch(self):
        with tempfile.TemporaryDirectory() as d:
            data = {"samples": samples({"buffer_overflow": (6, 6, 0), "sql_injection": (40, 40, 40)})}
            readme = ("| Class | Full | Summarized |\n|---|---|---|\n"
                      "| buffer_overflow | 1.00 | 0.17 |\n| sql_injection | 100% | 1.00 |\n")
            root = make_repo(Path(d), readme, {"runs/m.json": json.dumps(data)})
            findings, tallies = lint(root, results=["runs/m.json"], group_by="intended_class")
            self.assertEqual(tallies["runs/m.json"]["buffer_overflow"]["summarized"], [0, 6])
            small = [f for f in findings if f.code == "W301"]
            self.assertEqual(len(small), 1)
            self.assertIn("buffer_overflow", small[0].message)
            self.assertEqual(codes(findings).count("W302"), 2)
            bad = [f for f in findings if f.code == "E303"]
            self.assertEqual(len(bad), 1)
            self.assertIn("0.17", bad[0].message)
            self.assertEqual(bad[0].line, 3)

    def test_provenance_present_and_matching_table(self):
        with tempfile.TemporaryDirectory() as d:
            data = {"scanner_model": "some-model-1", "created": "2026-04-01",
                    "samples": samples({"a": (30, 30, 5)})}
            root = make_repo(Path(d), "| Class | Full | Summarized |\n|---|---|---|\n| a (n=30) | 1.00 | 0.17 |\n",
                             {"m.json": json.dumps(data)})
            findings, _ = lint(root, results=["m.json"], group_by="intended_class")
            self.assertEqual([c for c in codes(findings) if c != "W201"], [])

    def test_csv_and_jsonl(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)
            (p / "r.csv").write_text("cls,ok\na,true\na,false\nb,1\n", encoding="utf-8")
            (p / "r.jsonl").write_text('{"cls":"a","ok":true}\n{"cls":"a","ok":false}\n', encoding="utf-8")
            self.assertEqual(tally(load_records(p / "r.csv")[0], "cls", ["ok"])["a"]["ok"], [1, 2])
            self.assertEqual(tally(load_records(p / "r.jsonl")[0], "cls", None)["all"]["ok"], [1, 2])


class CliTests(unittest.TestCase):
    def test_exit_codes(self):
        with tempfile.TemporaryDirectory() as d:
            root = make_repo(Path(d), "See `runs/none.json`.\n")
            run = lambda *a: subprocess.run([sys.executable, "-m", "evallint.cli", str(root), *a], capture_output=True, text=True)
            r = run()
            self.assertEqual(r.returncode, 1)
            self.assertIn("E101", r.stdout)
            self.assertEqual(run("--ignore", "E101").returncode, 0)
            payload = json.loads(run("--format", "json").stdout)
            self.assertEqual(payload["findings"][0]["code"], "E101")


if __name__ == "__main__":
    unittest.main()
