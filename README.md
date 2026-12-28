# evallint

A linter for eval writeups. It catches the reporting mistakes a careful reviewer catches in the first five minutes, before the reviewer does.

It came out of an audit of my own research repo. The output below is from that repo before any fixes (vulnscan at 26282bc): four lines of the 24 findings it printed. Rerun with 0.8.6 on Dec 20 and with 0.8.8 on Dec 27, the same commit gives the same four lines and the same totals.

```
$ evallint .
README.md:120: error E101: references `runs/aggregate_50_all_llm.json`, which does not exist in the repository
README.md:124: warning W201: reports 15 rate(s) with no count or sample size nearby, e.g. 100%. Write rates as k/n.
README.md:124: warning W202: compares rates with no interval, test, or other uncertainty statement
README.md:41: info I203: promotional wording: "exciting". Let the numbers carry it.
...
11 error(s), 7 warning(s), 6 note(s)
```

## How it works

```mermaid
flowchart LR
    W["Writeup<br/>every .md and .tex file<br/>in the repository"] --> C1
    R["Results (optional)<br/>JSON, JSONL, CSV<br/>or Inspect logs"] --> C2
    subgraph evallint
        C1["<b>Writeup checks</b><br/>rates with no count<br/>comparisons, no interval<br/>missing cited files<br/>dead LaTeX refs<br/>unbacked determinism"]
        C2["<b>Results checks</b><br/>groups too small for a rate<br/>table numbers the data<br/>cannot reproduce<br/>sample sizes that do not<br/>match the file cited"]
    end
    C1 --> F["Findings<br/>file, line, code, message"]
    C2 --> F
    F --> T["Terminal"]
    F --> J["JSON"]
    F --> G["Pull request annotations"]
    F --> X{"Any errors?<br/>(or warnings, with --strict)"}
    X -- yes --> E1["exit 1: the build fails"]
    X -- no --> E0["exit 0"]
```

## What it changed in the repository it came from

