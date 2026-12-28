# Blood cut clock

Check caption and audio timing after removing video frames. The native CLI walks the retained spans once per plan. It uses integer clocks and needs no media files, network access or Python at runtime.

## Try a one-sample error

Use [Blood 0.0.20](https://github.com/anomalyco/blood/releases/tag/v0.0.20) with its matching std-store and Clang 18. Tested on Ubuntu 24.04 x86-64 under WSL2.

```sh
blood build -o cut-clock
./cut-clock < example.json
```

```text
ok
audio mismatch at 1
```

The [example](example.json) removes frame 2 from seven frames at 30000/1001 fps. A caption spanning frames [1,6) splits into output fragments [1,2) and [2,5). The second audio span needs **one extra sample**. It starts at sample 3203 on the output clock. The second plan deliberately claims 3204.

## Input and output

Send a nonempty JSON array of trusted plans on stdin. Use an empty cuts array for an unedited program. Each plan carries one original caption and the claimed audio and caption mappings. Repeat a plan for another caption. All intervals are half-open. All numeric inputs are signed 64-bit integers.

| Field | Meaning |
| --- | --- |
| frames | Positive original frame count |
| num, den | Frames per second as a fraction. Numerator 1–60000, denominator 1–1001, at least one audio sample per frame |
| cuts | Sorted, nonoverlapping removed frame spans with start and end. Adjacent cuts are valid. Some content must remain |
| caption | Original nonempty frame span inside the program |
| audio | One row per retained span in order. Each row gives source and result spans in 48 kHz samples, and adjustment equal to result length minus source length |
| fragments | Ordered caption intersections with retained spans. Each row gives source and result spans in frames, plus offset from the original caption start in source frames. A removed caption has no fragments |

Round each absolute sample boundary to the nearest integer, with exact halves rounded up. Rounding the lengths individually can accumulate drift. The checker rejects clocks without room for one more full block of 48000 × den samples in signed arithmetic.

The CLI prints one verdict per decoded plan in input order, stopping at its first discrepancy. Row indices start at zero. An empty batch prints `empty batch`. A successful process exit only means the batch was processed. Check for one `ok` per plan. A decode error fails the batch. The entire input must fit in memory.

This checks timing geometry only. It cannot verify which frames were actually cut, detect missing captions outside the supplied plans, measure playback sync or approve a release.

## Verify

GitHub Actions runs the same verification on every pull request and push to `main` on Ubuntu 24.04. The workflow checks the Blood release archive against a pinned SHA-256 before extraction.

Run `bash verify.sh` with Python 3.12 available. It checks and lints Blood, runs native tests, builds the CLI, compares the example output and runs the Python standard-library suite. The independent oracle enumerates surviving frames and uses exact fractions across six rates. Negative controls move individual frames or samples and change offsets, adjustments, counts and cut boundaries.
