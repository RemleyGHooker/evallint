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


class SamplesNeededTests(unittest.TestCase):
    def test_counts_per_group_and_cli_output(self):
        from evallint import samples_needed

        with tempfile.TemporaryDirectory() as d:
            data = {"model": "m-1", "date": "2026-01-01",
                    "samples": samples({"buffer_overflow": (6, 6, 0), "race": (29, 29, 29), "sql_injection": (40, 40, 40)})}
            root = make_repo(Path(d), "x\n", {"runs/m.json": json.dumps(data)})
            _, tallies = lint(root, results=["runs/m.json"], group_by="intended_class")
            needed = samples_needed(tallies, 30)
            self.assertEqual(needed, {"runs/m.json": {
                "groups": {"buffer_overflow": {"n": 6, "needed": 24}, "race": {"n": 29, "needed": 1}},
                "total_needed": 25}})
            self.assertEqual(samples_needed(tallies, 5), {})
            _, pooled = lint(root, results=["runs/m.json"])  # no grouping: the pooled row is the group
            self.assertEqual(samples_needed(pooled, 100)["runs/m.json"]["groups"], {"all": {"n": 75, "needed": 25}})
            base = [sys.executable, "-m", "evallint.cli", str(root), "--results", "runs/m.json", "--group-by", "intended_class"]
            text = subprocess.run(base, capture_output=True, text=True).stdout
            self.assertIn("To reach n = 30 in every group of runs/m.json: 25 more sample(s)", text)
            self.assertIn("  buffer_overflow: has 6, needs 24 more", text)
            payload = json.loads(subprocess.run(base + ["--format", "json"], capture_output=True, text=True).stdout)
            self.assertEqual(payload["samples_needed"]["runs/m.json"]["total_needed"], 25)
            gh = subprocess.run(base + ["--format", "github"], capture_output=True, text=True).stdout
            self.assertNotIn("To reach", gh)


class SettingLabelTests(unittest.TestCase):
    def test_setting_labels_are_not_rates(self):
        with tempfile.TemporaryDirectory() as d:
            root = make_repo(Path(d), "| category | none | head@0.75 | head@0.25 |\n|---|---|---|---|\n\nRun with keep=0.25 for a harder test.\n")
            self.assertNotIn("W201", codes(lint(root)[0]))
        with tempfile.TemporaryDirectory() as d:
            root = make_repo(Path(d), "Detection fell to 0.25 under compression.\n")
            self.assertIn("W201", codes(lint(root)[0]))  # a bare rate is still flagged


class ThresholdTests(unittest.TestCase):
    def test_significance_threshold_is_not_a_rate(self):
        with tempfile.TemporaryDirectory() as d:
            root = make_repo(Path(d), "A small p-value says the rate differs. The test needs six changes to pass the usual 0.05 line.\n")
            self.assertNotIn("W201", codes(lint(root)[0]))
        with tempfile.TemporaryDirectory() as d:  # a real rate beside a p-value is still flagged
            root = make_repo(Path(d), "The detection rate was 0.42, with a p-value below 0.05.\n")
            found = [f for f in lint(root)[0] if f.code == "W201"]
            self.assertEqual(len(found), 1)
            self.assertIn("1 rate(s)", found[0].message)
        with tempfile.TemporaryDirectory() as d:  # 0.05 as a rate, with no talk of p-values, is still flagged
            root = make_repo(Path(d), "The failure rate was 0.05.\n")
            self.assertIn("W201", codes(lint(root)[0]))


