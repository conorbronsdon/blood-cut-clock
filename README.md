<div align="center">

# Blood Cut Clock

Check a video edit plan for misplaced audio samples and split captions.

[![GitHub stars](https://img.shields.io/github/stars/conorbronsdon/blood-cut-clock?style=social)](https://github.com/conorbronsdon/blood-cut-clock/stargazers)
[![MIT license](https://img.shields.io/badge/license-MIT-ff443e?style=flat-square)](LICENSE)
[![Podcast](https://img.shields.io/badge/Podcast-Chain_of_Thought-purple?style=flat-square)](https://chainofthought.show/?utm_source=github&utm_medium=referral&utm_campaign=repo-readme&utm_content=blood-cut-clock)
[![X](https://img.shields.io/badge/X-@ConorBronsdon-black?style=flat-square&logo=x)](https://x.com/ConorBronsdon?utm_source=github&utm_medium=referral&utm_campaign=repo-readme&utm_content=blood-cut-clock)

<picture>
  <source media="(prefers-reduced-motion: reduce)" srcset="docs/social-preview.png">
  <img alt="Blood Cut Clock. A red clock sweeps across a sliced audio waveform." src="docs/banner.gif" width="100%">
</picture>

</div>

If you build video editing tools, you can check the arithmetic before rendering. Send a batch of proposed cuts, audio spans and caption fragments as JSON. The [Blood](https://github.com/anomalyco/blood) CLI prints `ok` or the first mismatch for each plan. It runs locally without opening media or making network requests.

## Try a one-sample error

From a checkout on Ubuntu 24.04 x86-64, use [Blood 0.0.20](https://github.com/anomalyco/blood/releases/tag/v0.0.20) with its matching `std-store` and Clang 18. The [Linux setup](docs/setup.md) includes the archive checksum.

```sh
blood build -o cut-clock
./cut-clock < example.json
```

```text
ok
audio mismatch at 1
```

Both plans in [example.json](example.json) remove frame 2 from a seven-frame video at 30000/1001 fps. The caption spanning frames [1, 6) becomes [1, 2) and [2, 5). Each interval includes its start and excludes its end.

| Second audio span | Start | End | Samples |
| --- | ---: | ---: | ---: |
| Source | 4805 | 11211 | 6406 |
| Correct output | 3203 | 9610 | 6407 |
| Deliberate error | 3204 | 9610 | 6406 |

The second plan starts one sample late. Rounding the length of each span independently misses the extra sample. Round the endpoints on the output clock instead.

**Use `--strict` to gate a build.** By default a successful exit means the checker processed the batch, even if a mapping is wrong. [See a shell example](docs/setup.md#check-a-batch).

## CI and JSON diagnostics

```sh
./cut-clock --strict --json < example.json
```

```jsonl
{"version":1,"plan":0,"code":"ok","row":-1}
{"version":1,"plan":1,"code":"audio_mismatch","row":1}
```

This example deliberately exits with status 1. The flags work independently.

- `--strict` exits 0 for a valid nonempty batch, 1 for mapping errors and 2 for invalid timelines or an empty batch. All decoded plans run in order and the highest status wins.
- `--json` prints one JSON object per plan. It changes only the output format. An empty batch has no records and prints `empty batch` to stderr instead. An unknown argument, malformed UTF-8 or a decoding failure exits 2 in either format without printing any plan records.

Version 1 uses zero-based plan and row indices. A row of -1 means the verdict applies to the entire plan. A missing or extra row points to the first missing or unexpected position.

| Status in strict mode | Codes |
| --- | --- |
| 0 | `ok` |
| 1 | `audio_mismatch`, `caption_mismatch`, `missing_audio`, `extra_audio`, `missing_fragment`, `extra_fragment` |
| 2 | `invalid_clock`, `clock_overflow`, `invalid_caption`, `invalid_cuts`, `empty_timeline` |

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

The CLI prints one verdict per decoded plan in input order, stopping at its first discrepancy. Row indices start at zero. By default an empty batch prints `empty batch` on stdout. A decode error fails the batch. See [CI and JSON diagnostics](#ci-and-json-diagnostics) for flag behavior. The entire input must fit in memory.

This checks timing geometry only. It cannot verify which frames were actually cut, detect missing captions outside the supplied plans, measure playback sync or approve a release.

## Check audio joins and captions

A plan often splits the sound where the camera changes, though the sound itself continues. Use `joins` to check that those pieces still touch, and that captions stay in order inside their section.

```sh
./cut-clock joins < joins.json
```

```text
ok
gap at 2
caption mismatch at 1
```

Each plan in [joins.json](joins.json) places three four-frame pieces at 30000/1001 fps. The second plan rounds each length separately, so its middle piece is 6406 samples instead of 6407 and stops one sample short. To avoid this, round both ends of a piece and subtract. The third plan starts a caption 1 ms before the previous one ends.

Send a nonempty JSON array of plans. Every plan needs all three arrays. Any of them may be empty, but not both pieces and cues.

| Field | Meaning |
| --- | --- |
| pieces | Placed sound on one track, in order. Each row gives at and len in 48 kHz samples. Set joined to true if the sound continues straight from the previous row, so at must equal the previous at plus len. The first row must be false |
| sections | Spans in whole milliseconds with start and end. The end is excluded. Their order and any overlap are not checked |
| cues | Caption spans in whole milliseconds. Each must be nonempty, start at or after the previous end and fit inside one section |

Each plan prints one line with its first problem. Pieces are checked first, then sections, then cues. Rows start at zero.

| Line | Meaning |
| --- | --- |
| ok | No problem found |
| gap at K, overlap at K | Joined piece K starts after or before the previous piece ends |
| caption mismatch at K | Cue K is empty, too early or not inside one section |
| invalid pieces at K | Negative at, len below 1, a joined first row, or an end past the signed 64-bit limit |
| invalid sections at K | Negative start, or an end that is not after the start |
| empty plan | No pieces and no cues |

Exit 0 only means the batch was processed. Require one `ok` line per plan. An empty batch prints `empty batch`. Input that cannot be decoded exits 2 without printing any verdicts. `joins` does not support `--strict` or `--json` yet. Using them together prints usage and exits 2.

This checks the numbers you send, not the media. It cannot tell whether a row should have been marked joined, and it ignores gaps and overlaps at rows that are not. Pieces placed end to end can all touch and still drift from the picture. A caption can also move into free space without being noticed. This is a correctness check and makes no claim about speed.

## Verify

Run `bash verify.sh` with Python 3.12 available. It checks and lints Blood, runs native tests, builds the CLI, compares the output of both examples and runs the Python standard-library suite. The independent oracle enumerates surviving frames and uses exact fractions across six rates. Negative controls move individual frames or samples and change offsets, adjustments, counts and cut boundaries. For joins, the tests predict each verdict from exact frame positions at the same six rates, then move single samples and captions by 1 ms.

The [GitHub Actions workflow](.github/workflows/verify.yml) calls the same script on pull requests and pushes to `main`. It checks the Blood archive against a pinned SHA-256 before extraction.

See [contributing](CONTRIBUTING.md) for how to report a discrepancy, [agent instructions](AGENTS.md) for the verification commands and [artwork](docs/art.md) to regenerate the banner.

## About

Built by [Conor Bronsdon](https://conorbronsdon.com/?utm_source=github&utm_medium=referral&utm_campaign=repo-readme&utm_content=blood-cut-clock) · [Chain of Thought](https://chainofthought.show/?utm_source=github&utm_medium=referral&utm_campaign=repo-readme&utm_content=blood-cut-clock) · [GitHub](https://github.com/conorbronsdon?utm_source=github&utm_medium=referral&utm_campaign=repo-readme&utm_content=blood-cut-clock) · [X](https://x.com/ConorBronsdon?utm_source=github&utm_medium=referral&utm_campaign=repo-readme&utm_content=blood-cut-clock) · [LinkedIn](https://www.linkedin.com/in/conorbronsdon/?utm_source=github&utm_medium=referral&utm_campaign=repo-readme&utm_content=blood-cut-clock)

---

## Disclaimer

*This is an independent personal project, not affiliated with, sponsored by, or endorsed by any company. All views expressed are my own.*

## License

[MIT](LICENSE)
