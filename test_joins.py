"""Oracles for placed audio and captions, built from frames and milliseconds."""

import json
import random
import subprocess
import unittest
from fractions import Fraction
from itertools import product
from math import floor

from test_clock import RATES, ROOT, span

WHOLE = [(24000, 1001), (24, 1), (25, 1), (30, 1)]
SPLIT = [(30000, 1001), (60000, 1001)]
LARGEST = 2**63 - 1


def nearest(value):
    return floor(value + Fraction(1, 2))


def samples(frames, rate):
    return Fraction(frames * 48000 * rate[1], rate[0])


def piece(at, length, joined):
    return {"at": at, "len": length, "joined": joined}


def plan(pieces=(), sections=(), cues=()):
    return {
        "pieces": list(pieces),
        "sections": [span(*s) for s in sections],
        "cues": [span(*c) for c in cues],
    }


def call(text, *args):
    return subprocess.run(
        [ROOT / "cut-clock", *args],
        input=text,
        text=True,
        capture_output=True,
        timeout=30,
    )


def run(plans):
    proc = call(json.dumps(plans), "joins")
    proc.check_returncode()
    return proc.stdout.splitlines()


def edits(seed, count=300):
    """Frame spans for one track. Each is (start, end, joined)."""
    rng = random.Random(seed)
    for _ in range(count):
        at, rows = rng.randrange(200), []
        for i in range(rng.randint(2, 12)):
            joined = i > 0 and rng.random() < 0.8
            if i and not joined:
                at += rng.randint(1, 50)
            end = at + rng.randint(1, 400)
            rows.append((at, end, joined))
            at = end
        yield rows


def ends_rounded(rows, rate):
    out = []
    for a, b, joined in rows:
        at = nearest(samples(a, rate))
        out.append(piece(at, nearest(samples(b, rate)) - at, joined))
    return out


def lengths_rounded(rows, rate):
    return [
        piece(nearest(samples(a, rate)), nearest(samples(b - a, rate)), joined)
        for a, b, joined in rows
    ]


def rounding_verdict(rows, rate):
    """Predict separate rounding from exact errors, without the placed rows."""

    def error(frames):
        exact = samples(frames, rate)
        return nearest(exact) - exact

    for k in range(1, len(rows)):
        a, b, _ = rows[k - 1]
        miss = error(b) - error(a) - error(b - a)
        if rows[k][2] and miss:
            return f"{'gap' if miss > 0 else 'overlap'} at {k}"
    return "ok"