class StatedNTests(unittest.TestCase):
    def run_with(self, readme: str):
        with tempfile.TemporaryDirectory() as d:
            data = {"model": "m-1", "date": "2026-01-01",
                    "samples": samples({"buffer_overflow": (6, 6, 0), "sql_injection": (40, 40, 40)})}
            root = make_repo(Path(d), readme, {"runs/m.json": json.dumps(data), "runs/other.json": json.dumps(data)})
            return [f for f in lint(root, results=["runs/m.json"], group_by="intended_class")[0] if f.code == "E306"]

    def test_wrong_total_is_flagged(self):
        found = self.run_with("Results (N=50) are in `runs/m.json`.\n")
        self.assertEqual(len(found), 1)
        self.assertIn("50", found[0].message)
        self.assertIn("46 scored", found[0].message)
        self.assertEqual(len(self.run_with("We scored 50 samples; see `runs/m.json`.\n")), 1)

    def test_right_total_group_size_and_unrelated_lines_pass(self):
        self.assertEqual(self.run_with("Results (N = 46) are in `runs/m.json`.\n"), [])
        self.assertEqual(self.run_with("`runs/m.json` has n=6 for buffer overflows.\n"), [])
        self.assertEqual(self.run_with("N=50 in the pilot.\n\nFile: `runs/m.json`.\n"), [])
        self.assertEqual(self.run_with("Compare `runs/m.json` (N=50) with `runs/other.json`.\n"), [])

    def test_file_not_passed_with_results_is_not_checked(self):
        # runs/other.json is committed but was not passed with --results, so its size is unknown to E306
        self.assertEqual(self.run_with("Results (N=50) are in `runs/other.json`.\n"), [])


class TexRefTests(unittest.TestCase):
    TEX = r"""
\begin{table}\caption{A}\label{tab:used}\end{table}
\begin{figure}\caption{B}\label{orphan}\end{figure}
\begin{lstlisting}[caption={Prompt, with {braces}},label={lst:prompt}]
\end{lstlisting}
\section{Intro}\label{sec:intro}
See Table~\ref{tab:used}, Listing~\autoref{lst:prompt} and \cref{sec:intro,fig:gone}.
Again \ref{fig:gone}. % \ref{commented:out}
Cost rose 5\% \ref{sec:other}.
"""

    def test_undefined_and_unreferenced(self):
        with tempfile.TemporaryDirectory() as d:
            root = make_repo(Path(d), "x\n", {"paper.tex": self.TEX, "appendix.tex": "\\section{More}\\label{sec:other}\n"})
            findings = lint(root)[0]
            undefined = [f for f in findings if f.code == "E103"]
            self.assertEqual(len(undefined), 1)  # fig:gone once, not twice; commented ref ignored
            self.assertIn("fig:gone", undefined[0].message)
            self.assertEqual(undefined[0].line, 7)
            orphans = [f for f in findings if f.code == "I104"]
            self.assertEqual(len(orphans), 1)  # sections are not expected to be referenced
            self.assertIn("`orphan`", orphans[0].message)

    def test_no_tex_no_findings(self):
        with tempfile.TemporaryDirectory() as d:
            root = make_repo(Path(d), "Markdown mentioning \\ref{nothing}.\n")
            self.assertFalse({"E103", "I104"} & set(codes(lint(root)[0])))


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


try:
    import inspect_ai  # noqa: F401
    HAVE_INSPECT = True
except ImportError:
    HAVE_INSPECT = False


def write_inspect_log(log_dir: Path, spec: dict[str, tuple[int, int]]) -> None:
    """spec[class] = (n, correct). Runs a real Inspect eval against the built-in fake model."""
    from inspect_ai import Task, eval as inspect_eval
    from inspect_ai.dataset import Sample
    from inspect_ai.model import ModelOutput, get_model
    from inspect_ai.scorer import match
    from inspect_ai.solver import generate

    data, outputs = [], []
    for cls, (n, correct) in spec.items():
        for i in range(n):
            data.append(Sample(input="Say yes.", target="yes", metadata={"cls": cls, "hard": i % 2 == 0}))
            outputs.append(ModelOutput.from_content("mockllm/model", "yes" if i < correct else "no"))
    model = get_model("mockllm/model", custom_outputs=outputs)
    inspect_eval(Task(dataset=data, solver=generate(), scorer=match()), model=model,
                 log_dir=str(log_dir), display="none", max_connections=1)


