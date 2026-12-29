# Check a sponsor schedule

Check an entire episode for missing, repeated or unexpected sponsor reads, overlaps and insufficient spacing. Use final timeline positions after edits. The checker compares measurements only. It cannot identify a sponsor from audio, inspect the spoken content or verify a contract.

Build with [Blood 0.0.20 and Clang 18](../../docs/setup.md) on Linux. In this directory, run

```sh
blood build -o schedule
./schedule <<'JSON'
[{
  "duration_ms": 90000, "window_start": 10000, "window_end": 80000,
  "min_ms": 10000, "max_ms": 20000, "min_gap_ms": 5000,
  "expected": [101, 102],
  "reads": [
    {"id": 101, "start": 10000, "end": 25000},
    {"id": 102, "start": 30000, "end": 45000}
  ]
}]
JSON
```

The result is `ok`. Change the second start to 29999 and the checker prints `separation violation between reads 0 and 1`.

## Input and output

Supply a JSON array of 1 to 256 trusted plans on stdin. The whole input, including whitespace, must fit in 1 MiB (1,048,576 bytes). All numbers are signed 64-bit integers. Times are in milliseconds. Intervals include their start and exclude their end.

| Field | Meaning |
| --- | --- |
| duration_ms | Final episode length from 1 to 86,400,000 |
| window_start, window_end | One nonempty allowed window within the episode |
| min_ms, max_ms | Inclusive read duration limits, with 1 ≤ minimum ≤ maximum |
| min_gap_ms | Minimum separation between any pair, from 0 to the episode length. Zero permits adjacent reads |
| expected | Between 1 and 64 unique placement IDs from an independent manifest. Give separate reads by the same sponsor distinct IDs |
| reads | Up to 64 observed placements, in any order, each with an ID in `id` and endpoints in `start` and `end` |

Output follows plan order. For each plan the first applicable verdict wins, in this order.

1. Invalid policy, including duplicate expected IDs or either list exceeding 64.
2. Duplicate observed ID.
3. Unexpected ID.
4. Missing placement in expected list order.
5. Endpoint outside the window.
6. Empty, reversed, too short or too long a read.
7. Collision between any pair.
8. Separation below the minimum between any pair.
9. `ok`.

Indices refer to the original zero-based input order, even for unsorted reads. Pair checks use the first pair by increasing index, then increasing partner index. Testing every pair takes quadratic time with at most 2,016 pairs per plan. Time subtraction only happens after all endpoints are inside the bounded window.

A zero exit code alone does not mean the plans passed. Require a successful exit and exactly one `ok` line per submitted plan. An empty array produces `empty batch`. A JSON decode error fails the batch. The checker enforces the byte limit as it reads and checks the plan count after decoding. Exceeding either limit returns status 2 with a message on stderr and no verdicts.

## Verification

Run `bash verify.sh` here with Python 3.12 available. It checks, lints, tests and builds the Blood program, compares [36 synthetic plans](cases.json) with [exact verdicts](expected.txt) and runs the generated schedule checks in [test_schedule.py](test_schedule.py).

The Python oracle represents short synthetic reads as sets of occupied milliseconds. It checks collisions by set intersection and spacing by the nearest pair of occupied milliseconds. It covers both 64- and 65-placement lists, shuffled observations, one-millisecond changes and signed integer extremes. Planted wrong, extra and missing verdicts exercise the comparison itself.
