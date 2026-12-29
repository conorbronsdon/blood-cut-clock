# Convert local measurements into validator plans

These four Python 3.12 scripts prepare JSON arrays for the [Blood podcast validators](../validators/README.md). Use bounded, trusted input files. They fit in memory and no media or RSS URLs are fetched. An adapter reports malformed input on stderr and exits nonzero without a partial plan. A successful conversion still requires a separate validator verdict.

## Try one cue

From this directory, with [Blood installed](../../docs/setup.md) on Linux, run

```bash
set -eo pipefail
(cd ../validators/caption && blood build -o check)
printf 'WEBVTT\n\n00:00.000 --> 00:01.000\nHello\n' |
  python3 webvtt.py --duration-ms 1000 --expected-cues 1 --max-cps 5 |
  ../validators/caption/check
```

The result is `ok`. Change 5 to 4 to see `too fast at 0`. For automation, require successful exits, a nonempty batch and exactly one `ok` line per plan. The validators can exit successfully when reporting a mismatch.

## Inputs

- **SRT and WebVTT** use the same arguments. Pass independent positive integer limits and an expected count from a separate manifest. Both scripts read UTF-8 on stdin with LF or CRLF, one empty line between cues, no byte order mark and plain text. Text counts exclude line breaks and leading or trailing spaces per line. After NFC normalization, the supported profile covers printable ASCII, U+00A0–024F, U+2000–206F and U+2600–26FF excluding controls, combining marks, format characters, unassigned code points, line separators and markup. This keeps each counted code point to one grapheme. Unsupported sequences fail explicitly. Blood checks timing, count and speed.
- **`srt_to_plan.py`** requires sequential indices starting at 1 and times like `00:00:00,000 --> 00:00:01,000`. Angle brackets and braces are unsupported.
- **`webvtt.py`** requires a bare WEBVTT header, a blank line and cues like the example. Unique identifiers and an optional hours field are allowed. No metadata, settings, comments, tags, angle brackets or ampersands.
- **`loudness.py`** reads a JSON array from stdin. Pass measured channels, longest silence in seconds, FFmpeg loudnorm input values and explicit thresholds. See the example below. The script accepts numbers and plain decimal strings for continuous measurements. Provide integral channel counts. Decimal tokens and strings have a 32-character limit. LUFS, LU and dBTP round to tenths and durations to milliseconds, ties away from zero. Both observations and policy are rounded before comparison. No FFmpeg process runs here.
- **`rss_plan.py feed.xml observations.json`** joins a trusted local UTF-8 RSS 2.0 document to an observations object by unique GUID. Each item needs one enclosure with a distinct URL and positive byte length, plus one iTunes duration (seconds, MM:SS or HH:MM:SS with optional 1–3 fractional digits). Output follows feed order. Supply measured duration, byte count, final chapter start and final transcript end as integers. Duration tolerance defaults to 500 ms and may be 0–1000 ms.

### Audio input

```json
[{
  "loudnorm": {"input_i": "-16.04", "input_tp": "-1.52"},
  "channels": 2,
  "longest_silence_s": 0.8,
  "policy": {
    "expected_channels": 2, "target_lufs": -16, "tolerance_lu": 1,
    "max_peak_dbtp": -1, "max_silence_s": 3
  }
}]
```

### RSS observations

```json
{"ep-1": {"duration_ms": 60000, "actual_bytes": 1000,
          "last_chapter_ms": 59000, "last_transcript_end_ms": 60000}}
```

## Verification

Run `bash verify.sh` here. The script runs the Python unit tests and builds the caption, audio and podcast validators in temporary directories. It checks exact verdicts for passing cases and deliberately wrong measurements sent through the actual adapter CLIs. All fixtures are synthetic.
