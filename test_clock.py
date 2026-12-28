"""A frame-by-frame oracle for small synthetic timelines."""

import copy
import json
import subprocess
import unittest
from fractions import Fraction
from itertools import groupby
from pathlib import Path

ROOT = Path(__file__).resolve().parent
RATES = [(24, 1), (25, 1), (30, 1), (24000, 1001), (30000, 1001), (60000, 1001)]


def span(a, b):
    return {"start": a, "end": b}


def runs(frames):
    for _, group in groupby(enumerate(frames), lambda item: item[1] - item[0]):
        rows = list(group)
        yield rows[0][1], rows[-1][1] + 1


def plan(mask, caption, rate):
    num, den = rate

    def samples(frame):
        return int(Fraction(frame * 48000 * den, num) + Fraction(1, 2))

    kept = [i for i, keep in enumerate(mask) if keep]
    audio, fragments = [], []
    for a, b in runs(kept):
        src = span(samples(a), samples(b))
        dst = span(samples(kept.index(a)), samples(kept.index(b - 1) + 1))
        audio.append(
            {
                "source": src,
                "result": dst,
                "adjustment": dst["end"] - dst["start"] - src["end"] + src["start"],
            }
        )
    for a, b in runs(i for i in kept if caption[0] <= i < caption[1]):
        fragments.append(
            {
                "source": span(a, b),
                "result": span(kept.index(a), kept.index(b - 1) + 1),
                "offset": a - caption[0],
            }
        )
    return {
        "frames": len(mask),
        "num": num,
        "den": den,
        "cuts": [
            span(a, b) for a, b in runs(i for i, keep in enumerate(mask) if not keep)
        ],
        "caption": span(*caption),
        "audio": audio,
        "fragments": fragments,
    }


def run(plans):
    proc = subprocess.run(
        [ROOT / "cut-clock"],
        input=json.dumps(plans),
        text=True,
        capture_output=True,
        check=True,
        timeout=30,
    )
    return proc.stdout.splitlines()


class CutClock(unittest.TestCase):
    def setUp(self):
        self.case = plan([1, 1, 0, 0, 1, 1, 1], (1, 6), (30000, 1001))

    def test_small_timelines(self):
        for rate in RATES:
            cases = [
                plan([bits & (1 << i) for i in range(n)], (a, b), rate)
                for n in range(1, 6)
                for bits in range(1, 1 << n)
                for a in range(n)
                for b in range(a + 1, n + 1)
            ]
            with self.subTest(rate=rate):
                self.assertEqual(run(cases), ["ok"] * len(cases))

    def test_one_frame_or_sample(self):
        cases = []
        for field, part, edge in [
            ("audio", "result", "end"),
            ("audio", "source", "start"),
            ("fragments", "source", "end"),
            ("fragments", "result", "start"),
        ]:
            row = copy.deepcopy(self.case)
            row[field][1][part][edge] += 1
            cases.append(row)
        self.assertEqual(
            run(cases), ["audio mismatch at 1"] * 2 + ["caption mismatch at 1"] * 2
        )

    def test_offset_and_adjustment(self):
        a, b = copy.deepcopy(self.case), copy.deepcopy(self.case)
        a["audio"][1]["adjustment"] -= 1
        b["fragments"][1]["offset"] += 1
        self.assertEqual(run([a, b]), ["audio mismatch at 1", "caption mismatch at 1"])

    def test_counts(self):
        c = self.case
        for field, label in [("fragments", "fragment"), ("audio", "audio")]:
            self.assertEqual(
                run([{**c, field: c[field][:-1]}, {**c, field: c[field] * 2}]),
                ["missing " + label, "extra " + label],
            )

    def test_adjacent_cuts(self):
        self.assertEqual(run([{**self.case, "cuts": [span(2, 3), span(3, 4)]}]), ["ok"])

    def test_reject_invalid(self):
        for fields, reason in [
            ({"cuts": [span(0, 7)]}, "empty timeline"),
            ({"cuts": [span(2, 4), span(3, 5)]}, "invalid cuts"),
            ({"cuts": [span(3, 4), span(1, 2)]}, "invalid cuts"),
            ({"cuts": [span(0, 8)]}, "invalid cuts"),
            ({"caption": span(1, 1)}, "invalid caption"),
            ({"frames": 2**63 - 1}, "clock overflow"),
            ({"num": 0}, "invalid clock"),
            ({"den": 0}, "invalid clock"),
        ]:
            with self.subTest(fields=fields):
                self.assertEqual(run([{**self.case, **fields}]), [reason])
        self.assertEqual(run([]), ["empty batch"])
