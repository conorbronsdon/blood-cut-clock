import contextlib
import io
import json
import os
import tempfile
import unittest

import rss_plan

ITUNES_NS = 'http://www.itunes.com/dtds/podcast-1.0.dtd'
PLAN_KEYS = [
    'duration_ms', 'feed_duration_ms', 'tolerance_ms', 'enclosure_bytes',
    'actual_bytes', 'last_chapter_ms', 'last_transcript_end_ms',
]


def item(guid='ep-1', url='https://example.invalid/ep-1.mp3', length='1000', duration='00:01:00'):
    attrs = ''
    if url is not None:
        attrs += f' url="{url}"'
    if length is not None:
        attrs += f' length="{length}"'
    parts = ['<title>Synthetic</title>', f'<enclosure{attrs} type="audio/mpeg"/>']
    if guid is not None:
        parts.append(f'<guid isPermaLink="false">{guid}</guid>')
    if duration is not None:
        parts.append(f'<itunes:duration>{duration}</itunes:duration>')
    return '<item>' + ''.join(parts) + '</item>'


def feed(*items):
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        f'<rss version="2.0" xmlns:itunes="{ITUNES_NS}"><channel>'
        '<title>Synthetic Show</title>' + ''.join(items) + '</channel></rss>'
    ).encode('utf-8')


def obs(**overrides):
    base = {
        'duration_ms': 60000,
        'actual_bytes': 1000,
        'last_chapter_ms': 59000,
        'last_transcript_end_ms': 60000,
    }
    base.update(overrides)
    return base


class DurationTests(unittest.TestCase):
    def test_valid_forms(self):
        cases = {
            '90': 90000,
            '01:00': 60000,
            '1:02:03': 3723000,
            '1:02:03.5': 3723500,
            '60:00': 3600000,
            '0.001': 1,
        }
        for text, expected in cases.items():
            with self.subTest(text=text):
                self.assertEqual(rss_plan.parse_duration_ms(text), expected)

    def test_invalid_forms(self):
        for text in ['', None, 'abc', '0', '00:00', '-5', '1:75', '1:2:3:4', '1.2.3', '1:60', '5.1234']:
            with self.subTest(text=text), self.assertRaises(rss_plan.RssPlanError):
                rss_plan.parse_duration_ms(text)


class LengthTests(unittest.TestCase):
    def test_valid(self):
        self.assertEqual(rss_plan.parse_length(' 1234 '), 1234)

    def test_invalid(self):
        for text in ['', None, '0', '-5', '12.5', 'abc', '1e3', str(2**63)]:
            with self.subTest(text=text), self.assertRaises(rss_plan.RssPlanError):
                rss_plan.parse_length(text)


