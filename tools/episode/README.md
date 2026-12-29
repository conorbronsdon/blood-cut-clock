# Whole-episode adapter

Check that every expected caption has a timing verdict. Supply IDs from an independent source such as a subtitle export. If you derive them from the captions under test, a missing caption could go unnoticed.

The episode shares one clock, cut list and audio map. The adapter splits it into one [native plan](../../README.md#input-and-output) per caption and reports a verdict per ID. It uses the Python 3.12 standard library and a local build of Cut Clock. Use trusted inputs and a trusted checkout.

## Input

One JSON object with exactly these keys: `frames`, `num`, `den`, `cuts`, `audio`, `expected_ids`, `captions`. See [example.json](example.json).

- `expected_ids` lists 1 to 10,000 unique printable strings of at most 200 characters each, with no surrounding whitespace. IDs are exact and case-sensitive.
- `captions` is a list of `{id, caption, fragments}`. Its IDs must equal the manifest exactly. Duplicate, extra and missing IDs are errors.
- Include a caption even when a cut removes it completely. Give it an empty `fragments` array.
- Every number is a plain JSON integer in signed 64-bit range. Booleans, floats, `NaN`, `Infinity` and out-of-range values are rejected.
- Duplicate JSON keys, unknown keys, and malformed or extra-keyed rows are rejected. Input is capped at 16 MiB.
- Cut Clock still checks the timing geometry. The adapter checks structure and the ID set.

## Run

Build the native binary at the repo root, for example in CI, then run from the repo root:

```sh
blood build -o cut-clock
python3 -I tools/episode/episode.py tools/episode/example.json
```

The example returns both IDs in manifest order, even though the input captions appear in reverse order.

```json
{"ok": true, "results": [{"id": "cap-b", "code": "ok", "row": -1}, {"id": "cap-a", "code": "ok", "row": -1}]}
```

Use `-` in place of a filename to read UTF-8 JSON on stdin. The adapter uses only the fixed, repo-relative `cut-clock` (`cut-clock.exe` on Windows). The path never comes from input, and a binary that resolves outside the repo is refused.

Plans go to `cut-clock --strict --json` in batches capped at 64 plans and 4 MiB, with a 30-second timeout per batch. A single plan must fit within that byte limit. Each [diagnostic](../../README.md#ci-and-json-diagnostics) maps to its manifest ID by position. Shared cuts and audio repeat in every serialized plan, so long manifests can take time.

| Exit | Meaning |
| ---: | --- |
| 0 | Every caption is `ok` |
| 1 | Complete report with at least one non-`ok` code, including invalid timelines |
| 2 | Input or native failure before a report, or an internal or output error |

## Fail-closed rules

The whole run fails, with no partial results, if native output has any of these problems:

- Truncated, with no final newline.
- Wrong record count.
- Malformed UTF-8 or JSON.
- Duplicate or extra keys.
- A plan index out of order.
- An unknown code.
- A row inconsistent with its code.
- Non-empty stderr.
- An exit status that differs from the worst code.

Timeouts and spawn errors fail the run too. The adapter prepares the whole report before writing to stdout. A broken output stream can truncate a write. Accept a result only with a complete JSON report and exit status 0 or 1. Only 0 means the episode passed.

## Test

```sh
bash verify.sh
```

The tests include planted failures, fail-closed parsing cases and runs against the real built binary. A missing binary is a test error, not a skip. Build it first.
