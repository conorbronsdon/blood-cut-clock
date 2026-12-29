import copy
import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import episode as ep

HERE = Path(__file__).resolve().parent
q = json.dumps


def sp(a, b):
    return {'start': a, 'end': b}


def make():
    return {
        'frames': 7, 'num': 30000, 'den': 1001,
        'cuts': [sp(2, 3)],
        'audio': [
            {'source': sp(0, 3203), 'result': sp(0, 3203), 'adjustment': 0},
            {'source': sp(4805, 11211), 'result': sp(3203, 9610), 'adjustment': 1},
        ],
        'expected_ids': ['cap-b', 'cap-a'],
        'captions': [
            {'id': 'cap-a', 'caption': sp(1, 6), 'fragments': [
                {'source': sp(1, 2), 'result': sp(1, 2), 'offset': 0},
                {'source': sp(3, 6), 'result': sp(2, 5), 'offset': 2}]},
            {'id': 'cap-b', 'caption': sp(3, 5), 'fragments': [
                {'source': sp(3, 5), 'result': sp(2, 4), 'offset': 0}]},
        ],
    }


def line(i, code='ok', row=-1):
    return q({'version': 1, 'plan': i, 'code': code, 'row': row}) + '\n'


def fake(text, rc=0, err=b''):
    return lambda data: (rc, text.encode(), err)


class Rejects(unittest.TestCase):
    def fails(self, e, code, ids=None):
        with self.assertRaises(ep.EpisodeError) as cm:
            ep.build_plans(e)
        self.assertEqual(cm.exception.code, code)
        if ids is not None:
            self.assertEqual(cm.exception.ids, ids)

    def test_positive_order_and_sharing(self):
        e = make()
        before = copy.deepcopy(e)
        pairs = ep.build_plans(e)
        self.assertEqual([i for i, _ in pairs], ['cap-b', 'cap-a'])
        for _, p in pairs:
            self.assertEqual(list(p), ['frames', 'num', 'den', 'cuts', 'caption', 'audio', 'fragments'])
            self.assertIs(p['audio'], e['audio'])
        self.assertEqual(e, before)

    def test_manifest_failures(self):
        e = make()
        e['captions'].pop(1)
        self.fails(e, 'missing_caption', ['cap-b'])
        e = make()
        e['captions'].append({'id': 'cap-z', 'caption': sp(0, 1), 'fragments': []})
        self.fails(e, 'extra_caption', ['cap-z'])
        e = make()
        e['captions'].append(copy.deepcopy(e['captions'][0]))
        self.fails(e, 'duplicate_caption', ['cap-a'])
        e = make()
        e['expected_ids'].append('cap-a')
        self.fails(e, 'duplicate_expected')
        e = make()
        e.update(captions=[], expected_ids=[])
        self.fails(e, 'malformed')

    def test_bad_ids(self):
        for bad in ['', '  ', ' x', 7, None, 'a' * 201, 'a\nb']:
            e = make()
            e['expected_ids'][0] = bad
            self.fails(e, 'malformed', ['expected_ids'])
            e = make()
            e['captions'][0]['id'] = bad
            self.fails(e, 'malformed', ['captions[0]'])

    def test_bad_numbers(self):
        for bad in [True, 1.0, 2 ** 63, -2 ** 63 - 1, float('nan'), float('inf'), '7']:
            for path in [('frames',), ('audio', 1, 'adjustment'), ('cuts', 0, 'end'),
                         ('captions', 0, 'fragments', 0, 'offset'),
                         ('captions', 0, 'caption', 'start')]:
                e = make()
                t = e
                for k in path[:-1]:
                    t = t[k]
                t[path[-1]] = bad
                with self.subTest(bad=bad, path=path):
                    self.fails(e, 'malformed')

    def test_bad_rows_and_keys(self):
        e = make()
        del e['audio']
        self.fails(e, 'malformed')
        e = make()
        e['native'] = '/bin/true'
        self.fails(e, 'malformed')
        e = make()
        e['captions'][0]['caption'] = {'start': 1}
        self.fails(e, 'malformed', ['captions[0]'])
        e = make()
        e['audio'][0]['extra'] = 1
        self.fails(e, 'malformed', ['audio[0]'])
        e = make()
        e['cuts'][0] = [2, 3]
        self.fails(e, 'malformed', ['cuts[0]'])
        e = make()
        e['captions'][1]['fragments'] = [None]
        self.fails(e, 'malformed', ['captions[1]'])
        self.fails([], 'malformed')

    def test_strict_json(self):
        for text in ['[NaN]', '[Infinity]', '[1.5]', '[1e2]', '[', '',
                     '{' + q('a') + ':1,' + q('a') + ':2}']:
            with self.subTest(text=text), self.assertRaises(ep.EpisodeError):
                ep.loads(text)
        with self.assertRaises(ep.EpisodeError):
            ep.loads('[' * 100000)