evallint was written while reviewing [vulnscan](https://github.com/RemleyGHooker/vulnscan). Run on that repository before and after the fixes it pointed to:

![evallint findings on vulnscan before and after the December 2026 fixes](docs/img/vulnscan_before_after.png)

The warnings that went away were rates printed without counts and comparisons without intervals. The errors that went away were references to things that did not exist. The six errors that remain are all the same kind: the writeup names pilot result files that have not been committed, which is a true statement about that repository and stays flagged until they are.

The chart was counted with evallint 0.8.6. Rerun with 0.8.8 on Dec 27, the after commit (6947098) gives 6 errors, 0 warnings and 1 note: 0.8.7 stopped I204 reading a table's Before column, which removed one of the two notes. The other note is a promotional heading in vulnscan's usage guide, reworded on Dec 24, so vulnscan's main (58572c6) gives 6 errors, 0 warnings and 0 notes.

## Install

```
pip install git+https://github.com/RemleyGHooker/evallint
```

No dependencies unless you read Inspect logs. Python 3.10 or newer; the tests run on GitHub on 3.10, 3.11, 3.12 and 3.13.

Install from GitHub, not from PyPI: an unrelated package already uses the name `evallint` there, so a bare `pip install evallint` gets the wrong tool.

## Use

Lint the writeups in a repository (every `.md` and `.tex` file):

```
evallint path/to/repo
```

Also check the writeup against the results it reports:

```
evallint . --results runs/manifest.json --group-by intended_class
```

A results file is JSON, JSONL, or CSV with one record per sample: a field naming the category and one or more true/false outcome fields. JSON may be a plain list, or an object holding the list under `samples`, `records`, `results`, `rows` or `data`; W302 looks at the object's other fields, and at the first record, for a field whose name mentions the model and one that mentions a date or time. It checks names, not values.

Or read [Inspect](https://inspect.aisi.org.uk/) logs directly:

```
pip install 'evallint[inspect] @ git+https://github.com/RemleyGHooker/evallint'
evallint . --inspect-logs logs --group-by vulnerability_class
```

Each scorer becomes an outcome (`score:match`). `--group-by` takes a sample metadata key, `task`, or `model`. Only clean pass/fail scores are counted; errored samples and partial-credit scores are left out and reported.

evallint only reads files: it calls no model and needs no API key or network (checked Dec 24 from a fresh clone, network blocked and tokenizer cache empty: a plain run on vulnscan, a self-lint and an `--inspect-logs` run on stand-in Inspect logs all finished and wrote no tokenizer file).

## Checks

Info findings are listed as `info` in text and JSON output, counted as notes in the summary line (`0 error(s), 0 warning(s), 1 note(s)`), and become `notice` annotations with `--format github`. They never fail a run.

| Code | Severity | What it catches |
|---|---|---|
| E101 | error | The writeup cites a file (data, figure, manifest) that is not in the repository. |
| E102 | error | The cited file exists on your machine but is not committed to git. |
| E103 | error | A LaTeX `\ref` (or `\autoref`, `\cref`, `\eqref`) points at a label defined in no `.tex` file, so it prints as `??`. |
| E300 | error | A results file could not be read, holds no sample records, or has no true/false outcome fields; or an `--inspect-logs` directory could not be read, holds no logs, or has a log with no pass/fail-scored samples. |
| E303 | error | A number in a results table cannot be reproduced as k/n from the results files. |
| E306 | error | The writeup states a sample size (`N=50`, `50 samples`) on a line that cites a results file, and that file holds a different number of scored records. A per-group size counts as correct. Only files passed with `--results` are checked, and a line that names two results files is skipped. |
| W201 | warning | Rates reported with no count or sample size nearby. |
| W202 | warning | Rates compared ("drops", "outperforms") with no interval or test. |
| W301 | warning | A category has fewer than `--min-n` samples (default 30). |
| W302 | warning | The results file records no model ID or no run date. |
| W305 | warning | An Inspect log's status is not `success`, so its rates cover only part of the run. |
| I104 | info | A LaTeX figure or table has a label that the text never references. |
| I203 | info | Promotional wording. |
| I204 | info | Says runs are deterministic, seeded or exactly reproducible, and the file never says what pins them. |
| I304 | info | Samples in an Inspect log left out of the counts (errored, unscored, or not pass/fail). |

I204 is deliberately narrow. Plain "reproducible" does not trigger it, since explaining how to rerun something is fine. "Deterministic" counts only in a sentence about runs or their outputs, so a deterministic function or rule is left alone, and so is "not deterministic". Any mention in the file of a seed value, temperature 0, a cache or a scripted stand-in clears it. Since 0.8.7 it skips the cells of a Markdown table column headed Before, Old or Was, which quote past wording rather than make a claim; the other columns and the prose around the table are read as before. It exists because a paper I audited said "deterministic run manifests" for a pipeline whose seed option was recorded and never used.

With `--results` or `--inspect-logs`, it also prints every count with its rate and 95% Wilson interval, ready to paste.

Under that table it says what it would take to clear every small-sample warning: for each results source, the groups below `--min-n`, how many samples each has, and how many more it needs. The same numbers are in the JSON output as `samples_needed`.

To silence one finding where it occurs, put a comment on that line or the line above:

```
<!-- evallint: ignore W201 -->
Detection fell from 100% to 17%.
```

Leave the code off to silence everything on that line. `<!-- evallint: ignore-file I203 -->` applies to the whole file. In LaTeX, use `% evallint: ignore E101`.

Options:

| Option | What it does |
|---|---|
| `root` | The repository to lint (default: the current directory). Every path the writeups cite is resolved from here. |
| `--results FILE ...` | Results files to check the writeup against. |
| `--inspect-logs DIR` | A directory of Inspect logs to read as results. Needs the `inspect` extra (see Install). |
| `--group-by FIELD` | The record field that names the category. Without it, every record is one group called `all`. |
| `--outcome FIELD ...` | Which true/false fields to count. Default: every true/false field. |
| `--min-n N` | Group size below which W301 fires (default 30). |
| `--ignore CODE ...` | Skip these checks everywhere. |
| `--strict` | Fail on warnings as well as errors. |
| `--version` | Print the version and exit, to check which evallint you have (`pip install evallint` gets an unrelated package). |
| `--format text\|json\|github` | `json` for machines, `github` for pull request annotations. |

Exit status is 0 when there are no errors (notes and warnings alone do not fail), 1 when there are errors or, with `--strict`, warnings, and 2 when `--inspect-logs` is used without inspect-ai installed. So it can run in CI.

`--format json` prints one object with three keys: `findings` (a list, each with `code`, `severity`, `file`, `line` and `message`; `line` is 0 for a finding about a results file), `counts` (per results file, per group, per outcome, `[k, n]`) and `samples_needed`.

## In GitHub Actions

`--format github` prints each finding as an annotation, so it appears on the pull request next to the line it is about:

```yaml
name: evallint
on: [pull_request]
jobs:
  lint:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: "3.12"
      - run: pip install git+https://github.com/RemleyGHooker/evallint
      - run: evallint . --format github
```

The job fails when there are errors. Add `--strict` to fail on warnings too.

The example installs whatever is on `main`, so a new or stricter rule can start failing your job without a change on your side. To avoid that, pin a commit, as in `pip install git+https://github.com/RemleyGHooker/evallint@eb3a5cf` (0.8.8); ctxsqueeze and chekhov-subtext pin it that way.

This repository's own CI runs that example as written on every push (job `readme-example`), installing the pushed commit from GitHub, and checks that a small repo with one missing results file gets one `::error` line and exit status 1. Whether GitHub then draws those lines as comments on a pull request has not been checked here.

## Limits

- The text checks are heuristics on prose. They will miss things and sometimes flag a sentence that is fine. Use `--ignore` freely.
- E303 only reads markdown and LaTeX table rows. It does not read numbers out of figures.
- The Inspect reader has only been tested on logs from Inspect's built-in fake model, on inspect-ai 0.3.294.
- It checks reporting, not science. A repo that passes can still be wrong.
- It does not check that a field name quoted in a writeup exists in the results file, or means what its name says. [docs/ideas.md](docs/ideas.md) sketches the first check and why the second is out of reach.

## Fixed recently

How W201 reads a paragraph since 0.8.6. The two skip steps are the 0.8.5 and 0.8.6 fixes:

```mermaid
flowchart LR
    P["paragraph<br/>(fenced code blocks skipped)"] --> C["skip inline code<br/>(0.8.6)"]
    C --> U["skip link targets,<br/>image sources, URLs (0.8.5)"]
    U --> R{"a percentage, or a decimal<br/>next to a rate word?"}
    R -->|no| OK["nothing reported"]
    R -->|yes| N{"a count or sample size<br/>in the same paragraph?"}
    N -->|yes| OK
    N -->|no| W["W201 warning"]
```

How I204 reads a file since 0.8.7. The table step is the 0.8.7 fix; 0.8.8 keeps escaped pipes inside their cell:

```mermaid
flowchart LR
    F["file"] --> E{"says what pins runs?<br/>seed value, temperature 0,<br/>cache, scripted stand-in"}
    E -->|yes| OK["nothing reported"]
    E -->|no| B["blank table columns headed<br/>Before, Old or Was (0.8.7)"]
    B --> S{"a sentence claims<br/>deterministic, seeded or<br/>exactly reproducible runs?"}
    S -->|"no, or negated"| OK
    S -->|yes| I["I204 note,<br/>one per paragraph"]
```

| Version | Before | After |
|---|---|---|
| 0.8.8 | A table cell holding an escaped pipe (`a \| b`) was split in two, which shifted the columns, so I204 could skip the wrong one | Cells split only on unescaped pipes; tested with a Before column to the right of such a cell |
| 0.8.7 | I204 flagged "deterministic" in the Before column of vulnscan's table of December changes, a quote of the old wording in a file that says samples are not repeatable | I204 skips table columns headed Before, Old or Was; the same words in another column or in prose still get the note (tested) |
| 0.8.6 | W201 read numbers inside inline code as rates: a README options row giving a default of `0.75 0.5 0.25 0.1` next to the word rate was flagged | Inline code spans are skipped before W201 and W202 look for rates; the same numbers in plain text still warn (both cases are tested) |
| 0.8.1 | A version number such as 0.10.0 in a changelog heading was read as a rate and reported under W201 | Version numbers are no longer read as rates |
| 0.8.3 | An object holding records under `records`, `results`, `rows` or `data` got an error saying the list must be under `samples`; a results file with nothing to count printed an empty "Counts from" heading | The error names all five keys; the empty heading is gone; this README's options, exit statuses and JSON keys were checked against the tool |
| 0.8.5 | W201 read percent-encoded characters inside links as rates: a shields.io badge URL with an encoded plus sign was flagged as a rate with no count | Link targets, image sources and bare URLs are skipped before W201 looks for rates; prose percentages are still checked |
| 0.8.4 | There was no way to ask which evallint was installed, which matters because `pip install evallint` installs an unrelated package of the same name | `evallint --version` prints this package's version |
| README, Dec 17 | The options table left out the `root` argument; the E300 row named two of its causes, not all six; info findings were called notes in one place and info in another with no word on why | Every option in `--help` is in the table (a test now checks it), the E300 row lists every cause the code reports, and one sentence above the Checks table says how info findings appear in each format |
| CI, Dec 15 | The `--format github` example above had never been run inside GitHub Actions | CI runs it on every push, plus a check of the annotation line and exit status on a repo with one known error |
| README, Dec 14 | The Inspect install line, `pip install 'evallint[inspect]'`, installed the unrelated `evallint` 0.17.0 from PyPI | It installs from this repository |

## Develop

```
pip install -e .
python -m unittest discover -s tests -v
```

The Inspect tests are skipped when inspect-ai is not installed. When it is, they run its built-in fake model, which fetches a tokenizer file from the network the first time.

MIT license.
