"""Independent oracle using explicit output ticks, including sponsor placeholders."""

import json
import random
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def run_plan(plan):
    return subprocess.run(
        [ROOT / "chapters"],
        input=json.dumps(plan),
        text=True,
        check=True,
        capture_output=True,
        timeout=5,
    ).stdout.splitlines()


class Chapters(unittest.TestCase):
    def test_text_adapter(self):
        def invoke(content):
            return subprocess.run(
                [
                    sys.executable,
                    ROOT / "text_adapter.py",
                    "--duration",
                    "1:05:00",
                    "--insert",
                    "0:20",
                    "0:30",
                    "--cut",
                    "0:40",
                    "0:45",
                ],
                input=content,
                check=False,
                text=True,
                capture_output=True,
                timeout=15,
            )

        result = invoke("(0:00) Intro\n0:20 First topic\n59:59 Wrap\n")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "0:00 Intro\n0:50 First topic\n1:00:24 Wrap\n")
        for content in ["0:00 Intro\n0:40 Cut away", "0:60 Invalid", "0:00", ""]:
            with self.subTest(content=content):
                result = invoke(content)
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(result.stdout, "")

    def test_example(self):
        plan = json.loads((ROOT / "example.json").read_text())
        self.assertEqual(
            run_plan(plan),
            [
                "duration 185",
                "chapter 0 0",
                "chapter 30 45",
                "removed 60",
                "removed 70",
                "chapter 90 95",
                "chapter 150 155",
            ],
        )

    def test_invalid(self):
        base = {"duration": 9, "chapters": [0], "cuts": [], "inserts": []}
        for invalid in [
            {"duration": 0},
            {"chapters": []},
            {"chapters": [-1]},
            {"chapters": [1, 1]},
            {"chapters": [3, 1]},
            {"chapters": [9]},
            {"cuts": [{"start": 0, "end": 9}]},
            {"cuts": [{"start": 2, "end": 6}, {"start": 5, "end": 7}]},
            {"cuts": [{"start": 2, "end": 6}], "inserts": [{"at": 3, "length": 1}]},
            {"inserts": [{"at": 9, "length": 0}]},
            {"inserts": [{"at": 10, "length": 1}]},
            {"inserts": [{"at": 3, "length": 1}, {"at": 2, "length": 3}]},
            {"inserts": [{"at": 0, "length": 2**63 - 9}]},
        ]:
            with self.subTest(invalid=invalid):
                self.assertEqual(run_plan(base | invalid), ["invalid timeline"])

    def test_maximum_duration(self):
        limit = 2**63 - 1
        plan = {
            "duration": limit,
            "chapters": [limit - 1],
            "cuts": [{"start": 0, "end": 3}],
            "inserts": [{"at": 0, "length": 3}],
        }
        self.assertEqual(
            run_plan(plan),
            [
                f"duration {limit}",
                f"chapter {limit - 1} {limit - 1}",
            ],
        )

    def test_round_trip(self):
        rng = random.Random(713)
        for _ in range(100):
            size = rng.randint(1, 40)
            points = list(range(size))
            deleted = set(rng.sample(points, rng.randrange(size)))
            cuts = [{"start": p, "end": p + 1} for p in sorted(deleted)]
            ads = [
                {"at": a, "length": rng.randint(1, 8)}
                for a in sorted(rng.choices(range(size + 1), k=rng.randrange(8)))
            ]
            output = []
            for p in range(size + 1):
                for ad in ads:
                    if ad["at"] == p:
                        output.extend([None] * ad["length"])
                if p < size and p not in deleted:
                    output.append(p)
            plan = {"duration": size, "chapters": points, "cuts": cuts, "inserts": ads}
            header, *rows = run_plan(plan)
            self.assertEqual(header, f"duration {len(output)}")
            for point, row in zip(points, rows, strict=True):
                if point in deleted:
                    self.assertEqual(row, f"removed {point}")
                else:
                    kind, src, dst = row.split()
                    self.assertEqual((kind, src), ("chapter", str(point)))
                    self.assertTrue(0 <= int(dst) < len(output))
                    self.assertEqual(output[int(dst)], point)


if __name__ == "__main__":
    unittest.main()