@unittest.skipUnless(HAVE_INSPECT, "inspect-ai not installed")
class InspectLogTests(unittest.TestCase):
    def test_counts_small_n_and_table_check(self):
        with tempfile.TemporaryDirectory() as d:
            root = make_repo(Path(d), "| class | match |\n|---|---|\n| big | 75% |\n| small | 90% |\n")
            write_inspect_log(root / "logs", {"big": (40, 30), "small": (5, 1)})
            findings, tallies = lint(root, inspect_logs="logs", group_by="cls")
            (counts,) = tallies.values()
            self.assertEqual(counts["big"], {"score:match": [30, 40]})
            self.assertEqual(counts["small"], {"score:match": [1, 5]})
            self.assertEqual(counts["all"], {"score:match": [31, 45]})
            small = [f for f in findings if f.code == "W301"]
            self.assertEqual(len(small), 1)
            self.assertIn("`small`", small[0].message)
            bad = [f for f in findings if f.code == "E303"]
            self.assertEqual(len(bad), 1)
            self.assertIn("90%", bad[0].message)
            self.assertNotIn("W302", codes(findings))  # Inspect logs record model and date

    def test_outcome_by_scorer_name_and_empty_dir(self):
        with tempfile.TemporaryDirectory() as d:
            root = make_repo(Path(d), "Nothing to see.\n")
            write_inspect_log(root / "logs", {"a": (30, 30)})
            _, tallies = lint(root, inspect_logs="logs", group_by="cls", outcomes=["match"])
            (counts,) = tallies.values()
            self.assertEqual(counts["a"], {"score:match": [30, 30]})
            (root / "empty").mkdir()
            findings, _ = lint(root, inspect_logs="empty")
            self.assertIn("E300", codes(findings))


    def test_unfinished_log_is_flagged_and_finished_log_is_not(self):
        """W305: a log whose status is not `success`."""
        from inspect_ai import Task, eval as inspect_eval
        from inspect_ai.dataset import Sample
        from inspect_ai.scorer import match
        from inspect_ai.solver import generate, solver

        @solver
        def breaks_on_second():
            async def solve(state, generate_fn):
                if state.sample_id == 2:
                    raise RuntimeError("simulated crash")
                return await generate_fn(state)
            return solve

        with tempfile.TemporaryDirectory() as d:
            root = make_repo(Path(d), "Nothing to see.\n")
            write_inspect_log(root / "good", {"a": (30, 30)})
            self.assertNotIn("W305", codes(lint(root, inspect_logs="good", group_by="cls")[0]))
            data = [Sample(input="Say yes.", target="yes", id=i, metadata={"cls": "a"}) for i in (1, 2, 3)]
            logs = inspect_eval(Task(dataset=data, solver=breaks_on_second(), scorer=match()), model="mockllm/model",
                                log_dir=str(root / "bad"), display="none", max_connections=1)
            self.assertNotEqual(logs[0].status, "success")
            found = [f for f in lint(root, inspect_logs="bad", group_by="cls")[0] if f.code == "W305"]
            self.assertEqual(len(found), 1)
            self.assertIn(f"`{logs[0].status}`", found[0].message)
            self.assertEqual(found[0].severity, "warning")


