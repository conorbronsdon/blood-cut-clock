# Timeline

Convert absolute frame boundaries to sample positions before subtracting them to find span lengths. For example, two frames at 30000/1001 fps land on sample 3203 at 48 kHz. Rounding each frame separately would give 3204.

Use the [Linux setup](../../docs/setup.md) for Blood 0.0.20 and Clang 18. From this directory run:

```sh
bash verify.sh
echo '[{"frame":2,"num":30000,"den":1001,"rate":48000}]' | ./timeline
```

Send a trusted JSON array on stdin. Each item has four signed 64-bit integers. A nonnegative `frame` is an endpoint, `num` (1–60000) divided by `den` (1–1001) is frames per second and `rate` is 44100, 48000 or 96000 samples per second. Very high frame rates can map neighboring frames to the same sample.

Each output line is the nearest sample index with ties rounded up, `invalid clock` for an unsupported value or `clock overflow` when the rounded result exceeds signed 64-bit range. An empty array yields `empty batch`. Check that the process succeeded and returned one decimal index per expected endpoint. Malformed input can fail the entire batch.

The [tests](test_timeline.py) compare the native executable with Python fractions, including the last representable sample boundaries. This standalone calculator does not change the 48 kHz Cut Clock input format.

## Reproducible measurements

After building, run `python3 bench.py --seed 20 --count 2000 --repeats 15` from this directory. The script checks each batch against exact fractions before printing a JSON report with its input digest and timings. A mismatch, bad status, unexpected stderr or missing line fails the run. Use only a trusted executable with `--cli`.

The CLI measurement includes process startup, JSON parsing and output. The Python measurement covers an in-process calculation. Compare changes within the same series on the same machine, with the same input digest. The two measurements cannot establish a language speedup. CI checks the results without enforcing a runtime threshold.
