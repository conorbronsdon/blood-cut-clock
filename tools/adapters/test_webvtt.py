import io
import json
import types
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest import mock

import webvtt

T1 = '00:01.000 --> 00:02.500'
T2 = '00:03.000 --> 00:04.000'
CUE = T1 + '\nHello'


def doc(*blocks):
    return ('WEBVTT\n\n' + '\n\n'.join(blocks) + '\n').encode('utf-8')


def run(data, *args):
    out, err = io.StringIO(), io.StringIO()
    stdin = types.SimpleNamespace(buffer=io.BytesIO(data))
    with mock.patch('sys.stdin', stdin), redirect_stdout(out), redirect_stderr(err):
        code = webvtt.main(list(args))
    return code, out.getvalue(), err.getvalue()


ARGS = ('--duration-ms', '10000', '--expected-cues', '1', '--max-cps', '20')


class ParseTests(unittest.TestCase):
    def test_minimal(self):
        self.assertEqual(webvtt.parse_vtt(doc(CUE)),
                         [{'start': 1000, 'end': 2500, 'characters': 5}])

    def test_hours_identifiers_multiline_strip(self):
        data = doc('intro\n01:02:03.004 --> 01:02:04.000\n  ab  \ncd \u00e9',
                   '2\n00:05.000 --> 00:06.000\nx')
        self.assertEqual(webvtt.parse_vtt(data), [
            {'start': 3723004, 'end': 3724000, 'characters': 6},
            {'start': 5000, 'end': 6000, 'characters': 1},
        ])

    def test_crlf_and_trailing_blank_lines(self):
        data = doc(CUE).replace(b'\n', b'\r\n') + b'\r\n\r\n'
        self.assertEqual(len(webvtt.parse_vtt(data)), 1)

    def test_rejects(self):
        bad = {
            'bom': b'\xef\xbb\xbf' + doc(CUE),
            'utf8': b'WEBVTT\n\n\xff',
            'bare cr': doc(CUE).replace(b'Hello', b'Hel\rlo'),
            'empty': b'',
            'no header': (CUE + '\n').encode(),
            'lowercase header': b'webvtt\n\n' + CUE.encode(),
            'header text': b'WEBVTT - title\n\n' + CUE.encode(),
            'header metadata': b'WEBVTT\nKind: captions\n\n' + CUE.encode(),
            'no blank after header': b'WEBVTT\n' + CUE.encode(),
            'header only': b'WEBVTT\n',
            'note': doc('NOTE hi', CUE),
            'style': doc('STYLE\n::cue {}', CUE),
            'region': doc('REGION\nid:a', CUE),
            'settings': doc(T1 + ' align:start\nHi'),
            'comma': doc('00:01,000 --> 00:02,000\nHi'),
            'one digit hour': doc('1:00:01.000 --> 1:00:02.000\nHi'),
            'too many hour digits': doc('0000000001:00:01.000 --> 0000000001:00:02.000\nHi'),
            'extra spaces': doc('00:01.000  -->  00:02.000\nHi'),
            'minute 60': doc('60:00.000 --> 61:00.000\nHi'),
            'second 60': doc('00:60.000 --> 00:61.000\nHi'),
            'no text': doc(T1),
            'id without text': doc('a\n' + T1),
            'blank id': doc(' \n' + T1 + '\nHi'),
            'tag': doc(T1 + '\n<b>Hi</b>'),
            'entity': doc(T1 + '\nA &amp; B'),
            'arrow in text': doc(T1 + '\na --> b'),
            'tab in text': doc(T1 + '\na\tb'),
            'whitespace line': doc(T1 + '\n   '),
            'extra blank line': ('WEBVTT\n\n' + CUE + '\n\n\n' + T2 + '\nHi\n').encode(),
            'duplicate id': doc('a\n' + T1 + '\nHi', 'a\n' + T2 + '\nHi'),
            'variation selector': doc(T1 + '\n\u2615\ufe0f'),
        }
        for name, data in bad.items():
            with self.subTest(name), self.assertRaises(webvtt.VttError):
                webvtt.parse_vtt(data)

    def test_error_names_cue_number(self):
        with self.assertRaises(webvtt.VttError) as ctx:
            webvtt.parse_vtt(doc(CUE, T2 + '\n<i>x</i>'))
        self.assertTrue(str(ctx.exception).startswith('cue 2: '))


class BatchAndCliTests(unittest.TestCase):
    def test_batch_shape(self):
        self.assertEqual(webvtt.build_batch(doc(CUE), 9, 3, 7), [{
            'duration_ms': 9, 'expected_cues': 3, 'max_cps': 7,
            'cues': [{'start': 1000, 'end': 2500, 'characters': 5}],
        }])

    def test_cli_success(self):
        code, out, err = run(doc(CUE), *ARGS)
        self.assertEqual((code, err), (0, ''))
        self.assertEqual(json.loads(out)[0]['expected_cues'], 1)
        self.assertTrue(out.endswith('\n'))

    def test_cli_malformed_input(self):
        code, out, err = run(b'not vtt', *ARGS)
        self.assertEqual((code, out), (1, ''))
        self.assertTrue(err.startswith('error: '))

    def test_cli_rejects_bad_numbers_and_missing_args(self):
        for args in (('--duration-ms', '0', '--expected-cues', '1', '--max-cps', '1'),
                     ('--duration-ms', 'x', '--expected-cues', '1', '--max-cps', '1'),
                     ('--duration-ms', '9223372036854775808', '--expected-cues', '1', '--max-cps', '1'),
                     ('--duration-ms', '1',)):
            with self.subTest(args):
                with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as ctx:
                    run(doc(CUE), *args)
                self.assertEqual(ctx.exception.code, 2)


if __name__ == '__main__':
    unittest.main()
