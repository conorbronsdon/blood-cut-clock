import contextlib
import io
import json
import os
import tempfile
import types
import unittest
from unittest import mock

import bench

HERE = os.path.dirname(os.path.abspath(__file__))

# Fake CLI used as a mutation control: it follows the reference unless MUTATION says otherwise.
FAKE = """import json, math, os, sys
from fractions import Fraction
sys.path.insert(0, os.environ['BENCH_DIR'])
import bench
m = os.environ.get('MUTATION', 'none')
out = []
for i in json.load(sys.stdin):
    f, n, d, r = i['frame'], i['num'], i['den'], i['rate']
    s = bench.reference(f, n, d, r)
    if s.isdigit() and m == 'off_by_one':
        s = str(int(s) + 1)
    elif s.isdigit() and m == 'half_down':
        s = str(math.ceil(Fraction(f * d * r, n) - Fraction(1, 2)))
    elif s == 'clock overflow' and m == 'overflow_ok':
        s = str(bench.I64_MAX)
    elif s == 'invalid clock' and m == 'invalid_ok':
        s = '0'
    out.append(s)
if m == 'drop_last':
    out = out[:-1]
if m == 'extra_line':
    out.append('0')
sys.stdout.write(chr(10).join(out) + chr(10))
if m == 'stderr':
    sys.stderr.write('warn')
sys.exit(1 if m == 'exit_1' else 0)
"""

MUTATIONS = [
    "off_by_one",
    "half_down",
    "overflow_ok",
    "invalid_ok",
    "drop_last",
    "extra_line",
    "stderr",
    "exit_1",
]


def run_bench(mutation, cli=None):
    with tempfile.TemporaryDirectory() as d:
        path = cli or os.path.join(d, "fake_timeline.py")
        if cli is None:
            with open(path, "w") as fh:
                fh.write(FAKE)
        out, err = io.StringIO(), io.StringIO()
        env = {"BENCH_DIR": HERE, "MUTATION": mutation}
        with (
            mock.patch.dict(os.environ, env),
            contextlib.redirect_stdout(out),
            contextlib.redirect_stderr(err),
        ):
            rc = bench.main(
                ["--cli", path, "--count", "30", "--repeats", "2", "--warmup", "1"]
            )
    return rc, out.getvalue(), err.getvalue()


def completed(lines, rc=0, err=""):
    return types.SimpleNamespace(
        returncode=rc, stdout=chr(10).join(lines) + chr(10), stderr=err
    )


class ReferenceTest(unittest.TestCase):
    def test_known_values(self):
        r = bench.reference
        self.assertEqual(
            [r(1, 8, 1, 44100), r(2, 8, 1, 44100), r(3, 8, 1, 44100)],
            ["5513", "11025", "16538"],
        )
        self.assertEqual(r(1, 24, 1, 48000), "2000")
        self.assertEqual(r(24, 1, 1, 48000), "1152000")
        self.assertEqual(r(-1, 24, 1, 48000), "invalid clock")
        self.assertEqual(r(0, 24, 1, 44101), "invalid clock")
        self.assertEqual(r(bench.I64_MAX, 1, 1, 44100), "clock overflow")

    def test_boundary(self):
        for n, d, rate in [(1, 1, 44100), (7, 13, 48000), (60000, 1001, 96000)]:
            k = bench.last_ok(n, d, rate)
            self.assertTrue(bench.reference(k, n, d, rate).isdigit())
            self.assertLessEqual(int(bench.reference(k, n, d, rate)), bench.I64_MAX)
            self.assertEqual(bench.reference(k + 1, n, d, rate), "clock overflow")
        self.assertIsNone(bench.last_ok(60000, 1, 44100))


class InputTest(unittest.TestCase):
    def test_seeded_and_covering(self):
        a, b = bench.make_inputs(5, 50), bench.make_inputs(5, 50)
        self.assertEqual(a, b)
        self.assertNotEqual(a, bench.make_inputs(6, 50))
        kinds = {bench.reference(i["frame"], i["num"], i["den"], i["rate"]) for i in a}
        self.assertIn("invalid clock", kinds)
        self.assertIn("clock overflow", kinds)
        self.assertTrue(any(k.isdigit() for k in kinds))


class CheckMutationTest(unittest.TestCase):
    def setUp(self):
        self.want = ["1", "2", "3"]

    def test_good_passes(self):
        self.assertEqual(bench.check(self.want, completed(self.want)), [])

    def test_each_mutation_is_caught(self):
        cases = {
            "drop_last": completed(self.want[:-1]),
            "extra_line": completed(self.want + ["4"]),
            "wrong_value": completed(["1", "2", "4"]),
            "swapped": completed(["2", "1", "3"]),
            "nonzero_exit": completed(self.want, rc=1),
            "stderr": completed(self.want, err="x"),
            "no_newline": types.SimpleNamespace(
                returncode=0, stdout=chr(10).join(self.want), stderr=""
            ),
            "empty": types.SimpleNamespace(returncode=0, stdout="", stderr=""),
        }
        for name, p in cases.items():
            with self.subTest(name):
                self.assertTrue(bench.check(self.want, p))


class EndToEndTest(unittest.TestCase):
    def test_faithful_cli_passes_and_reports(self):
        rc, out, err = run_bench("none")
        self.assertEqual((rc, err), (0, ""))
        rep = json.loads(out)
        self.assertTrue(rep["verified_equal"])
        self.assertEqual(rep["cli_wall_ms"]["n"], 2)
        self.assertIn("no speed claim", rep["disclaimer"])

    def test_every_mutation_fails_without_timing(self):
        for m in MUTATIONS:
            with self.subTest(m):
                rc, out, err = run_bench(m)
                self.assertEqual(rc, 1)
                self.assertEqual(out, "")
                self.assertIn("FAIL", err)

    def test_missing_cli_fails(self):
        rc, out, _err = run_bench(
            "none", cli=os.path.join(HERE, "no_such_timeline_binary")
        )
        self.assertEqual((rc, out), (1, ""))


if __name__ == "__main__":
    unittest.main()
