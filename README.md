# evallint

A linter for eval writeups. It catches the reporting mistakes a careful reviewer catches in the first five minutes, before the reviewer does.

It came out of an audit of my own research repo, which had every one of these in it.

```
$ evallint .
README.md:120: error E101: references `runs/aggregate_50_all_llm.json`, which does not exist in the repository
README.md:124: warning W201: reports 15 rate(s) with no count or sample size nearby, e.g. 100%. Write rates as k/n.
README.md:124: warning W202: compares rates with no interval, test, or other uncertainty statement
README.md:41: info I203: promotional wording: "exciting". Let the numbers carry it.

11 error(s), 7 warning(s), 3 note(s)
```

## Install

```
pip install git+https://github.com/RemleyGHooker/evallint
```

No dependencies. Python 3.10+.

## Use

Lint the writeups in a repository (every `.md` and `.tex` file):

```
evallint path/to/repo
```

Also check the writeup against the results it reports:

```
evallint . --results runs/manifest.json --group-by intended_class
```

A results file is JSON, JSONL, or CSV with one record per sample: a field naming the category and one or more true/false outcome fields. JSON may be a plain list or an object with a `samples` list.

## Checks

| Code | Severity | What it catches |
|---|---|---|
| E101 | error | The writeup cites a file (data, figure, manifest) that is not in the repository. |
| E102 | error | The cited file exists on your machine but is not committed to git. |
| E303 | error | A number in a results table cannot be reproduced as k/n from the results files. |
| E300 | error | A results file could not be read or has no outcome fields. |
| W201 | warning | Rates reported with no count or sample size nearby. |
| W202 | warning | Rates compared ("drops", "outperforms") with no interval or test. |
| W301 | warning | A category has fewer than `--min-n` samples (default 30). |
| W302 | warning | The results file records no model ID or no run date. |
| I203 | info | Promotional wording. |

With `--results`, it also prints every count with its rate and 95% Wilson interval, ready to paste.

To silence one finding where it occurs, put a comment on that line or the line above:

```
<!-- evallint: ignore W201 -->
Detection fell from 100% to 17%.
```

Leave the code off to silence everything on that line. `<!-- evallint: ignore-file I203 -->` applies to the whole file. In LaTeX, use `% evallint: ignore E101`.

Options: `--ignore CODE ...` to skip checks, `--strict` to fail on warnings, `--format json` for machines. Exit status is 1 when there are errors, so it can run in CI.

## Limits

- The text checks are heuristics on prose. They will miss things and sometimes flag a sentence that is fine. Use `--ignore` freely.
- E303 only reads markdown and LaTeX table rows. It does not read numbers out of figures.
- It checks reporting, not science. A repo that passes can still be wrong.

## Develop

```
pip install -e .
python -m unittest discover -s tests -v
```

MIT license.
