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
# Not a rate when it is part of a version, a path, or a setting label such as `head@0.75` or `keep=0.25`.
_DECIMAL_RATE = re.compile(r"(?<![\w.\-/@=])(?:0\.\d{2,3}|1\.00?)(?![\w/]|\.\d)")  # not a version like 0.10.0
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


# A conventional significance threshold in a sentence about p-values is not a measured rate.
_PVALUE_CONTEXT = re.compile(r"p-?values?\b|\bsignifican|\balpha\b|α", re.I)
_THRESHOLDS = {"0.05", "0.01", "0.001", "0.10"}


# I204: a claim that runs repeat exactly, with nothing in the file saying what pins them.
_DET_STRONG = re.compile(r"\bfixed[- ]seeds?\b|\bseeded\b|\bbit[- ]for[- ]bit\b|\b(?:exactly|fully|perfectly)\s+reproducib\w*"
                         r"|\breproducib\w+\s+(?:sample[- ]for[- ]sample|bit[- ]for[- ]bit|exactly)", re.I)
_DET_WORD = re.compile(r"(?<![\w-])deterministic(?:ally)?\b", re.I)
_DET_NEGATED = re.compile(r"\b(?:not|non|never|isn't|aren't|no longer|cannot be|can't be)[\s-]+(?:\w+\s+){0,2}$", re.I)
# "deterministic" only counts as a claim about runs when the sentence is about runs or their outputs
_DET_RUN_NOUN = re.compile(r"\bruns?\b|\breruns?\b|manifests?\b|\bresults?\b|\boutputs?\b|\bexperiments?\b|\bevaluations?\b"
                           r"|\bpipelines?\b|\bgenerations?\b|\bsampling\b|reproduc", re.I)
# anything that says what makes a run repeat: a seed value or flag, temperature 0, greedy decoding, a cache or replay
_DET_EVIDENCE = re.compile(r"temperature\W{0,12}(?:(?:of|at|to|is|was|set to|fixed at)\s+)?0(?:\.0+)?(?!\.?\d)|\bseed\W{0,4}\d+|--seed\b|\bseed\s*[=:]"
                           r"|\bgreedy\b|\bargmax\b|\bcached?\b|\breplay(?:ed|s)?\b|\bmock\w*|\bstand-in\b|\bscripted\b"
                           r"|\bno model\b|\bpure function", re.I)
_SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+")
# A table column headed Before, Old or Was quotes past wording, not a claim the writeup makes now.
_PAST_HEADER = re.compile(r"^(?:before|old|was)$", re.I)
# a pipe escaped as \| belongs to the cell, so split only on the others
_CELL_SPLIT = re.compile(r"(?<!\\)\|")


def _table_cells(line: str) -> list[str] | None:
    stripped = line.strip()
    if not (stripped.startswith("|") and stripped.endswith("|") and len(stripped) > 1):
        return None
    return [c.strip() for c in _CELL_SPLIT.split(stripped[1:-1])]


def _blank_past_columns(text: str) -> str:
    """Blank the cells of any Markdown table column headed Before, Old or Was. Line count is kept."""
    lines = text.splitlines()
    out = list(lines)
    past: set[int] = set()
    in_table = False
    for i, line in enumerate(lines):
        cells = _table_cells(line)
        if cells is None:
            in_table, past = False, set()
            continue
        if not in_table:
            in_table = True
            past = {j for j, c in enumerate(cells) if _PAST_HEADER.match(c)}
            continue
        if past and not all(re.fullmatch(r":?-{3,}:?", c) for c in cells):
            out[i] = "| " + " | ".join("" if j in past else c for j, c in enumerate(cells)) + " |"
    return "\n".join(out)