class UnreadableResultsTests(unittest.TestCase):
    """E300 for results files: each of the three ways a file can be unusable, and a usable file that is left alone."""

    def e300(self, content: str) -> list[str]:
        with tempfile.TemporaryDirectory() as d:
            root = make_repo(Path(d), "Nothing to see.\n", {"runs/m.json": content})
            return [f.message for f in lint(root, results=["runs/m.json"])[0] if f.code == "E300"]

    def test_three_unusable_files_and_one_good_one(self):
        (msg,) = self.e300("{not json")
        self.assertIn("could not read results", msg)
        (msg,) = self.e300('{"note": "no samples here"}')
        self.assertIn("no sample records found", msg)
        for key in ("samples", "records", "results", "rows", "data"):  # the message names every key load_records accepts
            self.assertIn(f"`{key}`", msg)
        (msg,) = self.e300('[{"cls": "a", "answer": "four"}]')
        self.assertIn("no boolean outcome columns found", msg)
        self.assertEqual(self.e300('[{"cls": "a", "ok": true}]'), [])

    def test_missing_file(self):
        with tempfile.TemporaryDirectory() as d:
            root = make_repo(Path(d), "Nothing to see.\n")
            found = [f for f in lint(root, results=["runs/absent.json"])[0] if f.code == "E300"]
            self.assertEqual(len(found), 1)

    def test_every_documented_list_key_is_read(self):
        for key in ("samples", "records", "results", "rows", "data"):
            with tempfile.TemporaryDirectory() as d:
                p = Path(d) / "m.json"
                p.write_text(json.dumps({key: [{"ok": True}], "model": "m"}), encoding="utf-8")
                records, meta = load_records(p)
                self.assertEqual(records, [{"ok": True}], key)
                self.assertEqual(meta, {"model": "m"}, key)


class ComparisonTests(unittest.TestCase):
    def test_w202_needs_two_rates_a_comparison_word_and_no_uncertainty(self):
        def w202(text):
            with tempfile.TemporaryDirectory() as d:
                return codes(lint(make_repo(Path(d), text))[0]).count("W202")
        self.assertEqual(w202("Detection drops from 5/6 (83%) to 1/6 (17%).\n"), 1)
        self.assertEqual(w202("Detection drops from 5/6 (83%) to 1/6 (17%); the 95% Wilson intervals do not overlap.\n"), 0)
        self.assertEqual(w202("Detection was 5/6 (83%) at full context and 1/6 (17%) summarized.\n"), 0)  # no comparison word
        self.assertEqual(w202("Detection drops to 1/6 (17%).\n"), 0)  # one rate


class MissingInspectTests(unittest.TestCase):
    def test_clear_message_when_inspect_is_missing(self):
        from unittest import mock
        from evallint.core import InspectNotInstalled, load_inspect_logs
        with mock.patch.dict(sys.modules, {"inspect_ai.log": None}):
            with self.assertRaises(InspectNotInstalled) as ctx:
                load_inspect_logs(Path("."))
        self.assertIn("evallint[inspect]", str(ctx.exception))


