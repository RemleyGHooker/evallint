from __future__ import annotations

import argparse
import json
from pathlib import Path

from . import __version__
from .core import InspectNotInstalled, lint, samples_needed, wilson_interval


def _tally_table(tallies) -> str:
    out = []
    for path, counts in tallies.items():
        rows = []
        for group in sorted(counts, key=lambda g: (g == "all", g)):
            for outcome, (k, n) in sorted(counts[group].items()):
                if n:
                    lo, hi = wilson_interval(k, n)
                    rows.append(f"  {group:<24} {outcome:<32} {k}/{n}  {k / n:.2f}  [{lo:.2f}, {hi:.2f}]")
        if rows:  # a file with nothing to count already has an E300; no empty heading
            out.append(f"\nCounts from {path} (k/n, rate, 95% Wilson interval):")
            out += rows
    return "\n".join(out)


def _needed_footer(needed: dict, min_n: int) -> str:
    """What it would take to clear every small-sample warning."""
    lines: list[str] = []
    for source, info in needed.items():
        lines.append(f"\nTo reach n = {min_n} in every group of {source}: {info['total_needed']} more sample(s)")
        for group, g in info["groups"].items():
            lines.append(f"  {group}: has {g['n']}, needs {g['needed']} more")
    return "\n".join(lines)


_GH_LEVEL = {"error": "error", "warning": "warning", "info": "notice"}


def _gh_escape(text: str, prop: bool = False) -> str:
    text = text.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")
    if prop:
        text = text.replace(":", "%3A").replace(",", "%2C")
    return text


def github_annotation(f) -> str:
    """One GitHub Actions workflow command, so the finding shows on the pull request's changed lines."""
    props = [f"file={_gh_escape(f.file, True)}"]
    if f.line:
        props.append(f"line={f.line}")
    props.append(f"title={_gh_escape('evallint ' + f.code, True)}")
    return f"::{_GH_LEVEL[f.severity]} {','.join(props)}::{_gh_escape(f.message)}"


def main() -> int:
    ap = argparse.ArgumentParser(
        prog="evallint",
        description="Lint an eval repository: writeups (.md, .tex) and, optionally, results files.",
    )
    ap.add_argument("root", nargs="?", default=".", type=Path, help="Repository root (default: current directory).")
    ap.add_argument("--results", nargs="+", default=[], help="Results files: JSON, JSONL, or CSV with one record per sample.")
    ap.add_argument("--inspect-logs", metavar="DIR", help="Directory of Inspect logs (.eval or .json). Needs: pip install 'evallint[inspect]'.")
    ap.add_argument("--group-by", help="Record field that names the category or class. For Inspect logs: a sample metadata key, `task`, or `model`.")
    ap.add_argument("--outcome", nargs="+", help="Boolean outcome fields. Defaults to every boolean field.")
    ap.add_argument("--min-n", type=int, default=30, help="Warn when a group has fewer samples (default 30).")
    ap.add_argument("--ignore", nargs="+", default=[], metavar="CODE", help="Finding codes to skip, e.g. I203.")
    ap.add_argument("--format", choices=("text", "json", "github"), default="text",
                    help="github prints GitHub Actions annotations, one per finding.")
    ap.add_argument("--strict", action="store_true", help="Exit non-zero on warnings as well as errors.")
    ap.add_argument("--version", action="version", version=f"evallint {__version__}")
    args = ap.parse_args()

    try:
        findings, tallies = lint(args.root, args.results, args.group_by, args.outcome, args.min_n, args.ignore, args.inspect_logs)
    except InspectNotInstalled as e:
        ap.exit(2, f"evallint: {e}\n")
    n_err = sum(f.severity == "error" for f in findings)
    n_warn = sum(f.severity == "warning" for f in findings)

    if args.format == "json":
        print(json.dumps({"findings": [f.to_dict() for f in findings], "counts": tallies,
                          "samples_needed": samples_needed(tallies, args.min_n)}, indent=2))
    elif args.format == "github":
        for f in findings:
            print(github_annotation(f))
        print(f"{n_err} error(s), {n_warn} warning(s), {len(findings) - n_err - n_warn} note(s)")
    else:
        for f in findings:
            print(f.format())
        table = _tally_table(tallies)
        if table:
            print(table)
        needed = samples_needed(tallies, args.min_n)
        if needed:
            print(_needed_footer(needed, args.min_n))
        print(f"\n{n_err} error(s), {n_warn} warning(s), {len(findings) - n_err - n_warn} note(s)")
    return 1 if n_err or (args.strict and n_warn) else 0


if __name__ == "__main__":
    raise SystemExit(main())