class NativeParsing(unittest.TestCase):
    def fails(self, text, code, rc=0, err=b'', n=2):
        with self.assertRaises(ep.EpisodeError) as cm:
            ep.parse_native(rc, text.encode(), err, n)
        self.assertEqual(cm.exception.code, code)

    def test_good(self):
        r = ep.parse_native(1, (line(0) + line(1, 'caption_mismatch', 1)).encode(), b'', 2)
        self.assertEqual(r, [('ok', -1), ('caption_mismatch', 1)])

    def test_fail_closed(self):
        good = line(0) + line(1)
        self.fails(good[:-1], 'native_truncated')
        self.fails(good[:-5], 'native_truncated')
        self.fails('', 'native_truncated')
        self.fails(line(0), 'native_count')
        self.fails(good + line(2), 'native_count')
        self.fails(good, 'native_stderr', err=b'x')
        self.fails(good, 'native_status', rc=1)
        self.fails(good, 'native_status', rc=-9)
        self.fails(line(0) + line(1, 'audio_mismatch', 0), 'native_status', rc=0)
        self.fails(line(0) + line(0), 'native_malformed')
        self.fails(line(0) + line(1, 'bogus'), 'native_inconsistent')
        self.fails(line(0) + line(1, 'ok', 0), 'native_inconsistent')
        self.fails(line(0) + line(1, 'audio_mismatch', -1), 'native_inconsistent', rc=1)
        self.fails(line(0) + line(1, 'invalid_clock', 3), 'native_inconsistent', rc=2)
        self.fails(line(0) + '\n' + line(1), 'native_malformed', n=3)
        self.fails(line(0) + line(1).replace('1', 'true', 1), 'native_malformed')
        self.fails(line(0) + q({'version': 1, 'plan': 1, 'code': 'ok'}) + '\n', 'native_malformed')
        dup = '{' + ','.join(q(k) + ':1' for k in ('version', 'version')) + '}\n'
        self.fails(line(0) + dup, 'native_malformed')
        with self.assertRaises(ep.EpisodeError):
            ep.parse_native(0, b'\xff\n', b'', 1)

    def test_check_episode_maps_ids_and_batches(self):
        calls = []

        def run(data):
            n = len(json.loads(data))
            calls.append(n)
            return 0, ''.join(line(i) for i in range(n)).encode(), b''

        with mock.patch.object(ep, 'MAX_BATCH', 1):
            res = ep.check_episode(make(), run=run)
        self.assertEqual(calls, [1, 1])
        self.assertEqual([r['id'] for r in res], ['cap-b', 'cap-a'])
        calls.clear()
        res = ep.check_episode(make(), run=fake(line(0) + line(1, 'caption_mismatch', 1), rc=1))
        self.assertEqual([(r['id'], r['code']) for r in res], [('cap-b', 'ok'), ('cap-a', 'caption_mismatch')])

    def test_payload_includes_array_and_separator_bytes(self):
        episode = make()
        plans = [p for _, p in ep.build_plans(episode)]
        limit = len(json.dumps(plans, separators=(',', ':')).encode()) - 1
        native = mock.Mock(return_value=(0, line(0).encode(), b''))
        with mock.patch.object(ep, 'MAX_BATCH_BYTES', limit):
            ep.check_episode(episode, run=native)
        self.assertEqual(native.call_count, 2)
        for call in native.call_args_list:
            self.assertLessEqual(len(call.args[0]), limit)
        with mock.patch.object(ep, 'MAX_BATCH_BYTES', 2), self.assertRaisesRegex(ep.EpisodeError, 'plan_too_large'):
            ep.check_episode(episode, run=native)

    def test_impossible_rows_and_late_failure(self):
        for code, row in [('extra_audio', 2), ('missing_fragment', 0), ('caption_mismatch', 1)]:
            with self.subTest(code=code), self.assertRaisesRegex(ep.EpisodeError, 'native_inconsistent'):
                ep.check_episode(make(), run=fake(line(0, code, row) + line(1), rc=1))
        native = mock.Mock(side_effect=[(0, line(0).encode(), b''), (0, b'', b'')])
        with mock.patch.object(ep, 'MAX_BATCH', 1), self.assertRaisesRegex(ep.EpisodeError, 'native_truncated'):
            ep.check_episode(make(), run=native)

    @mock.patch.object(ep, 'NATIVE', Path(__file__))
    def test_timeout_and_launch_failure(self):
        for error in (subprocess.TimeoutExpired('cut-clock', 30), OSError()):
            with mock.patch.object(subprocess, 'run', side_effect=error), self.assertRaisesRegex(
                    ep.EpisodeError, 'native_failed'):
                ep.check_episode(make())

    def test_missing_or_external_executable(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / 'repo'
            root.mkdir()
            external = Path(tmp) / 'other'
            external.touch()
            with mock.patch.object(ep, 'ROOT', root):
                for path in (root / 'missing', external):
                    with mock.patch.object(ep, 'NATIVE', path), self.assertRaisesRegex(
                            ep.EpisodeError, 'native_unavailable'):
                        ep._run_native(b'[]')

    def test_unexpected_error_never_looks_like_a_report(self):
        with mock.patch.object(ep, 'check_episode', side_effect=RuntimeError()), \
                mock.patch.object(sys, 'stdout', io.StringIO()) as stdout, \
                mock.patch.object(sys, 'stderr', io.StringIO()):
            self.assertEqual(ep.main([str(HERE / 'example.json')]), 2)
            self.assertEqual(stdout.getvalue(), '')

    def test_wrong_count_discards_everything(self):
        with self.assertRaises(ep.EpisodeError):
            ep.check_episode(make(), run=fake(line(0)))
        with mock.patch.object(ep, 'MAX_BATCH', 1), self.assertRaises(ep.EpisodeError):
            ep.check_episode(make(), run=fake(line(0) + line(1)))


class RealNative(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not ep.NATIVE.is_file():
            raise AssertionError('native binary missing; build first: blood build -o cut-clock')

    def codes(self, e):
        return [(r['id'], r['code'], r['row']) for r in ep.check_episode(e)]

    def test_example_ok(self):
        e = ep.load_path(str(HERE / 'example.json'))
        self.assertEqual(self.codes(e), [('cap-b', 'ok', -1), ('cap-a', 'ok', -1)])

    def test_planted_caption_error_maps_to_id(self):
        e = make()
        e['captions'][0]['fragments'][1]['offset'] += 1
        self.assertEqual(self.codes(e), [('cap-b', 'ok', -1), ('cap-a', 'caption_mismatch', 1)])

    def test_planted_shared_audio_error(self):
        e = make()
        e['audio'][1]['result']['start'] = 3204
        self.assertEqual(self.codes(e), [('cap-b', 'audio_mismatch', 1), ('cap-a', 'audio_mismatch', 1)])

    def test_removed_caption_is_still_required(self):
        e = make()
        e['captions'][1].update(caption=sp(2, 3), fragments=[])
        self.assertEqual(self.codes(e)[0], ('cap-b', 'ok', -1))
        e['captions'].pop()
        with self.assertRaisesRegex(ep.EpisodeError, 'missing_caption'):
            self.codes(e)

    def test_invalid_clock_and_small_batches(self):
        e = make()
        e['num'] = 0
        with mock.patch.object(ep, 'MAX_BATCH', 1):
            self.assertEqual(self.codes(e), [('cap-b', 'invalid_clock', -1), ('cap-a', 'invalid_clock', -1)])

    def cli(self, text):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / 'e.json'
            p.write_text(text, encoding='utf-8')
            return subprocess.run([sys.executable, '-I', str(HERE / 'episode.py'), str(p)],
                                  capture_output=True, text=True, timeout=60, check=False)

    def test_cli_exit_codes(self):
        proc = self.cli((HERE / 'example.json').read_text(encoding='utf-8'))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertTrue(json.loads(proc.stdout)['ok'])
        e = make()
        e['captions'][0]['fragments'][0]['offset'] = 1
        proc = self.cli(q(e))
        self.assertEqual(proc.returncode, 1)
        self.assertFalse(json.loads(proc.stdout)['ok'])
        proc = self.cli('{' + q('frames') + ':1,' + q('frames') + ':1}')
        self.assertEqual((proc.returncode, proc.stdout), (2, ''))
        self.assertTrue(proc.stderr)

    def test_stdin_and_invalid_bytes(self):
        def invoke(data):
            return subprocess.run([sys.executable, '-I', str(HERE / 'episode.py'), '-'],
                                  input=data, capture_output=True, timeout=60, check=False)
        sample = (HERE / 'example.json').read_bytes()
        good = invoke(sample)
        self.assertEqual(good.returncode, 0, good.stderr)
        self.assertTrue(json.loads(good.stdout)['ok'])
        for invalid in (b'\xff', b'\xef\xbb\xbf' + sample, sample + b' ' * ep.MAX_INPUT):
            proc = invoke(invalid)
            self.assertEqual((proc.returncode, proc.stdout), (2, b''))


if __name__ == '__main__':
    unittest.main()