class SelfCheckTests(unittest.TestCase):
    """The tool should pass its own checks, and its README should describe every check it has."""

    REPO = Path(__file__).resolve().parent.parent

    def test_readme_documents_every_code_in_order(self):
        import re
        source = (self.REPO / "src" / "evallint" / "core.py").read_text(encoding="utf-8")
        in_code = set(re.findall(r'Finding\(\s*"([EWI]\d{3})"', source))
        table = re.findall(r"^\| ([EWI]\d{3}) \|", (self.REPO / "README.md").read_text(encoding="utf-8"), flags=re.M)
        self.assertEqual(set(table), in_code)
        self.assertEqual(len(table), len(set(table)))
        self.assertEqual(table, sorted(table, key=lambda c: ("EWI".index(c[0]), c[1:])))

    def test_readme_actions_example_matches_the_ci_job(self):
        """Docs, Dec 29: the README says CI runs its GitHub Actions example as written. The
        example's steps (run lines and python-version) must be the readme-example job's, the
        pip line apart: CI installs the pushed commit instead of main."""
        import re
        readme = (self.REPO / "README.md").read_text(encoding="utf-8")
        section = readme.split("## In GitHub Actions", 1)[1]
        example = re.search(r"```yaml\n(.*?)```", section, re.S).group(1)
        workflow = (self.REPO / ".github" / "workflows" / "tests.yml").read_text(encoding="utf-8")
        job = re.search(r"^  readme-example:\n(.*?)(?=^  \S|\Z)", workflow, re.S | re.M).group(1)
        job_steps = job.split("- name:", 1)[0]  # the steps before the annotation check

        def steps(text):
            runs = [r.strip() for r in re.findall(r"- run: (.+)", text)]
            py = re.findall(r'python-version: "([^"]+)"', text)
            uses = re.findall(r"- uses: (\S+)", text)
            return runs, py, uses

        ex_runs, ex_py, ex_uses = steps(example)
        ci_runs, ci_py, ci_uses = steps(job_steps)
        self.assertEqual(ex_py, ci_py)
        self.assertEqual(ex_uses, ci_uses)
        self.assertEqual(len(ex_runs), len(ci_runs))
        self.assertTrue(ex_runs[0].startswith("pip install git+https://github.com/RemleyGHooker/evallint"))
        self.assertTrue(ci_runs[0].startswith('pip install "git+https://github.com/${{ github.repository }}'))
        self.assertEqual(ex_runs[1:], ci_runs[1:])

    def test_readme_severity_matches_the_code(self):
        """Docs, Dec 27: each table row's severity is the one core.py gives that code, and there are 15 rows."""
        import re
        source = (self.REPO / "src" / "evallint" / "core.py").read_text(encoding="utf-8")
        in_code = set(re.findall(r'Finding\(\s*"([EWI]\d{3})",\s*"([a-z]+)"', source))
        rows = set(re.findall(r"^\| ([EWI]\d{3}) \| ([a-z]+) \|", (self.REPO / "README.md").read_text(encoding="utf-8"), flags=re.M))
        self.assertEqual(rows, in_code)
        self.assertEqual(len(rows), 15)

    def test_readme_options_table_lists_every_option_in_help(self):
        import re
        r = subprocess.run([sys.executable, "-m", "evallint.cli", "--help"], capture_output=True, text=True,
                           env={**__import__("os").environ, "PYTHONPATH": str(self.REPO / "src")})
        self.assertEqual(r.returncode, 0)
        in_help = set(re.findall(r"(--[a-z][a-z-]+)", r.stdout)) - {"--help"}
        readme = (self.REPO / "README.md").read_text(encoding="utf-8")
        rows = re.findall(r"^\| `([^`]+)` \|", readme, flags=re.M)
        in_table = {row.split()[0] for row in rows}
        self.assertTrue(in_help, "no options parsed from --help")
        self.assertEqual(in_help - in_table, set())
        self.assertIn("root", in_table)

    def test_own_repository_is_clean(self):
        findings, _ = lint(self.REPO)
        self.assertEqual([f.format() for f in findings], [])


class VersionNumberTests(unittest.TestCase):
    def test_a_version_number_is_not_a_rate(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "CHANGELOG.md").write_text("# Changelog\n\n## 0.10.0 (2026-12-10)\n- Something new in 0.10.0 and 1.00.1.\n", encoding="utf-8")
            self.assertEqual([f.code for f in lint(root)[0]], [])
            (root / "README.md").write_text("Accuracy fell to 0.10. Then 1.00.\n", encoding="utf-8")  # a rate ending a sentence still counts
            self.assertEqual([f.code for f in lint(root)[0]], ["W201"])


