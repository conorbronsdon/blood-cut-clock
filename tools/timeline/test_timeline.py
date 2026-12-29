import json
import math
import os
import random
import subprocess
import unittest
from fractions import Fraction

HERE = os.path.dirname(os.path.abspath(__file__))
CLI = os.path.join(HERE, "timeline")
I64_MAX = 2**63 - 1
RATES = (44100, 48000, 96000)


def expected(frame, num, den, rate):
    """Independent oracle: exact rational arithmetic, rounding half up."""
    if frame < 0 or rate not in RATES or not 1 <= num <= 60000 or not 1 <= den <= 1001:
        return "invalid clock"
    exact = Fraction(frame) * Fraction(den, num) * rate
    value = math.floor(exact + Fraction(1, 2))
    return "clock overflow" if value > I64_MAX else str(value)


def boundary(num, den, rate):
    """Return (last valid frame, first overflowing frame or None) using the oracle."""
    if expected(I64_MAX, num, den, rate) != "clock overflow":
        return I64_MAX, None
    lo, hi = 0, I64_MAX
    while hi - lo > 1:
        mid = (lo + hi) // 2
        if expected(mid, num, den, rate) == "clock overflow":
            hi = mid
        else:
            lo = mid
    return lo, hi


def clock(frame, num, den, rate):
    return {"frame": frame, "num": num, "den": den, "rate": rate}


def run_raw(text):
    done = subprocess.run([CLI], input=text, capture_output=True, text=True, timeout=120)
    if done.returncode != 0:
        raise AssertionError("timeline exited %d: %s" % (done.returncode, done.stderr))
    return done.stdout


def run(items):
    return run_raw(json.dumps(items)).splitlines()


def oracle_lines(items):
    return [expected(i["frame"], i["num"], i["den"], i["rate"]) for i in items]


class TimelineTest(unittest.TestCase):
    def test_empty_batch(self):
        self.assertEqual(run_raw("[]"), "empty batch\n")

    def test_one_line_per_item(self):
        items = [clock(0, 24, 1, 48000), clock(1, 24, 1, 48000), clock(24, 24, 1, 48000)]
        out = run_raw(json.dumps(items))
        self.assertTrue(out.endswith("\n"))
        self.assertEqual(out.splitlines(), ["0", "2000", "48000"])

    def test_half_up(self):
        # 44100 / 8 = 5512.5 samples per frame.
        items = [clock(1, 8, 1, 44100), clock(2, 8, 1, 44100), clock(3, 8, 1, 44100)]
        self.assertEqual(run(items), ["5513", "11025", "16538"])
        self.assertEqual(oracle_lines(items), ["5513", "11025", "16538"])

    def test_invalid_clock(self):
        items = [
            clock(-1, 24, 1, 48000),
            clock(0, 24, 1, 44101),
            clock(0, 24, 1, 0),
            clock(0, 0, 1, 48000),
            clock(0, 60001, 1, 48000),
            clock(0, 24, 0, 48000),
            clock(0, 24, 1002, 48000),
            clock(I64_MAX, 1, 1, 44101),
            clock(I64_MAX, 1, 1002, 96000),
        ]
        self.assertEqual(run(items), ["invalid clock"] * len(items))

    def test_limits_are_valid(self):
        items = [
            clock(0, 1, 1, 44100),
            clock(5, 60000, 1001, 96000),
            clock(5, 1, 1, 96000),
            clock(7, 60000, 1, 44100),
            clock(I64_MAX, 60000, 1, 44100),
        ]
        self.assertEqual(run(items), oracle_lines(items))

    def test_exact_i64_boundary(self):
        cases = [
            (1, 1, 44100),
            (1, 1001, 96000),
            (24000, 1001, 48000),
            (30000, 1001, 44100),
            (60000, 1001, 96000),
            (59999, 1001, 96000),
            (7, 13, 48000),
            (24, 1, 48000),
        ]
        for num, den, rate in cases:
            with self.subTest(num=num, den=den, rate=rate):
                last, first_bad = boundary(num, den, rate)
                self.assertIsNotNone(first_bad)
                self.assertEqual(first_bad, last + 1)
                items = [
                    clock(last - 1, num, den, rate),
                    clock(last, num, den, rate),
                    clock(first_bad, num, den, rate),
                    clock(first_bad + 1, num, den, rate),
                    clock(I64_MAX, num, den, rate),
                ]
                out = run(items)
                self.assertEqual(out, oracle_lines(items))
                self.assertTrue(out[1].isdigit())
                self.assertLessEqual(int(out[1]), I64_MAX)
                self.assertEqual(out[2], "clock overflow")

    def test_no_overflow_when_ratio_small(self):
        last, first_bad = boundary(60000, 1, 44100)
        self.assertEqual((last, first_bad), (I64_MAX, None))
        self.assertEqual(run([clock(I64_MAX, 60000, 1, 44100)]),
                         oracle_lines([clock(I64_MAX, 60000, 1, 44100)]))

    def test_random_batch_matches_oracle(self):
        rng = random.Random(20)
        items = []
        for _ in range(400):
            bits = rng.choice((8, 24, 40, 56, 63))
            items.append(clock(
                rng.randrange(2**bits),
                rng.randint(1, 60000),
                rng.randint(1, 1001),
                rng.choice(RATES),
            ))
        for _ in range(20):
            items.append(clock(rng.randrange(1000), rng.randint(1, 60000), 1, 48000))
        self.assertEqual(run(items), oracle_lines(items))


if __name__ == "__main__":
    unittest.main()
