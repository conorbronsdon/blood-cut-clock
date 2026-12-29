import json
import subprocess
import sys
import unittest
from pathlib import Path

import srt_to_plan as s

SCRIPT = Path(__file__).with_name('srt_to_plan.py')
T1 = '00:00:00,000 --> 00:00:01,000'
VALID = (
    '1\n00:00:00,000 --> 00:00:02,000\nHello there\n\n'
    '2\n00:00:02,500 --> 00:00:04,000\nTwo\nlines\n'
)
VALID_CUES = [
    {'start': 0, 'end': 2000, 'characters': 11},
    {'start': 2500, 'end': 4000, 'characters': 8},
]
ARGS = [('--duration-ms', '10000'), ('--expected-cues', '2'), ('--max-cps', '20')]


def flat(pairs):
    return [item for pair in pairs for item in pair]


def run(data, args):
    return subprocess.run([sys.executable, str(SCRIPT)] + args, input=data,
                          capture_output=True, check=False)


class ParseTests(unittest.TestCase):
    def test_valid(self):
        self.assertEqual(s.parse_srt(VALID.encode()), VALID_CUES)

    def test_crlf_and_trailing_blank_lines(self):
        data = VALID.replace('\n', '\r\n') + '\r\n'
        self.assertEqual(s.parse_srt(data.encode()), VALID_CUES)

    def test_counts_normalized_characters(self):
        data = '1\n' + T1 + '\nCafe\u0301 \u2615\n'
        self.assertEqual(s.parse_srt(data.encode())[0]['characters'], 6)

    def test_malformed(self):
        cases = {
            'empty': b'',
            'only newlines': b'\n\n',
            'invalid utf8': b'1\n' + T1.encode() + b'\n\xff\n',
            'bom': ('\ufeff' + VALID).encode(),
            'bare cr': VALID.replace('\n', '\r'),
            'missing index': T1 + '\nHello\n',
            'first index not 1': '2\n' + T1 + '\nHello\n',
            'index gap': VALID.replace('2\n00:00:02,500', '3\n00:00:02,500'),
            'duplicate index': VALID.replace('\n2\n', '\n1\n'),
            'leading zero index': '01\n' + T1 + '\nHello\n',
            'no text': '1\n' + T1 + '\n',
            'blank text line': '1\n' + T1 + '\n   \n',
            'triple newline': VALID.replace('\n\n', '\n\n\n'),
            'truncated cue': VALID + '\n3\n',
            'truncated timing': VALID + '\n3\n00:00:05,000 -->',
            'dot millis': '1\n00:00:00.000 --> 00:00:01,000\nHi\n',
            'bad arrow': '1\n00:00:00,000 -> 00:00:01,000\nHi\n',
            'minutes 60': '1\n00:60:00,000 --> 01:00:01,000\nHi\n',
            'seconds 60': '1\n00:00:60,000 --> 00:01:01,000\nHi\n',
            'short millis': '1\n00:00:00,00 --> 00:00:01,000\nHi\n',
            'positional coords': '1\n' + T1 + ' X1:0 X2:10\nHi\n',
            'unicode digits': '1\n\u0660\u0660:00:00,000 --> 00:00:01,000\nHi\n',
            'italic markup': '1\n' + T1 + '\n<i>Hi</i>\n',
            'ass markup': '1\n' + T1 + '\n{\\an8}Hi\n',
            'nul char': '1\n' + T1 + '\nH\x00i\n',
            'edge control char': '1\n' + T1 + '\nHi\x1f\n',
            'joined glyphs': '1\n' + T1 + '\na\u200db\n',
            'remaining combining mark': '1\n' + T1 + '\nz\u0305\n',
            'missing cue separator': VALID.replace('\n\n', '\n'),
        }
        for name, raw in cases.items():
            data = raw if isinstance(raw, bytes) else raw.encode()
            with self.subTest(name), self.assertRaises(s.SrtError):
                s.parse_srt(data)


class CliTests(unittest.TestCase):
    def test_batch_output(self):
        result = run(VALID.encode(), flat(ARGS))
        self.assertEqual(result.returncode, 0)
        self.assertEqual(json.loads(result.stdout), [{
            'duration_ms': 10000,
            'expected_cues': 2,
            'max_cps': 20,
            'cues': VALID_CUES,
        }])

    def test_expected_count_is_not_derived_from_input(self):
        args = ['--duration-ms', '10000', '--expected-cues', '5', '--max-cps', '20']
        result = run(VALID.encode(), args)
        self.assertEqual(result.returncode, 0)
        plan = json.loads(result.stdout)[0]
        self.assertEqual(plan['expected_cues'], 5)
        self.assertEqual(len(plan['cues']), 2)

    def test_rejection_writes_nothing_to_stdout(self):
        result = run(b'1\n' + T1.encode() + b'\n<b>Hi</b>\n', flat(ARGS))
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, b'')
        self.assertIn(b'error:', result.stderr)

    def test_each_argument_is_required(self):
        for i, pair in enumerate(ARGS):
            with self.subTest(pair[0]):
                result = run(VALID.encode(), flat(ARGS[:i] + ARGS[i + 1:]))
                self.assertEqual(result.returncode, 2)
                self.assertEqual(result.stdout, b'')

    def test_bad_numbers(self):
        for value in ('0', '-1', 'abc', '9223372036854775808'):
            with self.subTest(value):
                args = ['--duration-ms', '10000', '--expected-cues', '2',
                        '--max-cps', value]
                result = run(VALID.encode(), args)
                self.assertEqual(result.returncode, 2)
                self.assertEqual(result.stdout, b'')


if __name__ == '__main__':
    unittest.main()
