import copy
import io
import json
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest import mock

import loudness

DELETE = object()

PLAN_KEYS = [
    'channels', 'expected_channels', 'lufs_x10', 'target_x10', 'tolerance_x10',
    'peak_dbtp_x10', 'max_peak_x10', 'longest_silence_ms', 'max_silence_ms',
]

BASE = {
    'loudnorm': {'input_i': '-16.04', 'input_tp': '-1.52', 'input_lra': '5.10'},
    'channels': 2,
    'longest_silence_s': 0.8,
    'policy': {
        'expected_channels': 2,
        'target_lufs': -16,
        'tolerance_lu': 1.0,
        'max_peak_dbtp': -1.0,
        'max_silence_s': 3.0,
    },
}


def make(*edits):
    item = copy.deepcopy(BASE)
    for path, value in edits:
        *parents, leaf = path.split('.')
        node = item
        for name in parents:
            node = node[name]
        if value is DELETE:
            del node[leaf]
        else:
            node[leaf] = value
    return item


def run(*items):
    return loudness.convert(json.dumps(list(items)))


class ConvertTests(unittest.TestCase):
    def test_converts_to_plan_schema(self):
        result = run(make())
        self.assertEqual(result, [{
            'channels': 2,
            'expected_channels': 2,
            'lufs_x10': -160,
            'target_x10': -160,
            'tolerance_x10': 10,
            'peak_dbtp_x10': -15,
            'max_peak_x10': -10,
            'longest_silence_ms': 800,
            'max_silence_ms': 3000,
        }])
        self.assertEqual(list(result[0]), PLAN_KEYS)

    def test_batch_keeps_order(self):
        result = run(make(), make(('channels', 1)))
        self.assertEqual([r['channels'] for r in result], [2, 1])

    def test_rounding_ties_away_from_zero(self):
        cases = [('-16.05', -161), ('-16.04', -160), ('16.05', 161), ('-0.04', 0), (-23.45, -235)]
        for raw, expected in cases:
            with self.subTest(raw=raw):
                result = run(make(('loudnorm.input_i', raw)))
                self.assertEqual(result[0]['lufs_x10'], expected)

    def test_silence_rounds_to_milliseconds(self):
        for seconds, expected in [(0.0005, 1), (1.2345, 1235), (0, 0)]:
            with self.subTest(seconds=seconds):
                result = run(make(('longest_silence_s', seconds)))
                self.assertEqual(result[0]['longest_silence_ms'], expected)

    def test_rejects_bad_values(self):
        bad = [
            ('loudnorm.input_i', '-inf'),
            ('loudnorm.input_i', 'NaN'),
            ('loudnorm.input_i', float('nan')),
            ('loudnorm.input_tp', float('inf')),
            ('loudnorm.input_i', True),
            ('loudnorm.input_i', '1_0'),
            ('loudnorm.input_i', ' -16'),
            ('loudnorm.input_i', '-1e1'),
            ('loudnorm.input_i', 1000.5),
            ('loudnorm.input_tp', None),
            ('channels', True),
            ('channels', 2.0),
            ('channels', '2'),
            ('channels', 0),
            ('channels', 1025),
            ('policy.expected_channels', 33),
            ('policy.target_lufs', 0.5),
            ('policy.target_lufs', -100.5),
            ('policy.tolerance_lu', -0.1),
            ('policy.tolerance_lu', 10.5),
            ('policy.max_peak_dbtp', 0.1),
            ('policy.max_silence_s', -1),
            ('policy.max_silence_s', 1000000.5),
            ('longest_silence_s', -0.001),
            ('longest_silence_s', None),
            ('policy.extra', 1),
            ('loudnorm.input_tp', DELETE),
            ('policy', DELETE),
        ]
        for path, value in bad:
            with self.subTest(path=path, value=value), self.assertRaises(ValueError):
                run(make((path, value)))

    def test_rejects_bad_structure(self):
        dup = json.dumps([make()]).replace('"channels": 2', '"channels": 2, "channels": 2')
        self.assertIn('"channels": 2, "channels": 2', dup)
        for text in ['{}', '[]', '[1]', '[{}]', 'not json', dup]:
            with self.subTest(text=text[:30]), self.assertRaises(ValueError):
                loudness.convert(text)

    def test_error_names_item_and_field(self):
        with self.assertRaises(ValueError) as ctx:
            run(make(), make(('channels', 0)))
        self.assertIn('items[1].channels', str(ctx.exception))

    def test_excess_precision(self):
        raw = json.dumps([make()]).replace('"-16.04"', '-16.04' + '9' * 110)
        with self.assertRaisesRegex(ValueError, 'decimal'):
            loudness.convert(raw)


class MainTests(unittest.TestCase):
    def call(self, text):
        out, err = io.StringIO(), io.StringIO()
        with mock.patch('sys.stdin', io.StringIO(text)), redirect_stdout(out), redirect_stderr(err):
            code = loudness.main()
        return code, out.getvalue(), err.getvalue()

    def test_success_reports_rounding_policy(self):
        code, out, err = self.call(json.dumps([make()]))
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out), run(make()))
        self.assertIn('half away from zero', err)

    def test_failure_writes_nothing_to_stdout(self):
        code, out, err = self.call(json.dumps([make(('channels', 0))]))
        self.assertEqual(code, 1)
        self.assertEqual(out, '')
        self.assertTrue(err.startswith('error:'))


if __name__ == '__main__':
    unittest.main()
