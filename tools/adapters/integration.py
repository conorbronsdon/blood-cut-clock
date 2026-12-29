"""Exercise each adapter through its CLI, then pipe its bytes to a native checker."""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

from test_loudness import make
from test_rss import feed, item, obs


def check(root, name, expected, script, *args, data=b''):
    converted = subprocess.run([sys.executable, script, *args], input=data,
                               stdout=subprocess.PIPE, check=True)
    result = subprocess.run([root / name / 'check'], input=converted.stdout,
                            stdout=subprocess.PIPE, check=True)
    if result.stdout != expected:
        raise AssertionError(f'{script}: expected {expected!r}, got {result.stdout!r}')


def main(root):
    for script, data in [
        ('srt_to_plan.py', b'1\n00:00:00,000 --> 00:00:01,000\nHello\n'),
        ('webvtt.py', b'WEBVTT\n\n00:00.000 --> 00:01.000\nHello\n'),
    ]:
        flags = ('--duration-ms', '1000', '--expected-cues', '1', '--max-cps')
        check(root, 'caption', b'ok\n', script, *flags, '5', data=data)
        check(root, 'caption', b'too fast at 0\n', script, *flags, '4', data=data)

    readings = [make(), make(('loudnorm.input_tp', '-0.9'))]
    check(root, 'audio', b'ok\ninvalid peak\n', 'loudness.py',
          data=json.dumps(readings).encode())

    with tempfile.TemporaryDirectory() as temp:
        xml, readings = Path(temp) / 'feed.xml', Path(temp) / 'observations.json'
        xml.write_bytes(feed(item(), item(guid='ep-2', url='https://example.invalid/2.mp3')))
        readings.write_text(json.dumps({'ep-2': obs(actual_bytes=999), 'ep-1': obs()}),
                            encoding='utf-8')
        check(root, 'podcast', b'ok\nenclosure mismatch\n', 'rss_plan.py', xml, readings)


if __name__ == '__main__':
    main(Path(sys.argv[1]))