class BuildPlanTests(unittest.TestCase):
    def assertRejected(self, data, observations, text=None):
        with self.assertRaises(rss_plan.RssPlanError) as ctx:
            rss_plan.build_plans(data, observations)
        if text:
            self.assertIn(text, str(ctx.exception))

    def test_happy_path(self):
        data = feed(
            item(),
            item(guid='ep-2', url='https://example.invalid/ep-2.mp3', length='2000', duration='90'),
        )
        observations = {
            'ep-1': obs(),
            'ep-2': obs(duration_ms=90300, actual_bytes=2000, tolerance_ms=400),
        }
        plans = rss_plan.build_plans(data, observations)
        self.assertEqual(plans[0], {
            'duration_ms': 60000,
            'feed_duration_ms': 60000,
            'tolerance_ms': 500,
            'enclosure_bytes': 1000,
            'actual_bytes': 1000,
            'last_chapter_ms': 59000,
            'last_transcript_end_ms': 60000,
        })
        self.assertEqual(list(plans[0]), PLAN_KEYS)
        self.assertEqual(plans[1]['feed_duration_ms'], 90000)
        self.assertEqual(plans[1]['duration_ms'], 90300)
        self.assertEqual(plans[1]['tolerance_ms'], 400)

    def test_empty_feed_rejected(self):
        self.assertRejected(feed(), {}, 'empty feed')

    def test_ambiguous_metadata(self):
        for extra in ('<guid>ep-2</guid>', '<enclosure/>',
                      '<itunes:duration>1</itunes:duration>'):
            data = feed(item().replace('</item>', extra + '</item>'))
            self.assertRejected(data, {'ep-1': obs()}, 'ambiguous')
        self.assertRejected(feed(item()).replace(b'</rss>', b'<channel/></rss>'),
                            {'ep-1': obs()}, 'channel')
        self.assertRejected(feed(item()), {'ep-1': obs(tolerence_ms=0)}, 'unknown')
        with self.assertRaisesRegex(rss_plan.RssPlanError, 'duplicate'):
            json.loads('{"ep":1,"ep":2}', object_pairs_hook=rss_plan.unique_keys)

    def test_requires_utf8(self):
        self.assertRejected(feed(item()).decode().encode('utf-16'), {}, 'UTF-8')

    def test_mismatches_are_left_to_the_checker(self):
        plans = rss_plan.build_plans(feed(item()), {'ep-1': obs(actual_bytes=999)})
        self.assertEqual(plans[0]['enclosure_bytes'], 1000)
        self.assertEqual(plans[0]['actual_bytes'], 999)

    def test_missing_or_empty_guid(self):
        self.assertRejected(feed(item(guid=None)), {}, 'missing guid')
        self.assertRejected(feed(item(guid='  ')), {}, 'missing guid')

    def test_duplicate_guid(self):
        data = feed(item(), item(url='https://example.invalid/other.mp3'))
        self.assertRejected(data, {'ep-1': obs()}, 'duplicate guid')

    def test_duplicate_enclosure(self):
        data = feed(item(), item(guid='ep-2'))
        self.assertRejected(data, {'ep-1': obs(), 'ep-2': obs()}, 'duplicate enclosure')

    def test_missing_enclosure_url(self):
        self.assertRejected(feed(item(url=None)), {'ep-1': obs()}, 'enclosure url')

    def test_invalid_byte_length(self):
        for length in [None, '', '0', '-1', '1.5', 'many']:
            with self.subTest(length=length):
                self.assertRejected(feed(item(length=length)), {'ep-1': obs()}, 'enclosure length')

    def test_invalid_feed_duration(self):
        for duration in [None, '', '0', 'abc', '1:99']:
            with self.subTest(duration=duration):
                self.assertRejected(feed(item(duration=duration)), {'ep-1': obs()}, 'duration')

    def test_invalid_observation_values(self):
        cases = [
            {'duration_ms': 0},
            {'duration_ms': True},
            {'duration_ms': 1.5},
            {'duration_ms': '60000'},
            {'actual_bytes': 0},
            {'actual_bytes': -4},
            {'last_chapter_ms': -1},
            {'last_transcript_end_ms': 0},
            {'tolerance_ms': -1},
            {'tolerance_ms': 1001},
        ]
        for override in cases:
            with self.subTest(override=override):
                self.assertRejected(feed(item()), {'ep-1': obs(**override)})

    def test_missing_observation_key(self):
        partial = obs()
        del partial['actual_bytes']
        self.assertRejected(feed(item()), {'ep-1': partial}, 'actual_bytes')

    def test_missing_observation(self):
        self.assertRejected(feed(item()), {}, 'missing media observation')

    def test_unknown_observation(self):
        self.assertRejected(feed(item()), {'ep-1': obs(), 'ghost': obs()}, 'unknown guid')

    def test_observations_must_be_object(self):
        self.assertRejected(feed(item()), [obs()], 'JSON object')

    def test_bad_documents(self):
        self.assertRejected(b'<rss', {}, 'invalid XML')
        self.assertRejected(b'<feed/>', {}, 'RSS 2.0')
        self.assertRejected(b'<rss version="2.0"/>', {}, 'channel')

    def test_doctype_rejected(self):
        data = b'<!DOCTYPE rss [<!ENTITY a "b">]>' + feed(item())
        self.assertRejected(data, {'ep-1': obs()}, 'DOCTYPE')


class CliTests(unittest.TestCase):
    def run_main(self, feed_bytes, observations):
        with tempfile.TemporaryDirectory() as tmp:
            feed_path = os.path.join(tmp, 'feed.xml')
            obs_path = os.path.join(tmp, 'obs.json')
            with open(feed_path, 'wb') as handle:
                handle.write(feed_bytes)
            with open(obs_path, 'w', encoding='utf-8') as handle:
                json.dump(observations, handle)
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = rss_plan.main([feed_path, obs_path])
        return code, out.getvalue(), err.getvalue()

    def test_success_prints_json_array(self):
        code, out, err = self.run_main(feed(item()), {'ep-1': obs()})
        self.assertEqual(code, 0)
        self.assertEqual(err, '')
        plans = json.loads(out)
        self.assertEqual(len(plans), 1)
        self.assertEqual(list(plans[0]), PLAN_KEYS)

    def test_failure_reports_error(self):
        code, out, err = self.run_main(feed(item(), item()), {'ep-1': obs()})
        self.assertEqual(code, 1)
        self.assertEqual(out, '')
        self.assertIn('duplicate guid', err)

    def test_usage(self):
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            self.assertEqual(rss_plan.main([]), 2)
        self.assertIn('usage', err.getvalue())

    def test_missing_file(self):
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            self.assertEqual(rss_plan.main(['/nonexistent/feed.xml', '/nonexistent/obs.json']), 1)


if __name__ == '__main__':
    unittest.main()
