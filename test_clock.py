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

    def invoke(self, data, *flags):
        return subprocess.run(
            [ROOT / "cut-clock", *flags], input=data, text=True,
            capture_output=True, timeout=10,
        )

    def test_output_and_status_are_independent(self):
        data = (ROOT / "example.json").read_text()
        for flags, status in [
            ([], 0), (["--json"], 0), (["--strict"], 1),
            (["--strict", "--json"], 1), (["--json", "--strict"], 1),
        ]:
            with self.subTest(flags=flags):
                proc = self.invoke(data, *flags)
                self.assertEqual(proc.returncode, status)
                self.assertEqual(proc.stderr, "")
                if "--json" in flags:
                    self.assertEqual([json.loads(s) for s in proc.stdout.splitlines()], [
                        {"version": 1, "plan": 0, "code": "ok", "row": -1},
                        {"version": 1, "plan": 1, "code": "audio_mismatch", "row": 1},
                    ])
                else:
                    self.assertEqual(proc.stdout, (ROOT / "example.txt").read_text())
        self.assertEqual(self.invoke(json.dumps([self.case]), "--strict").returncode, 0)

    def test_strict_batch_keeps_order_and_worst_status(self):
        bad = copy.deepcopy(self.case)
        bad["fragments"][0]["offset"] += 1
        data = json.dumps([{**self.case, "num": 0}, bad, self.case])
        proc = self.invoke(data, "--strict", "--json")
        self.assertEqual(proc.returncode, 2)
        self.assertEqual(
            [(d["plan"], d["code"], d["row"]) for d in map(json.loads, proc.stdout.splitlines())],
            [(0, "invalid_clock", -1), (1, "caption_mismatch", 0), (2, "ok", -1)],
        )

    def test_json_count_errors(self):
        for field, label in [("fragments", "fragment"), ("audio", "audio")]:
            rows = self.case[field]
            cases = [{**self.case, field: rows[:-1]}, {**self.case, field: rows * 2}]
            proc = self.invoke(json.dumps(cases), "--json", "--strict")
            self.assertEqual(proc.returncode, 1)
            self.assertEqual(
                [(v["code"], v["row"]) for v in map(json.loads, proc.stdout.splitlines())],
                [("missing_" + label, len(rows) - 1), ("extra_" + label, len(rows))],
            )

    def test_empty_malformed_and_unknown_flags(self):
        bad_bytes = subprocess.run(
            [ROOT / "cut-clock", "--json"], input=b"\xff", capture_output=True, timeout=10,
        )
        self.assertEqual((bad_bytes.returncode, bad_bytes.stdout), (2, b""))
        self.assertIn(b"UTF-8", bad_bytes.stderr)
        empty = self.invoke("[]", "--strict")
        self.assertEqual((empty.returncode, empty.stdout), (2, "empty batch\n"))
        self.assertEqual(self.invoke("[]", "--json").returncode, 0)
        for data, flags in [
            ("[]", ["--strict", "--json"]), ("[", ["--strict", "--json"]),
            ("[{}]", ["--json"]), (json.dumps([self.case]), ["--strcit"]),
        ]:
            with self.subTest(data=data, flags=flags):
                proc = self.invoke(data, *flags)
                self.assertEqual((proc.returncode, proc.stdout), (2, ""))
                self.assertTrue(proc.stderr)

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
                batch = [{**self.case, **fields}]
                self.assertEqual(run(batch), [reason])
                proc = self.invoke(json.dumps(batch), "--strict", "--json")
                self.assertEqual(proc.returncode, 2)
                self.assertEqual(proc.stderr, "")
                self.assertEqual(
                    json.loads(proc.stdout),
                    {"version": 1, "plan": 0, "code": reason.replace(" ", "_"), "row": -1},
                )
        self.assertEqual(run([]), ["empty batch"])