def check_determinism(root: Path, docs: list[Path]) -> list[Finding]:
    """I204: says runs are deterministic, seeded or exactly reproducible, and the file never says what pins them.

    Plain "reproducible" or "to reproduce" does not trigger: describing how to rerun is fine.
    "Deterministic" triggers only in a sentence about runs or their outputs, so a deterministic
    function, rule or mode is left alone. A negated claim ("not deterministic") is left alone.
    """
    findings: list[Finding] = []
    for doc in docs:
        rel = str(doc.relative_to(root))
        text = doc.read_text(encoding="utf-8", errors="replace")
        if _DET_EVIDENCE.search(text):
            continue
        for start, lines in _paragraphs(_blank_past_columns(text)):
            para = " ".join(lines)
            for sentence in _SENTENCE_SPLIT.split(para):
                hit = _DET_STRONG.search(sentence)
                if not hit:
                    word = _DET_WORD.search(sentence)
                    if word and _DET_RUN_NOUN.search(sentence):
                        hit = word
                if not hit or _DET_NEGATED.search(sentence[:hit.start()]):
                    continue
                findings.append(Finding("I204", "info", rel, start,
                                        f"says \"{hit.group(0)}\" but this file never says what pins the runs "
                                        "(a seed value, temperature 0, a cache). State it, or say runs vary."))
                break  # one note per paragraph
    return findings


# Inline code is not prose either: `--keeps 0.75 0.5` names values, it does not report rates.
_INLINE_CODE = re.compile(r"`[^`]+`")
_URL = re.compile(r"\]\([^)\s]*\)|<[a-z]+://[^>\s]*>|\b(?:https?|ftp)://\S+|\b(?:src|srcset|href)=\"[^\"]*\"", re.IGNORECASE)


def check_reporting(root: Path, docs: list[Path]) -> list[Finding]:
    """W201 rates without counts. W202 comparisons without uncertainty. I203 hype words."""
    findings: list[Finding] = []
    for doc in docs:
        rel = str(doc.relative_to(root))
        text = doc.read_text(encoding="utf-8", errors="replace")
        doc_has_counts = bool(_COUNT_HINT.search(text))
        for start, lines in _paragraphs(text):
            # A URL is not prose: %2B in a badge link is not a 2% rate.
            para = _URL.sub(" ", _INLINE_CODE.sub(" ", " ".join(lines)))
            rates = _PERCENT.findall(para)
            if _RATE_WORD.search(para):
                decimals = _DECIMAL_RATE.findall(para)
                if _PVALUE_CONTEXT.search(para):
                    decimals = [d for d in decimals if d not in _THRESHOLDS]
                rates += decimals
            if rates:
                if not _COUNT_HINT.search(para):
                    hint = "" if doc_has_counts else " (no sample sizes found anywhere in this file)"
                    findings.append(Finding("W201", "warning", rel, start, f"reports {len(rates)} rate(s) with no count or sample size nearby, e.g. {rates[0].strip()}{hint}. Write rates as k/n."))
                if len(rates) >= 2 and _COMPARE.search(para) and not _UNCERTAINTY.search(para):
                    findings.append(Finding("W202", "warning", rel, start, "compares rates with no interval, test, or other uncertainty statement"))
            for m in _HYPE.finditer(para):
                findings.append(Finding("I203", "info", rel, start, f"promotional wording: \"{m.group(0)}\". Let the numbers carry it."))
    return findings


# ------------------------------------------------------ LaTeX cross-references

_TEX_COMMENT = re.compile(r"(?<!\\)%.*$")
_TEX_LABEL = re.compile(r"\\label\{([^}]+)\}")
_TEX_OPT_LABEL = re.compile(r"\[[^\]]*?\blabel\s*=\s*\{?([^,\]}]+)\}?[^\]]*\]")   # lstlisting [label=...]
_TEX_REF = re.compile(r"\\(?:auto|c|C|eq|page|name|v|labelc|sub)?ref\*?\{([^}]+)\}")
_TEX_HYPERREF = re.compile(r"\\hyperref\[([^\]]+)\]")
_TEX_FLOAT = re.compile(r"\\(begin|end)\{(figure|table|subfigure|subtable|wrapfigure|sidewaystable|longtable)\*?\}")


