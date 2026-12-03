"""Checks. Each returns a list of Finding. No dependencies beyond the standard library."""

from __future__ import annotations

import csv
import json
import math
import re
import subprocess
from collections import defaultdict
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Iterable

SEVERITIES = ("error", "warning", "info")
SKIP_DIRS = {".git", "node_modules", ".venv", "venv", "__pycache__", "dist", "build", ".tox"}
FILE_EXTS = (
    "json", "jsonl", "csv", "tsv", "png", "jpg", "jpeg", "svg", "pdf", "eval", "parquet",
    "yaml", "yml", "tex", "md", "txt", "ipynb", "py", "pkl", "npy", "npz", "log",
)


@dataclass
class Finding:
    code: str
    severity: str
    file: str
    line: int
    message: str

    def format(self) -> str:
        loc = f"{self.file}:{self.line}" if self.line else self.file
        return f"{loc}: {self.severity} {self.code}: {self.message}"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def wilson_interval(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """95% Wilson score interval for k successes in n trials."""
    if n <= 0:
        return (0.0, 1.0)
    p = k / n
    denom = 1 + z * z / n
    center = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return (max(0.0, center - half), min(1.0, center + half))


# ---------------------------------------------------------------- documents

def find_docs(root: Path) -> list[Path]:
    docs = []
    for p in sorted(root.rglob("*")):
        if any(part in SKIP_DIRS for part in p.relative_to(root).parts):
            continue
        if p.is_file() and p.suffix.lower() in (".md", ".tex"):
            docs.append(p)
    return docs


_EXT = "|".join(FILE_EXTS)
_PATH_PATTERNS = [
    re.compile(r"`([^`\s]+\.(?:%s))`" % _EXT),                     # `runs/results.json`
    re.compile(r"!?\[[^\]]*\]\(([^)\s#]+)\)"),                       # [text](path) and ![alt](path)
    re.compile(r"""<img[^>]+src=["']([^"']+)["']"""),               # <img src="path">
    re.compile(r"\\includegraphics(?:\[[^\]]*\])?\{([^}]+)\}"),      # \includegraphics{path}
    re.compile(r"\\(?:input|include)\{([^}]+)\}"),                   # \input{path}
]
_PLACEHOLDER = re.compile(r"[<>*{}$…]|\.\.\.")


def _referenced_paths(line: str) -> Iterable[str]:
    for idx, pat in enumerate(_PATH_PATTERNS):
        for m in pat.finditer(line):
            ref = m.group(1).strip()
            if idx == 0 and "/" not in ref:
                continue  # a bare `name.json` in prose usually names an output, not a committed file
            if re.match(r"^[a-z][a-z0-9+.-]*:", ref, re.I) or ref.startswith(("#", "/", "~")):
                continue
            if _PLACEHOLDER.search(ref):
                continue
            yield ref


def _git_tracked(root: Path) -> set[str] | None:
    try:
        out = subprocess.run(
            ["git", "-C", str(root), "ls-files"], capture_output=True, text=True, timeout=30
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if out.returncode != 0:
        return None
    return set(out.stdout.splitlines())


def check_references(root: Path, docs: list[Path]) -> list[Finding]:
    """E101: a writeup cites a file that does not exist. E102: it exists but is not committed."""
    findings: list[Finding] = []
    tracked = _git_tracked(root)
    seen: set[tuple[str, str]] = set()
    for doc in docs:
        rel_doc = str(doc.relative_to(root))
        in_code_block = False
        for i, line in enumerate(doc.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
            if line.lstrip().startswith("```"):
                in_code_block = not in_code_block
                continue
            if in_code_block:
                continue
            for ref in _referenced_paths(line):
                if (rel_doc, ref) in seen:
                    continue
                seen.add((rel_doc, ref))
                candidates = [doc.parent / ref, root / ref]
                if doc.suffix == ".tex" and not Path(ref).suffix:
                    candidates += [doc.parent / (ref + ext) for ext in (".tex", ".png", ".pdf", ".jpg")]
                found = next((c for c in candidates if c.exists()), None)
                if found is None:
                    findings.append(Finding("E101", "error", rel_doc, i, f"references `{ref}`, which does not exist in the repository"))
                elif tracked is not None and found.is_file():
                    try:
                        rel = str(found.resolve().relative_to(root.resolve()))
                    except ValueError:
                        continue
                    if rel not in tracked:
                        findings.append(Finding("E102", "error", rel_doc, i, f"references `{ref}`, which exists locally but is not committed to git"))
    return findings


_PERCENT = re.compile(r"(?<![\w.])\d{1,3}(?:\.\d+)?\s?\\?%(?!\\?\)?\s*(?:confidence|CI\b|Wilson|interval|credible))", re.I)
_DECIMAL_RATE = re.compile(r"(?<![\w.\-/])(?:0\.\d{2,3}|1\.00?)(?![\w/])")
_COUNT_HINT = re.compile(r"\b\d+\s?/\s?\d+\b|\b\d+\s+(?:of|out of)\s+\d+\b|\b[nN]\s*(?:=|\\geq|>=|≥|>)\s*\d+|\(\s*[nN]\s*=", re.I)
_UNCERTAINTY = re.compile(r"confidence|interval|\bCI\b|±|\\pm|std|standard error|p\s*[<=]|significan|bootstrap|wilson", re.I)
_COMPARE = re.compile(r"outperform|exceed|better than|worse than|higher than|lower than|beats|improv|recover|drops?\b|collapse", re.I)
_HYPE = re.compile(r"\b(exciting|groundbreaking|revolutionary|game.changing|genuinely new|unprecedented|high.impact|remarkabl[ey]|stunning)\b", re.I)
_RATE_WORD = re.compile(r"rate|accura|recall|precision|detect|success|score|F1|pass", re.I)


def _paragraphs(text: str) -> Iterable[tuple[int, list[str]]]:
    start, buf = 1, []
    in_code = False
    for i, line in enumerate(text.splitlines(), 1):
        if line.lstrip().startswith("```"):
            in_code = not in_code
            line = ""
        if in_code or not line.strip():
            if buf:
                yield start, buf
            buf = []
            continue
        if not buf:
            start = i
        buf.append(line)
    if buf:
        yield start, buf


def check_reporting(root: Path, docs: list[Path]) -> list[Finding]:
    """W201 rates without counts. W202 comparisons without uncertainty. I203 hype words."""
    findings: list[Finding] = []
    for doc in docs:
        rel = str(doc.relative_to(root))
        text = doc.read_text(encoding="utf-8", errors="replace")
        doc_has_counts = bool(_COUNT_HINT.search(text))
        for start, lines in _paragraphs(text):
            para = " ".join(lines)
            rates = _PERCENT.findall(para)
            if _RATE_WORD.search(para):
                rates += _DECIMAL_RATE.findall(para)
            if rates:
                if not _COUNT_HINT.search(para):
                    hint = "" if doc_has_counts else " (no sample sizes found anywhere in this file)"
                    findings.append(Finding("W201", "warning", rel, start, f"reports {len(rates)} rate(s) with no count or sample size nearby, e.g. {rates[0].strip()}{hint}. Write rates as k/n."))
                if len(rates) >= 2 and _COMPARE.search(para) and not _UNCERTAINTY.search(para):
                    findings.append(Finding("W202", "warning", rel, start, "compares rates with no interval, test, or other uncertainty statement"))
            for m in _HYPE.finditer(para):
                findings.append(Finding("I203", "info", rel, start, f"promotional wording: \"{m.group(0)}\". Let the numbers carry it."))
    return findings


# ------------------------------------------------------------------ results

def load_records(path: Path) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Load sample records from JSON, JSONL, or CSV. Returns (records, top-level metadata)."""
    suffix = path.suffix.lower()
    if suffix == ".jsonl":
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()], {}
    if suffix in (".csv", ".tsv"):
        with path.open(newline="", encoding="utf-8") as f:
            return list(csv.DictReader(f, delimiter="\t" if suffix == ".tsv" else ",")), {}
    data = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(data, list):
        return [r for r in data if isinstance(r, dict)], {}
    for key in ("samples", "records", "results", "rows", "data"):
        if isinstance(data.get(key), list):
            meta = {k: v for k, v in data.items() if k != key}
            return [r for r in data[key] if isinstance(r, dict)], meta
    return [], data


def _as_bool(v: Any) -> bool | None:
    if isinstance(v, bool):
        return v
    if isinstance(v, (int, float)) and v in (0, 1):
        return bool(v)
    if isinstance(v, str):
        s = v.strip().lower()
        if s in ("true", "1", "yes", "c", "correct", "pass"):
            return True
        if s in ("false", "0", "no", "i", "incorrect", "fail"):
            return False
    return None


def tally(records: list[dict[str, Any]], group_by: str | None, outcomes: list[str] | None) -> dict[str, dict[str, list[int]]]:
    """counts[group][outcome] = [k, n]. Outcomes default to every boolean-valued column."""
    if outcomes is None:
        keys: dict[str, int] = defaultdict(int)
        for r in records:
            for k, v in r.items():
                if k != group_by and isinstance(v, bool):
                    keys[k] += 1
        outcomes = sorted(keys)
    counts: dict[str, dict[str, list[int]]] = defaultdict(lambda: defaultdict(lambda: [0, 0]))
    for r in records:
        group = str(r.get(group_by, "unlabeled")) if group_by else "all"
        for o in outcomes:
            b = _as_bool(r.get(o))
            if b is None:
                continue
            for g in {group, "all"}:
                counts[g][o][0] += int(b)
                counts[g][o][1] += 1
    return counts


_MODEL_KEY = re.compile(r"model", re.I)
_DATE_KEY = re.compile(r"date|created|timestamp|time|started|run_at", re.I)


def _has_key(obj: Any, pattern: re.Pattern, depth: int = 0) -> bool:
    if depth > 3:
        return False
    if isinstance(obj, dict):
        return any(pattern.search(str(k)) or _has_key(v, pattern, depth + 1) for k, v in obj.items())
    return False


def check_results(root: Path, results: list[Path], group_by: str | None, outcomes: list[str] | None, min_n: int):
    """W301 small groups. W302 missing model ID or date. Also returns the tallies."""
    findings: list[Finding] = []
    tallies: dict[str, dict[str, dict[str, list[int]]]] = {}
    for path in results:
        rel = str(path.relative_to(root)) if path.is_relative_to(root) else str(path)
        try:
            records, meta = load_records(path)
        except (OSError, ValueError) as e:
            findings.append(Finding("E300", "error", rel, 0, f"could not read results: {e}"))
            continue
        if not records:
            findings.append(Finding("E300", "error", rel, 0, "no sample records found (expected a list, or a dict with a `samples` list)"))
            continue
        probe = {"meta": meta, "first": records[0]}
        if not _has_key(probe, _MODEL_KEY):
            findings.append(Finding("W302", "warning", rel, 0, "no model identifier recorded. Log the exact model ID for every run."))
        if not _has_key(probe, _DATE_KEY):
            findings.append(Finding("W302", "warning", rel, 0, "no run date recorded. Hosted models change; log when each run happened."))
        counts = tally(records, group_by, outcomes)
        tallies[rel] = counts
        if not any(counts[g] for g in counts):
            findings.append(Finding("E300", "error", rel, 0, "no boolean outcome columns found; pass --outcome"))
            continue
        for group in sorted(counts):
            if group == "all" and group_by:
                continue
            n = max((kn[1] for kn in counts[group].values()), default=0)
            if 0 < n < min_n:
                lo, hi = wilson_interval(0, n)
                findings.append(Finding("W301", "warning", rel, 0, f"group `{group}` has n = {n}. Even 0/{n} has a 95% interval reaching {hi:.2f}; treat its rates as signals, not estimates."))
    return findings, tallies


_TABLE_NUM = re.compile(r"(?<![\w.])(\d{1,3}(?:\.\d+)?)\s?\\?%|(?<![\w.\-/])(0\.\d{1,3}|1\.0{1,3}|0|1)(?![\w./%])")


def _possible_rates(tallies) -> set[float]:
    rates = set()
    for counts in tallies.values():
        for group in counts.values():
            for k, n in group.values():
                if n:
                    rates.add(k / n)
    return rates


def check_table_numbers(root: Path, docs: list[Path], tallies) -> list[Finding]:
    """E303: a rate in a results table cannot be reproduced as k/n from the results files."""
    rates = _possible_rates(tallies)
    if not rates:
        return []
    findings: list[Finding] = []
    for doc in docs:
        rel = str(doc.relative_to(root))
        for i, line in enumerate(doc.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
            is_md_row = line.strip().startswith("|") and not set(line.strip()) <= set("|-: ")
            is_tex_row = doc.suffix == ".tex" and "&" in line and "\\\\" in line
            if not (is_md_row or is_tex_row):
                continue
            cells = line.strip().strip("|").split("|") if is_md_row else line.replace("\\\\", "").split("&")
            for cell in cells[1:]:
                cell = re.sub(r"\\[()\[\]]|\$", "", cell).strip()
                m = _TABLE_NUM.fullmatch(cell)
                if not m:
                    continue
                if m.group(1) is not None:
                    value, digits = float(m.group(1)) / 100, len(m.group(1).partition(".")[2]) + 2
                else:
                    value, digits = float(m.group(2)), len(m.group(2).partition(".")[2])
                tol = 0.5 * 10 ** (-digits) + 1e-9
                if not any(abs(value - r) <= tol for r in rates):
                    findings.append(Finding("E303", "error", rel, i, f"table value {cell} does not match any k/n rate computed from the results files"))
    return findings


# ------------------------------------------------------- inline suppression

_DIRECTIVE = re.compile(r"evallint:\s*(ignore-file|ignore)\b([^\n>]*)", re.I)
_CODE = re.compile(r"\b[EWI]\d{3}\b")


def _suppressions(path: Path) -> tuple[set[str] | None, dict[int, set[str] | None]]:
    """Read `evallint: ignore` directives from a writeup.

    `<!-- evallint: ignore W201 -->` (or `% evallint: ignore W201` in LaTeX)
    silences the named codes on its own line and, when the comment stands alone
    on a line, on the next line with text.
    With no codes it silences everything there. `evallint: ignore-file ...`
    applies to the whole file. Returns (file_codes, {line: codes}); a value of
    None means every code. An empty file set means no file-level directive.
    """
    file_codes: set[str] | None = set()
    by_line: dict[int, set[str] | None] = {}
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return file_codes, by_line

    def merge(current, new):
        if current is None or new is None:
            return None
        return current | new

    for i, line in enumerate(lines, 1):
        for m in _DIRECTIVE.finditer(line):
            codes: set[str] | None = set(c.upper() for c in _CODE.findall(m.group(2))) or None
            if m.group(1).lower() == "ignore-file":
                file_codes = merge(file_codes, codes)
                continue
            targets = [i]
            rest = re.sub(r"<!--.*?-->|%.*$", "", line).strip()
            if not rest:  # the comment stands alone, so it covers the next line with text
                nxt = i + 1
                while nxt <= len(lines) and not lines[nxt - 1].strip():
                    nxt += 1
                if nxt <= len(lines):
                    targets.append(nxt)
            for t in targets:
                by_line[t] = merge(by_line[t], codes) if t in by_line else codes
    return file_codes, by_line


def _apply_suppressions(root: Path, findings: list[Finding]) -> list[Finding]:
    cache: dict[str, tuple[set[str] | None, dict[int, set[str] | None]]] = {}
    kept = []
    for f in findings:
        if f.file not in cache:
            cache[f.file] = _suppressions(root / f.file)
        file_codes, by_line = cache[f.file]
        if file_codes is None or f.code in file_codes:
            continue
        if f.line in by_line and (by_line[f.line] is None or f.code in by_line[f.line]):
            continue
        kept.append(f)
    return kept


# --------------------------------------------------------------------- main

def lint(
    root: str | Path = ".",
    results: list[str | Path] | None = None,
    group_by: str | None = None,
    outcomes: list[str] | None = None,
    min_n: int = 30,
    ignore: Iterable[str] = (),
) -> tuple[list[Finding], dict]:
    root = Path(root).resolve()
    docs = find_docs(root)
    findings = check_references(root, docs) + check_reporting(root, docs)
    tallies: dict = {}
    if results:
        paths = [(root / r) if not Path(r).is_absolute() else Path(r) for r in results]
        res_findings, tallies = check_results(root, paths, group_by, outcomes, min_n)
        findings += res_findings + check_table_numbers(root, docs, tallies)
    findings = _apply_suppressions(root, findings)
    skip = set(ignore)
    findings = [f for f in findings if f.code not in skip]
    order = {s: i for i, s in enumerate(SEVERITIES)}
    findings.sort(key=lambda f: (order[f.severity], f.file, f.line, f.code))
    return findings, tallies
