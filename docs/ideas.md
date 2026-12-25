# Ideas not built yet

Design notes for checks evallint does not have. Nothing here changes how evallint behaves today.

## A writeup that names a results field the file does not have

Proposed Dec 22, 2026. Not implemented.

### The failure

A writeup quotes a number and names the field it came from, and the name is wrong in one of two ways:

1. The field does not exist in the results file (renamed, misspelled, or from an older version of the tool).
2. The field exists but does not count what its name says.

The second kind turned up in vulnscan on Dec 22. Its aggregator writes `raw_error_rows` and `raw_error_row_rate`, but `raw_error_rows` holds the number of samples with an error, not rows. Each context-isolation sample has four condition rows, so on a test file with one failed sample out of two (8 rows), the rate came out as 1/8 while 4 of the 8 rows were affected. Nothing in the repo had cited the field yet. Had a writeup said "the error-row rate was 1/8", every check evallint has today would have passed it.

### What evallint could check cheaply

Only the first kind. The second needs to know what a field is supposed to mean, which a linter cannot read from a name.

```mermaid
flowchart LR
    W["writeup line that<br/>cites a results file"] --> F["field names in<br/>backticks on that line"]
    F --> K{"key present in<br/>the cited file?"}
    K -->|yes| OK["nothing reported"]
    K -->|no| N["new warning:<br/>field not in file"]
```

- Look only at lines that already cite a results file passed with `--results` (the same lines E306 reads), so a backticked word elsewhere in the README is never checked.
- Collect the keys of the file: every key at any depth for JSON, the header row for CSV, the keys of the first record for JSONL.
- Report a backticked name that looks like a field (lowercase, underscores, no spaces, no slash, no dot-file extension) and is not among those keys.

### Example

`results.json`:

```json
{"error_rates_and_exclusions": {"raw_condition_rows": 8, "excluded_for_errors": 4}}
```

`README.md`, one line:

```text
Per results.json, `excluded_for_error` rows were dropped.
```

The proposed check would report `excluded_for_error` (the file has `excluded_for_errors`).

### Risks

- Backticked option names, function names and file names on the same line. The pattern above skips names with dots or slashes and could also skip anything starting with `--`, but it will still flag a function name. That is why this would be a warning, and why it only reads lines that cite a results file.
- Results files written by other tools can be large. Collecting keys means one pass over the file, which evallint already makes for E306.

### What it would not do

It would not catch `raw_error_rows`. That field exists; it just means something else. Only a test of the code that writes it can catch that, which is how it was found.

## I204 on a word quoted as past wording

Written Dec 24, 2026. The first option below was built in 0.8.7 (Dec 25), for I204 only; the message wording is unchanged.

### What happened

evallint 0.8.6 on vulnscan (4ea2585) gives an I204 note at README.md line 180. The word "deterministic" there sits in the Before column of a table of December changes: the row says the seed used to be described as making runs deterministic, and the After column says it is now stated plainly as recorded with no effect. Line 83 of the same file says samples are not repeatable. So the note is a false positive. <!-- evallint: ignore I204 -->

### The tempting fix, and why not

The note's message ends "State it, or say runs vary", which reads as if a file that says runs vary would clear I204. Clearing the whole file on a phrase like "not repeatable" would fix this case, but it would also hide the case I204 is most worth having for: a writeup that claims "deterministic" in one place and admits "runs vary" in another. That is a contradiction a reader should hear about, so the file-wide clearance is not worth it. <!-- evallint: ignore I204 -->

### What would be worth trying instead

- Skip a table cell whose column header is "Before" (or "Old", "Was"), the way fenced code and inline code are skipped. Narrow, and the same skip would help W201 and W202 on before-and-after tables.
- Reword the message's ending to "State it, or replace the claim with one that says runs vary", so it does not suggest that adding a sentence elsewhere clears it.

Until then, a single line can be silenced with `<!-- evallint: ignore I204 -->`, which is tested.