def check_tex_refs(root: Path, docs: list[Path]) -> list[Finding]:
    """E103: a \ref points at a label defined nowhere. I104: a figure or table is never referenced."""
    labels: dict[str, tuple[str, int, bool]] = {}
    refs: list[tuple[str, str, int]] = []
    for doc in docs:
        if doc.suffix.lower() != ".tex":
            continue
        rel = str(doc.relative_to(root))
        depth = 0
        for i, raw in enumerate(doc.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
            line = _TEX_COMMENT.sub("", raw)
            # walk the line left to right so a label knows whether it sits inside a float
            events = [(m.start(), "float", m) for m in _TEX_FLOAT.finditer(line)]
            events += [(m.start(), "label", m) for pat in (_TEX_LABEL, _TEX_OPT_LABEL) for m in pat.finditer(line)]
            for _, kind, m in sorted(events, key=lambda e: e[0]):
                if kind == "float":
                    depth = depth + 1 if m.group(1) == "begin" else max(0, depth - 1)
                else:
                    name = m.group(1).strip()
                    in_float = depth > 0 or name.startswith(("fig:", "tab:", "tbl:"))
                    labels.setdefault(name, (rel, i, in_float))
            for pat in (_TEX_REF, _TEX_HYPERREF):
                for m in pat.finditer(line):
                    for name in m.group(1).split(","):
                        if name.strip():
                            refs.append((name.strip(), rel, i))
    findings: list[Finding] = []
    seen: set[tuple[str, str]] = set()
    for name, rel, i in refs:
        if name not in labels and (rel, name) not in seen:
            seen.add((rel, name))
            findings.append(Finding("E103", "error", rel, i, f"\\ref to `{name}`, but no \\label{{{name}}} exists in any .tex file. It will print as ??."))
    used = {name for name, _, _ in refs}
    for name, (rel, i, in_float) in labels.items():
        if in_float and name not in used:
            findings.append(Finding("I104", "info", rel, i, f"figure or table `{name}` is never referenced in the text"))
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


def _check_records(rel: str, records, meta, group_by, outcomes, min_n, outcome_hint: str = "pass --outcome"):
    findings: list[Finding] = []
    probe = {"meta": meta, "first": records[0]}
    if not _has_key(probe, _MODEL_KEY):
        findings.append(Finding("W302", "warning", rel, 0, "no model identifier recorded. Log the exact model ID for every run."))
    if not _has_key(probe, _DATE_KEY):
        findings.append(Finding("W302", "warning", rel, 0, "no run date recorded. Hosted models change; log when each run happened."))
    counts = tally(records, group_by, outcomes)
    if not any(counts[g] for g in counts):
        findings.append(Finding("E300", "error", rel, 0, f"no boolean outcome columns found; {outcome_hint}"))
        return findings, counts
    for group in sorted(counts):
        if group == "all" and group_by:
            continue
        n = max((kn[1] for kn in counts[group].values()), default=0)
        if 0 < n < min_n:
            lo, hi = wilson_interval(0, n)
            findings.append(Finding("W301", "warning", rel, 0, f"group `{group}` has n = {n}. Even 0/{n} has a 95% interval reaching {hi:.2f}; treat its rates as signals, not estimates."))
    return findings, counts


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
            findings.append(Finding("E300", "error", rel, 0, "no sample records found (expected a list, or an object holding one under `samples`, `records`, `results`, `rows` or `data`)"))
            continue
        res, counts = _check_records(rel, records, meta, group_by, outcomes, min_n)
        findings += res
        tallies[rel] = counts
    return findings, tallies


# -------------------------------------------------------------- Inspect logs

class InspectNotInstalled(RuntimeError):
    pass


def _score_bool(value: Any, to_float) -> bool | None:
    """True/False for a clean pass or fail; None for partial credit or non-scalar scores."""
    if isinstance(value, (dict, list)) or value is None:
        return None
    try:
        f = to_float(value)
    except Exception:
        return None
    if f == 1.0:
        return True
    if f == 0.0:
        return False
    return None


def load_inspect_logs(log_dir: Path) -> dict[str, tuple[list[dict[str, Any]], dict[str, Any], dict[str, int]]]:
    """Read every Inspect log under log_dir.

    Returns {log file name: (records, meta, skipped)}. One record per scored
    sample: scalar sample-metadata fields, plus `task`, `model`, `epoch`, and
    one true/false field per scorer. `skipped` counts samples left out, by reason.
    """
    try:
        from inspect_ai.log import list_eval_logs, read_eval_log
        from inspect_ai.scorer import value_to_float
    except ImportError as e:
        raise InspectNotInstalled(
            "--inspect-logs needs the inspect-ai package. Install it with: pip install 'evallint[inspect]'"
        ) from e
    to_float = value_to_float()
    out: dict[str, tuple[list[dict[str, Any]], dict[str, Any], dict[str, int]]] = {}
    for info in sorted(list_eval_logs(str(log_dir)), key=lambda i: i.name):
        log = read_eval_log(info)
        name = Path(str(info.name)).name
        meta = {"task": log.eval.task, "model": log.eval.model, "created": log.eval.created, "status": log.status}
        skipped: dict[str, int] = defaultdict(int)
        records: list[dict[str, Any]] = []
        for sample in log.samples or []:
            if getattr(sample, "error", None) is not None:
                skipped["errored"] += 1
                continue
            rec: dict[str, Any] = {
                k: v for k, v in (sample.metadata or {}).items() if isinstance(v, (str, int, float, bool))
            }
            rec.update(task=log.eval.task, model=log.eval.model, epoch=sample.epoch)
            scored = False
            for scorer, score in (sample.scores or {}).items():
                b = _score_bool(score.value, to_float)
                if b is None:
                    skipped[f"non-binary score from {scorer}"] += 1
                    continue
                rec[f"score:{scorer}"] = b
                scored = True
            if scored:
                records.append(rec)
            elif not sample.scores:
                skipped["unscored"] += 1
        out[name] = (records, meta, dict(skipped))
    return out


def check_inspect_logs(root: Path, log_dir: Path, group_by: str | None, outcomes: list[str] | None, min_n: int):
    """The results checks, fed from Inspect logs. I304 reports samples left out of the counts."""
    findings: list[Finding] = []
    tallies: dict = {}
    rel_dir = str(log_dir.relative_to(root)) if log_dir.is_relative_to(root) else str(log_dir)
    try:
        logs = load_inspect_logs(log_dir)
    except InspectNotInstalled:
        raise
    except Exception as e:  # a corrupt or truncated log should be a finding, not a traceback
        return [Finding("E300", "error", rel_dir, 0, f"could not read Inspect logs: {e}")], tallies
    if not logs:
        return [Finding("E300", "error", rel_dir, 0, "no Inspect logs found in this directory")], tallies
    for name, (records, meta, skipped) in logs.items():
        rel = f"{rel_dir}/{name}"
        if meta.get("status") != "success":
            findings.append(Finding("W305", "warning", rel, 0, f"log status is `{meta.get('status')}`, not `success`. Rates from an unfinished run cover only the samples that completed."))
        for reason, count in sorted(skipped.items()):
            findings.append(Finding("I304", "info", rel, 0, f"{count} sample(s) left out of the counts: {reason}"))
        if not records:
            findings.append(Finding("E300", "error", rel, 0, "no samples with a pass/fail score"))
            continue
        if outcomes:
            outs = [o if o.startswith("score:") else f"score:{o}" for o in outcomes]
        else:  # scorers only: a true/false metadata field is a label, not an outcome
            outs = sorted({k for r in records for k in r if k.startswith("score:")})
        res, counts = _check_records(rel, records, meta, group_by, outs, min_n, "pass --outcome with a scorer name")
        findings += res
        tallies[rel] = counts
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


_DATA_FILE = re.compile(r"[\w./-]+\.(?:jsonl|json|csv|eval)\b")
_STATED_N = re.compile(r"\b[Nn]\s*=\s*(\d{1,7})\b|\b(\d{1,7})\s+(?:samples|examples|items|prompts|cases|records)\b")


def _source_sizes(tallies) -> dict[str, int]:
    """Number of scored records in each results source."""
    return {
        rel: max((kn[1] for kn in counts.get("all", {}).values()), default=0)
        for rel, counts in tallies.items()
    }


def samples_needed(tallies, min_n: int) -> dict[str, dict]:
    """Per results source: each group below min_n, its size, and how many more samples it needs.

    Returns {source: {"groups": {group: {"n": n, "needed": k}}, "total_needed": t}} for
    sources that have at least one small group. The pooled `all` row is left out when
    the source is split into groups.
    """
    out: dict[str, dict] = {}
    for rel, counts in tallies.items():
        grouped = any(g != "all" for g in counts)
        groups: dict[str, dict] = {}
        for group in sorted(counts):
            if group == "all" and grouped:
                continue
            n = max((kn[1] for kn in counts[group].values()), default=0)
            if 0 < n < min_n:
                groups[group] = {"n": n, "needed": min_n - n}
        if groups:
            out[rel] = {"groups": groups, "total_needed": sum(g["needed"] for g in groups.values())}
    return out


def check_stated_n(root: Path, docs: list[Path], tallies) -> list[Finding]:
    """E306: a writeup states a sample size beside a results file that holds a different number of records."""
    sizes = {rel: n for rel, n in _source_sizes(tallies).items() if n}
    if not sizes:
        return []
    findings: list[Finding] = []
    for doc in docs:
        rel = str(doc.relative_to(root))
        for i, line in enumerate(doc.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
            cited = [src for src in sizes if src in line or Path(src).name in line]
            if len(cited) != 1 or len(set(_DATA_FILE.findall(line))) > 1:
                continue  # no results file on this line, or several files, so the number is ambiguous
            stated = {int(a or b) for a, b in _STATED_N.findall(line)}
            actual = sizes[cited[0]]
            # a per-group size ("n = 6 per class") is a true statement about the file too
            known = {kn[1] for group in tallies[cited[0]].values() for kn in group.values()}
            if stated and not stated & known:
                shown = ", ".join(str(n) for n in sorted(stated))
                findings.append(Finding("E306", "error", rel, i, f"states a sample size of {shown} beside `{cited[0]}`, which holds {actual} scored record(s)"))
    return findings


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
            is_doc = f.file.lower().endswith((".md", ".tex"))
            cache[f.file] = _suppressions(root / f.file) if is_doc else (set(), {})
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
    inspect_logs: str | Path | None = None,
) -> tuple[list[Finding], dict]:
    root = Path(root).resolve()
    docs = find_docs(root)
    findings = (check_references(root, docs) + check_tex_refs(root, docs) + check_reporting(root, docs)
                + check_determinism(root, docs))
    tallies: dict = {}
    if results:
        paths = [(root / r) if not Path(r).is_absolute() else Path(r) for r in results]
        res_findings, tallies = check_results(root, paths, group_by, outcomes, min_n)
        findings += res_findings
    if inspect_logs:
        log_dir = (root / inspect_logs) if not Path(inspect_logs).is_absolute() else Path(inspect_logs)
        log_findings, log_tallies = check_inspect_logs(root, log_dir, group_by, outcomes, min_n)
        findings += log_findings
        tallies.update(log_tallies)
    if tallies:
        findings += check_table_numbers(root, docs, tallies) + check_stated_n(root, docs, tallies)
    findings = _apply_suppressions(root, findings)
    skip = set(ignore)
    findings = [f for f in findings if f.code not in skip]
    order = {s: i for i, s in enumerate(SEVERITIES)}
    findings.sort(key=lambda f: (order[f.severity], f.file, f.line, f.code))
    return findings, tallies
