# Changelog

## Tests, 2026-12-29
- New test: the README's GitHub Actions example has the same steps as the `readme-example` CI job (actions, Python version and the `evallint` command), apart from the install line, where CI installs the pushed commit. The README says CI runs that example as written; until now nothing checked that the two stayed in step. Checked by adding `--strict` to the README's command and, separately, by changing its Python version; each made it fail.

## Docs, 2026-12-28
- README overview diagram: the exit step said only "Any errors?", but `--strict` also fails on warnings. It now says so. Checked by running a one-warning file: exit 0 without `--strict`, 1 with it. The other two diagrams (how W201 reads a paragraph, how I204 reads a file) were rendered and still match core.py.

## Tests, 2026-12-27
- New test: each row of the README rules table has the severity core.py gives that code, and there are 15 rows. The existing test already checked the codes and their order. Checked by deleting the I203 row and by changing W305's severity in the README; each made it fail.

## Docs, 2026-12-27
- README and docs/img/make_figures.py: the before-and-after chart was counted with 0.8.6, and rerunning it now gives one note fewer on the after commit (6947098: 6/0/1 with 0.8.8, since 0.8.7 skips a table's Before column for I204). Both now say so, and give vulnscan main 58572c6 as 6/0/0. The before commit (26282bc) still gives 11/7/6 and the same four quoted lines with 0.8.8. The chart image is unchanged, since it records the 0.8.6 counts.

## Docs, 2026-12-26
- README, In GitHub Actions: says the example installs `main`, so a new rule can fail a user's job unannounced, and shows pinning a commit (eb3a5cf, 0.8.8), as ctxsqueeze and chekhov-subtext do.

## 0.8.8, 2026-12-25
- Table cells are split only on pipes that are not escaped, so a cell such as `a \| b` stays one cell and a Before, Old or Was column to its right is still the one I204 skips. This fixes the limit noted under 0.8.7. One new test case, written to fail first.

## 0.8.7, 2026-12-25
- README: a diagram of how I204 reads a file, under Fixed recently, rendered to check it.
- I204 skips the cells of a Markdown table column headed Before, Old or Was, since they quote past wording. Other columns, prose and tables without such a header are read as before. Found on vulnscan c3c7e73, README.md line 180; four new test cases. W201 and W202 are unchanged. A cell containing an escaped pipe may be split in the wrong place, which could blank the wrong cell in such a table. (Fixed in 0.8.8.)

## Docs, 2026-12-24
- docs/ideas.md: a design note on an I204 false positive found on vulnscan ("deterministic" quoted in a table's Before column), why a file-wide "runs vary" clearance was rejected, and two narrower options. No code changed. The note's own two paragraphs carry `evallint: ignore I204`, since they quote the word.
- README Use section: says evallint calls no model and needs no API key or network. Checked from a fresh clone of 624af13 with the network blocked and an empty tokenizer cache: a run on vulnscan (6 errors, 0 warnings, 2 notes, exit 1 as expected), a self-lint (0/0/0) and an `--inspect-logs` run on stand-in Inspect logs (exit 0) all finished without writing a tokenizer file. No rule changed.

## Tests, 2026-12-23
- E306: a test that a line citing a committed results file not passed with `--results` is not checked. The README's E306 row now says so, and that a line naming two results files is skipped. No rule changed.

## Docs, 2026-12-22
- docs/ideas.md: a design note, not code, for a warning when a writeup names a results-file field that the file does not have, with the vulnscan case that prompted it. README Limits links to it. No rule changed.

## Docs, 2026-12-19
- README: the overview diagram's two check boxes list one check per line, so the rendered boxes no longer break lines mid-phrase. Checked by rendering with mermaid-cli.

## 0.8.6 (2026-12-18)
- W201 and W202 skip inline code spans, as 0.8.5 skips URLs. Found on ctxsqueeze's README, where an options row with default `0.75 0.5 0.25 0.1` next to the word rate was flagged. Two tests: numbers in code are not rates; the same numbers in plain text still warn.
- README: a diagram of how W201 reads a paragraph, and a "Fixed recently" row.

## Docs, 2026-12-17 (no code change, version stays 0.8.5)
- README checked against `evallint --help` and every code the source reports. The options table gains the `root` argument and notes that `--inspect-logs` needs the `inspect` extra. The E300 row now lists all six causes in `core.py`. A sentence says info findings are `info` in text and JSON, counted as notes in the summary line, and `notice` annotations in GitHub format.
- New test: every option `--help` prints appears in the README options table.
- README: a row in the "Fixed recently" table.

## 0.8.5 (2026-12-16)
- W201 no longer reads URLs as prose. A badge link whose URL held an encoded plus sign was reported as a rate with no count. Markdown link and image targets, `src`/`srcset`/`href` attributes and bare http(s) URLs are now skipped before W201 and W202 look for rates. Found on vulnscan's README. One new test.
- README: a row in the "Fixed recently" table.

## 0.8.4 (2026-12-16)
- New `--version` flag. It prints `evallint 0.8.4` and exits 0. Since `pip install evallint` installs an unrelated package of the same name, this is a quick way to check which one you have. It reads the version from the source, not from installed package metadata, because an older install of either package can leave metadata that does not match the code being run. One new test.
- README: the flag in the options table and a row in the "Fixed recently" table.

## CI, 2026-12-15 (no code change, version stays 0.8.3)
- New CI job `readme-example`: installs the pushed commit with `pip install git+https://...`, runs `evallint . --format github` on this repository as in the README's GitHub Actions example, then runs it on a one-file repo that references a results file that does not exist and checks for exit status 1 and the line `::error file=README.md,line=3,title=evallint E101::`. The output of that second run is printed with its `::` prefix removed, so it does not annotate this repository's runs.
- README: says what the CI job covers and that annotations on a pull request have not been checked; a row in the "Fixed recently" table.

## Docs and CI, 2026-12-14 (no code change, version stays 0.8.3)
- README: the Inspect install line said `pip install 'evallint[inspect]'`, which installs the unrelated `evallint` 0.17.0 from PyPI. It now installs from this repository; checked in a fresh virtual environment (evallint 0.8.3 with inspect-ai 0.3.297). A note says why to install from GitHub, and which Python versions are tested.
- README: a "Fixed recently" table.
- Tests on GitHub run on Python 3.10, 3.11, 3.12 and 3.13, each reporting separately.

## 0.8.3 (2026-12-12)
- Every rule in the README table was triggered with the smallest input that should set it off, through the command line, and the printed message, severity and exit status compared with the README. All 15 codes fire as documented. Three things did not match and are fixed.
- Fix: the E300 message for a JSON object with no record list said the list must be under `samples`. The code accepts `samples`, `records`, `results`, `rows` or `data`, and the message now names all five.
- Fix: a results file with no true/false fields printed an empty "Counts from ..." heading under its E300 error. The heading is now printed only when there is something to count.
- README: the example output showed 4 findings above a total of 21 with nothing marking the gap, and its note count was from an older version. It now has an ellipsis line and the totals the current version prints on that repository (11 errors, 7 warnings, 6 notes). The sentence saying that repository "had every one of these" is gone: it had 6 of the 15 codes (E101, W201, W202, I104, I203, I204).
- README: an options table (`--outcome` and what happens without `--group-by` were undocumented), the three exit statuses, and the keys of the JSON output. Tests pin the JSON keys and the exit statuses.
- Install check: `pip install --no-deps --no-build-isolation -e .` from a clean `git archive` copy works offline and puts `evallint` on the path. `pip install git+https://...` cannot be tested until the repository exists.

## 0.8.2 (2026-12-10)
- Docs and tests only; no check behaves differently. An audit of the README against the code: the code can emit 15 codes, the README table lists the same 15, and 14 had a test. W305 (an Inspect log whose status is not `success`) had none and now has one, made from a real Inspect run that crashes on its second sample.
- E300 has six places it can be raised and one was tested. The three results-file cases (unreadable, no records, no true/false fields), a missing file and a usable file now have tests. W202 has a test for each condition it needs.
- README: a JSON results object may hold its list under `samples`, `records`, `results`, `rows` or `data`, not only `samples`; and W302 checks field names, not values. Both were true of the code and unstated.
- Every example command in the README was run as written in a scratch copy; output, the ignore comment and exit codes matched.

## 0.8.1 (2026-12-10)
- Fix: a version number such as 0.10.0 in a changelog heading was read as a rate and reported under W201. Found when ctxsqueeze reached that version.

## 0.8.0 (2026-12-09)
- New note I204: a writeup says runs are deterministic, seeded, bit-for-bit or exactly reproducible, and the file never says what pins them (a seed value, temperature 0, a cache, a scripted stand-in). Plain "reproducible" does not trigger it, "deterministic" counts only in a sentence about runs or their outputs, and negated claims are left alone.
- Measured before shipping: no findings on evallint, ctxsqueeze or chekhov-subtext; one on the vulnscan paper, the sentence that prompted the check.

## 0.7.2 (2026-12-06)
- Fixed a false positive: a conventional significance threshold (0.05, 0.01, 0.001, 0.10) in a paragraph about p-values is no longer counted as a rate. A measured rate in the same paragraph still is. Found by running the tool on chekhov-subtext's README.

## 0.7.1 (2026-12-06)
- Fixed a false positive: a number in a setting label such as `head@0.75` or `keep=0.25` is no longer counted as a rate without a count. Found by running the tool on ctxsqueeze's README.

## 0.7.0 (2026-12-06)
- After the counts table, a footer lists each group below `--min-n` and how many more samples it needs. Also in JSON output as `samples_needed`.

## 0.6.1 (2026-12-05)
- The checks table in the README is sorted by severity and code.
- New self-check tests: the README must document every finding code the tool can emit, and the tool must report nothing on its own repository.
- Added this changelog.

## 0.6.0 (2026-12-05)
- E306: a stated sample size beside a results file must match the file's record count or one of its group sizes.

## 0.5.0 (2026-12-04)
- `--format github` prints findings as GitHub Actions annotations.

## 0.4.0 (2026-12-04)
- E103 and I104: LaTeX cross-references that point nowhere, and figures or tables the text never references.

## 0.3.0 (2026-12-03)
- `--inspect-logs` reads Inspect logs directly. W305 and I304 report unfinished runs and samples left out.

## 0.2.0 (2026-12-03)
- Inline ignore comments for markdown and LaTeX.

## 0.1.0 (2026-12-02)
- First version: missing and uncommitted files, rates without counts, comparisons without intervals, small groups, missing model and date, table numbers the results cannot reproduce.