class DeterminismTests(unittest.TestCase):
    def notes(self, text: str, name: str = "README.md") -> list[tuple[str, int]]:
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / name).write_text(text, encoding="utf-8")
            return [(f.code, f.line) for f in lint(root)[0] if f.code == "I204"]

    def test_flags_claims_with_nothing_behind_them(self):
        self.assertEqual(self.notes("Intro.\n\nAll experiments are run with deterministic run manifests.\n"), [("I204", 3)])
        self.assertEqual(self.notes("Every run uses a fixed seed.\n"), [("I204", 1)])
        self.assertEqual(self.notes("Results are exactly reproducible.\n"), [("I204", 1)])
        self.assertEqual(self.notes("The evaluation is seeded, so the outputs are deterministic.\n"), [("I204", 1)])  # once per paragraph
        self.assertEqual(self.notes("Outputs are bit-for-bit identical.\n", "paper.tex"), [("I204", 1)])

    def test_leaves_honest_and_unrelated_sentences_alone(self):
        for text in (
            "To reproduce the table, run `make results`.\n",                 # how to rerun is fine
            "The pipeline is reproducible from the committed logs.\n",
            "Three deterministic compression modes need no extra model calls.\n",  # a function, not a run
            "The template summary is prefixed with deterministic function-name context.\n",
            "Runs are not deterministic: the API samples at its default temperature.\n",
            "Generation is non-deterministic, so each run differs.\n",
            "```\nresults are deterministic\n```\n",                       # code block
        ):
            self.assertEqual(self.notes(text), [], text)

    def test_evidence_anywhere_in_the_file_clears_it(self):
        claim = "All runs are deterministic.\n\n"
        for evidence in ("We set temperature to 0 for every call.", "Sampling uses temperature=0.", "Each run uses seed 42.",
                         "Pass `--seed 7` to repeat a run.", "Responses are cached on disk and replayed.",
                         "Tests use a scripted stand-in, so no model is called."):
            self.assertEqual(self.notes(claim + evidence + "\n"), [], evidence)
        # a temperature that is not zero is not evidence
        self.assertEqual(self.notes(claim + "We sample at temperature 0.7.\n"), [("I204", 1)])

    def test_inline_ignore_works(self):
        self.assertEqual(self.notes("All runs are deterministic. <!-- evallint: ignore I204 -->\n"), [])

    def test_before_column_of_a_table_is_skipped(self):
        table = ("| Area | {h} | After |\n|---|---|---|\n"
                 "| Seed | Described as making runs deterministic | {after} |\n")
        for header in ("Before", "Old", "was"):
            self.assertEqual(self.notes(table.format(h=header, after="Recorded, with no effect")), [], header)
        # the same words in the After column still count
        self.assertEqual(self.notes(table.format(h="Before", after="All runs are deterministic")), [("I204", 1)])
        # prose elsewhere in the file still counts
        self.assertEqual(self.notes(table.format(h="Before", after="Recorded") + "\nAll runs are deterministic.\n"),
                         [("I204", 5)])
        # an escaped pipe inside an earlier cell does not shift the columns
        self.assertEqual(self.notes("| Command | Before | After |\n|---|---|---|\n"
                                    "| `a \\| b` | Described as making runs deterministic | Recorded |\n"), [])
        # a table with no such header is read as before
        self.assertEqual(self.notes(table.format(h="Then", after="Recorded")), [("I204", 1)])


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

    def test_github_annotations(self):
        from evallint import Finding
        from evallint.cli import github_annotation

        self.assertEqual(
            github_annotation(Finding("W201", "warning", "docs/a,b.md", 7, "rate 50% here:\nwrite k/n")),
            "::warning file=docs/a%2Cb.md,line=7,title=evallint W201::rate 50%25 here:%0Awrite k/n",
        )
        self.assertEqual(
            github_annotation(Finding("I304", "info", "logs/x.eval", 0, "2 left out")),
            "::notice file=logs/x.eval,title=evallint I304::2 left out",
        )
        with tempfile.TemporaryDirectory() as d:
            root = make_repo(Path(d), "See `runs/none.json`.\n")
            r = subprocess.run([sys.executable, "-m", "evallint.cli", str(root), "--format", "github"],
                               capture_output=True, text=True)
            self.assertEqual(r.returncode, 1)
            self.assertTrue(r.stdout.startswith("::error file=README.md,line=1,title=evallint E101::references `runs/none.json`"))