class Joins(unittest.TestCase):
    def verdicts(self, plans, want):
        """Report the first wrong plan. A full diff of a large batch is slow."""
        got = run(plans)
        self.assertEqual(len(got), len(want))
        for row, line, expected in zip(plans, got, want):
            if line != expected:
                self.fail(f"got {line!r}, expected {expected!r} for {json.dumps(row)}")

    def test_rounding_both_ends_always_joins(self):
        for rate in RATES:
            with self.subTest(rate=rate):
                plans = [plan(ends_rounded(r, rate)) for r in edits(1)]
                self.verdicts(plans, ["ok"] * len(plans))

    def test_rounding_lengths_separately(self):
        self.assertEqual(sorted(WHOLE + SPLIT), sorted(RATES))
        for rate in RATES:
            with self.subTest(rate=rate):
                cases = list(edits(2))
                want = [rounding_verdict(r, rate) for r in cases]
                self.verdicts([plan(lengths_rounded(r, rate)) for r in cases], want)
                found = {line.split()[0] for line in want}
                if rate in WHOLE:
                    self.assertEqual(found, {"ok"})
                else:
                    self.assertEqual(found, {"ok", "gap", "overlap"})

    def test_move_one_sample(self):
        for rate in RATES:
            plans, want = [], []
            for rows in edits(3, 40):
                for k, (_, _, joined) in enumerate(rows):
                    for step in (1, -1):
                        moved = ends_rounded(rows, rate)
                        moved[k]["at"] += step
                        # Keep the end in place so only this row's start moves.
                        moved[k]["len"] -= step
                        if moved[k]["at"] < 0:
                            continue
                        plans.append(plan(moved))
                        word = "gap" if step > 0 else "overlap"
                        want.append(f"{word} at {k}" if joined else "ok")
            with self.subTest(rate=rate):
                self.assertTrue({"ok"} < set(want))
                self.verdicts(plans, want)

    def test_change_one_length(self):
        rows = [(0, 4, False), (4, 8, True), (8, 12, True)]
        for step, word in [(1, "overlap"), (-1, "gap")]:
            for k in range(2):
                pieces = ends_rounded(rows, (30000, 1001))
                pieces[k]["len"] += step
                self.assertEqual(run([plan(pieces)]), [f"{word} at {k + 1}"])

    def test_small_captions(self):
        """Compare every small case with sets of whole milliseconds."""
        spans = list(product(range(4), repeat=2))
        real = [s for s in spans if s[0] < s[1]]
        plans, want = [], []
        for sections in [[], *([s] for s in real), *map(list, product(real, real))]:
            held = [set(range(*s)) for s in sections]
            for cues in [*([c] for c in spans), *map(list, product(spans, spans))]:
                verdict, used = "ok", set()
                for k, cue in enumerate(cues):
                    now = set(range(*cue))
                    late = not used or (now and min(now) > max(used))
                    if not now or not late or not any(now <= h for h in held):
                        verdict = f"caption mismatch at {k}"
                        break
                    used |= now
                plans.append(plan(sections=sections, cues=cues))
                want.append(verdict)
        self.verdicts(plans, want)
        self.assertEqual(
            set(want), {"ok", "caption mismatch at 0", "caption mismatch at 1"}
        )

    def test_move_one_caption(self):
        sections = [(0, 1000), (1000, 2500)]
        cues = [(0, 400), (400, 1000), (1000, 1800), (1900, 2500)]
        self.assertEqual(run([plan(sections=sections, cues=cues)]), ["ok"])
        for k, step, verdict in [
            (0, -1, "caption mismatch at 0"),
            (0, 1, "caption mismatch at 1"),
            (1, -1, "caption mismatch at 1"),
            (1, 1, "caption mismatch at 1"),
            (2, -1, "caption mismatch at 2"),
            (3, 1, "caption mismatch at 3"),
            # These have room to move, so the rules cannot notice.
            (2, 1, "ok"),
            (3, -1, "ok"),
        ]:
            with self.subTest(cue=k, step=step):
                moved = list(cues)
                moved[k] = tuple(edge + step for edge in cues[k])
                self.assertEqual(run([plan(sections=sections, cues=moved)]), [verdict])

    def test_reject_invalid(self):
        good = piece(0, 10, False)
        for rows, verdict in [
            (plan(), "empty plan"),
            (plan(sections=[(0, 5)]), "empty plan"),
            (plan([piece(0, 10, True)]), "invalid pieces at 0"),
            (plan([piece(-1, 10, False)]), "invalid pieces at 0"),
            (plan([good, piece(10, 0, True)]), "invalid pieces at 1"),
            (plan([good, piece(10, -1, True)]), "invalid pieces at 1"),
            (plan([piece(LARGEST - 1, 1, False)]), "ok"),
            (plan([piece(LARGEST, 1, False)]), "invalid pieces at 0"),
            (plan([good, piece(10, LARGEST, True)]), "invalid pieces at 1"),
            (plan([good], sections=[(0, 5), (5, 5)]), "invalid sections at 1"),
            (plan([good], sections=[(-1, 5)]), "invalid sections at 0"),
            (plan([good], sections=[(6, 5)]), "invalid sections at 0"),
            (plan(cues=[(0, 5)]), "caption mismatch at 0"),
            # The first problem wins: pieces, then sections, then cues.
            (
                plan([good, piece(11, 1, True), piece(0, 0, True)], [(5, 5)], [(5, 5)]),
                "gap at 1",
            ),
            (plan([good], [(5, 5)], [(5, 5)]), "invalid sections at 0"),
        ]:
            with self.subTest(rows=rows):
                self.assertEqual(run([rows]), [verdict])

    def test_batches(self):
        good = plan([piece(0, 1, False)])
        self.assertEqual(run([good, plan(), good]), ["ok", "empty plan", "ok"])
        self.assertEqual(run([]), ["empty batch"])

    def test_bad_input_has_no_verdicts(self):
        row = {"at": 0, "len": 1, "joined": False}
        for bad in [
            "",
            "{}",
            "[{}]",
            json.dumps([{"pieces": [row], "sections": []}]),
            json.dumps([plan([{**row, "at": 0.5}])]),
            json.dumps([plan([{**row, "at": LARGEST + 1}])]),
            json.dumps([plan([{**row, "joined": 1}])]),
        ]:
            with self.subTest(bad=bad):
                proc = call(bad, "joins")
                self.assertEqual((proc.returncode, proc.stdout), (2, ""))
                self.assertTrue(proc.stderr)

    def test_unknown_arguments(self):
        for args in [
            ["join"],
            ["joins", "--strict"],
            ["--json", "joins"],
            ["joins", "joins"],
            [""],
        ]:
            with self.subTest(args=args):
                proc = call("[]", *args)
                self.assertEqual((proc.returncode, proc.stdout), (2, ""))
                self.assertIn("usage:", proc.stderr)
