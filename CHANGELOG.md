# Changelog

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
