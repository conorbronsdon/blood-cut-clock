# Podcast validation prototypes

Five separate Blood packages consume trusted JSON arrays of normalized measurements on standard input. Each returns one line per plan. A zero process exit means processing succeeded. Accept only a nonempty array with exactly one `ok` per plan, a zero process exit and no additional output. Diagnostics refer to zero-based positions. Each plan reports its first discrepancy.

## Run

Use Blood 0.0.20, its matching std-store and Clang 18 on Linux. See [toolchain setup](../../docs/setup.md). From this directory run

```sh
cd caption
blood build -o check
./check < cases.json
```

The fixtures deliberately include invalid plans. From the parent directory `bash verify.sh` builds all five tools in a scratch directory, compares the 41 verdicts to checked-in expectations, and checks empty and malformed batches. Pass a single tool name to check one package.

## Input contracts

Times are signed 64-bit integer milliseconds from zero. Intervals include the start and exclude the end. No float timestamps, frames or epoch values. Each directory has a complete `cases.json` example.

| Tool | Scope |
| --- | --- |
| caption | A single ordered track of nonoverlapping cues, up to 24 hours. Adjacent cues pass. Supply a positive expected count from a separate manifest, a limit of 1–1000 displayed characters per second, and the count of visible grapheme clusters per cue. Integer arithmetic rounds the maximum permitted count down. Equal counts cannot detect a substituted cue. |
| clip | One straight excerpt and one fully contained source cue. Checks the clip duration and the exact translation of both cue endpoints. Split cues, cuts and speed changes need a separate mapping. |
| podcast | Compares declared and measured positive enclosure sizes in bytes, positive durations with an explicit tolerance of 0–1000 ms, the final chapter start and the transcript end. Requires both metadata tracks. |
| audio | Compares measured and expected channel counts (1–32), integrated loudness in tenths of LUFS (target −1000 to 0, tolerance 0–100), true peak in tenths of dBTP (floor −2000, configured ceiling −1000 to 0), and longest continuous silence in ms. Thresholds in the sample data are illustrative. Reject missing or nonfinite measurements before conversion. |
| sponsor | One proposed read must fit inside one allowed window on the final timeline. Configured minimum and maximum durations are both inclusive. Does not infer placement counts or inspect speech. |

These checks rely on caller-provided values. They do not parse media, captions or feeds, fetch URLs, measure audio or establish editorial approval. Use bounded, synthetic input while evaluating them. Next work includes SRT/WebVTT import, independent manifest reconciliation, media measurement adapters and complete multi-read schedules.
