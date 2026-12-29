#!/usr/bin/env python3
"""Offline benchmark harness for tools/timeline/timeline (Python stdlib only).

Seeded inputs are checked against an independent exact-Fraction reference
BEFORE any timing. Any error, nonzero exit, stderr output, wrong line count or
wrong value makes the run exit 1 and no timing report is printed.
"""

import argparse
import collections
import hashlib
import json
import math
import os
import platform
import random
import statistics
import subprocess
import sys
import time
from fractions import Fraction

I64_MAX = 2**63 - 1
RATES = (44100, 48000, 96000)
HERE = os.path.dirname(os.path.abspath(__file__))
DISCLAIMER = (
    "Timings are descriptive only and make no speed claim. cli_wall_ms covers a whole "
    "child process (spawn, runtime start, JSON decode, compute, output) for one batch. "
    "reference_inprocess_ms covers only an in-process Python loop, so the two are not "
    "comparable. Results depend on machine, load, OS cache and Python version, "
    "and use one synthetic seeded workload."
)


def reference(frame, num, den, rate):
    """Independent oracle: exact rational arithmetic, round half up."""
    if frame < 0 or rate not in RATES or not 1 <= num <= 60000 or not 1 <= den <= 1001:
        return "invalid clock"
    value = math.floor(Fraction(frame * den * rate, num) + Fraction(1, 2))
    return "clock overflow" if value > I64_MAX else str(value)


def last_ok(num, den, rate):
    """Largest frame that does not overflow i64, or None if none overflows."""
    if reference(I64_MAX, num, den, rate) != "clock overflow":
        return None
    lo, hi = 0, I64_MAX
    while hi - lo > 1:
        mid = (lo + hi) // 2
        if reference(mid, num, den, rate) == "clock overflow":
            hi = mid
        else:
            lo = mid
    return lo


def make_inputs(seed, count):
    """Fixed edge cases, boundary pairs, then count seeded random clocks."""
    rng = random.Random(seed)

    def c(f, n, d, r):
        return {"frame": f, "num": n, "den": d, "rate": r}

    items = [
        c(0, 24, 1, 48000),
        c(1, 24, 1, 48000),
        c(1, 8, 1, 44100),
        c(3, 8, 1, 44100),
        c(-1, 24, 1, 48000),
        c(0, 24, 1, 44101),
        c(0, 0, 1, 48000),
        c(0, 60001, 1, 48000),
        c(0, 24, 0, 48000),
        c(0, 24, 1002, 48000),
        c(I64_MAX, 60000, 1, 44100),
    ]
    combos = [(1, 1, 44100), (24000, 1001, 48000), (60000, 1001, 96000), (7, 13, 48000)]
    for _ in range(4):
        combos.append((rng.randint(1, 60000), rng.randint(1, 1001), rng.choice(RATES)))
    for n, d, r in combos:
        k = last_ok(n, d, r)
        if k is not None:
            items += [c(k, n, d, r), c(k + 1, n, d, r), c(I64_MAX, n, d, r)]
    for _ in range(count):
        bits = rng.choice((8, 24, 40, 56, 63))
        items.append(
            c(
                rng.randrange(2**bits),
                rng.randint(1, 60000),
                rng.randint(1, 1001),
                rng.choice(RATES),
            )
        )
    return items


def run_cli(cli, payload, timeout):
    cmd = [sys.executable, cli] if cli.endswith(".py") else [cli]
    start = time.perf_counter()
    p = subprocess.run(
        cmd, input=payload, capture_output=True, text=True, timeout=timeout, check=False
    )
    return time.perf_counter() - start, p


def check(want, p):
    """Return a list of problems; empty means the run is fully correct."""
    bad = []
    if p.returncode != 0:
        bad.append(f"exit status {p.returncode}")
    if p.stderr:
        bad.append(f"stderr not empty: {p.stderr[:200]!r}")
    if not p.stdout.endswith("\n"):
        bad.append("output missing trailing newline")
    got = p.stdout.splitlines()
    if len(got) != len(want):
        bad.append(f"line count {len(got)} != expected {len(want)}")
    diffs = [(i, w, g) for i, (w, g) in enumerate(zip(want, got)) if w != g]
    if diffs:
        bad.append(f"{len(diffs)} mismatches, first: {diffs[:3]!r}")
    return bad


def stats(seconds):
    ms = [x * 1000.0 for x in seconds]
    out = {
        "n": len(ms),
        "min": min(ms),
        "median": statistics.median(ms),
        "mean": statistics.fmean(ms),
        "stdev": statistics.stdev(ms) if len(ms) > 1 else 0.0,
        "max": max(ms),
    }
    return {k: (v if k == "n" else round(v, 3)) for k, v in out.items()}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--cli", default=os.path.join(HERE, "timeline"))
    ap.add_argument("--seed", type=int, default=20)
    ap.add_argument(
        "--count", type=int, default=2000, help="random clocks added to fixed cases"
    )
    ap.add_argument("--repeats", type=int, default=15)
    ap.add_argument("--warmup", type=int, default=2)
    ap.add_argument("--timeout", type=float, default=120.0)
    a = ap.parse_args(argv)
    if not math.isfinite(a.timeout) or a.timeout <= 0:
        ap.error("timeout must be positive and finite")
    if a.count < 1 or a.repeats < 1 or a.warmup < 0:
        ap.error("count and repeats must be >= 1, warmup >= 0")

    items = make_inputs(a.seed, a.count)
    payload = json.dumps(items)
    want = [reference(i["frame"], i["num"], i["den"], i["rate"]) for i in items]

    walls = []
    try:
        # Equality gate: one untimed verified run before any timing.
        _, p = run_cli(a.cli, payload, a.timeout)
        bad = check(want, p)
        if bad:
            print("FAIL (equality gate): " + "; ".join(bad), file=sys.stderr)
            return 1
        for k in range(a.warmup + a.repeats):
            t, p = run_cli(a.cli, payload, a.timeout)
            bad = check(want, p)
            if bad:
                print(f"FAIL (run {k}): " + "; ".join(bad), file=sys.stderr)
                return 1
            if k >= a.warmup:
                walls.append(t)
    except (OSError, UnicodeError, subprocess.TimeoutExpired) as e:
        print(f"FAIL: {e}", file=sys.stderr)
        return 1

    ref = []
    for _ in range(a.repeats):
        s = time.perf_counter()
        got = [reference(i["frame"], i["num"], i["den"], i["rate"]) for i in items]
        ref.append(time.perf_counter() - s)
        if got != want:
            print("FAIL: reference is not deterministic", file=sys.stderr)
            return 1

    kinds = collections.Counter(w if not w.isdigit() else "value" for w in want)
    report = {
        "disclaimer": DISCLAIMER,
        "cli": os.path.basename(a.cli),
        "seed": a.seed,
        "items": len(items),
        "expected_kinds": dict(kinds),
        "input_sha256": hashlib.sha256(payload.encode()).hexdigest(),
        "python": platform.python_version(),
        "platform": platform.platform(),
        "warmup": a.warmup,
        "verified_equal": True,
        "cli_wall_ms": stats(walls),
        "reference_inprocess_ms": stats(ref),
    }
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
