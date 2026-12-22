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