class ReadmeMatchesToolTests(unittest.TestCase):
    """0.8.3: things the README says about the output, pinned so they cannot drift."""

    def _run(self, root, *args):
        return subprocess.run([sys.executable, "-m", "evallint.cli", str(root), *args], capture_output=True, text=True)

    def test_no_empty_counts_heading_for_a_file_with_nothing_to_count(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "nobool.json").write_text(json.dumps([{"cls": "a", "score": 0.5}]))
            (root / "ok.json").write_text(json.dumps([{"cls": "a", "hit": True}, {"cls": "a", "hit": False}]))
            r = self._run(root, "--results", "nobool.json")
            self.assertEqual(r.returncode, 1)
            self.assertIn("E300", r.stdout)
            self.assertNotIn("Counts from", r.stdout)
            r = self._run(root, "--results", "nobool.json", "ok.json")
            self.assertIn("Counts from ok.json", r.stdout)
            self.assertNotIn("Counts from nobool.json", r.stdout)

    def test_json_output_has_the_three_documented_keys(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "README.md").write_text("Detection was 83% on the test set.\n")
            (root / "ok.json").write_text(json.dumps([{"cls": "a", "hit": True}, {"cls": "a", "hit": False}]))
            r = self._run(root, "--results", "ok.json", "--format", "json")
            out = json.loads(r.stdout)
            self.assertEqual(sorted(out), ["counts", "findings", "samples_needed"])
            self.assertEqual(sorted(out["findings"][0]), ["code", "file", "line", "message", "severity"])
            self.assertEqual(out["counts"]["ok.json"]["all"]["hit"], [1, 2])

    def test_exit_codes(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "README.md").write_text("Detection was 83% on the test set.\n")
            self.assertEqual(self._run(root).returncode, 0)             # warnings only
            self.assertEqual(self._run(root, "--strict").returncode, 1)  # warnings fail under --strict
            (root / "README.md").write_text("See `runs/none.json`.\n")
            self.assertEqual(self._run(root).returncode, 1)             # an error





class VersionFlagTest(unittest.TestCase):
    def test_version_flag_prints_package_version(self):
        from evallint import __version__
        r = subprocess.run([sys.executable, "-m", "evallint.cli", "--version"], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0)
        self.assertTrue(r.stdout.startswith("evallint "))
        self.assertEqual(r.stdout.split()[1], __version__)



class UrlRateTest(unittest.TestCase):
    def test_percent_encoding_in_urls_is_not_a_rate(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "README.md").write_text(
                "# T\n\n![py](https://img.shields.io/badge/python-3.10%2B-blue)\n\n"
                "See [the run](https://example.com/a%20b) and <img src=\"x%2Fy.png\">.\n\n"
                "Detection was 84% in the pilot.\n", encoding="utf-8")
            findings, _ = lint(root, [], None, None, 30, [], None)
            w = [f for f in findings if f.code == "W201"]
            self.assertEqual(len(w), 1)
            self.assertIn("84%", w[0].message)


class CodeSpanRateTest(unittest.TestCase):
    def test_numbers_in_inline_code_are_not_rates(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "README.md").write_text(
                "# T\n\n| Flag | What |\n|---|---|\n"
                "| `--keeps` | Keep fractions to sweep, the rate of compression (default `0.75 0.5 0.25 0.1`). |\n\n"
                "Run `tool --threshold 95%` to see it.\n", encoding="utf-8")
            findings, _ = lint(root, [], None, None, 30, [], None)
            self.assertEqual([f for f in findings if f.code in ("W201", "W202")], [])

    def test_the_same_numbers_outside_code_still_warn(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "README.md").write_text(
                "# T\n\n| Flag | What |\n|---|---|\n"
                "| `--keeps` | Keep fractions to sweep, the rate of compression (default 0.75 0.5 0.25 0.1). |\n\n"
                "Detection was 95% in the pilot.\n", encoding="utf-8")
            findings, _ = lint(root, [], None, None, 30, [], None)
            self.assertEqual(len([f for f in findings if f.code == "W201"]), 2)


if __name__ == "__main__":
    unittest.main()
