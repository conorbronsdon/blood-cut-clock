'''Adapt a local, trusted RSS 2.0 feed plus media observations to podcastcheck plans.

Usage: python rss_plan.py FEED.xml OBSERVATIONS.json

OBSERVATIONS.json maps each item GUID to measured media values:

    {"ep-001": {"duration_ms": 60000, "actual_bytes": 1000,
               "last_chapter_ms": 59000, "last_transcript_end_ms": 60000,
               "tolerance_ms": 500}}

tolerance_ms is optional (default 500, allowed 0..1000). Nothing is fetched:
enclosure URLs are only compared as opaque strings. Output is a JSON array of
plans, one per feed item, in feed order, ready for the podcastcheck program.

The feed is assumed trusted; DOCTYPE/ENTITY declarations are still rejected
as a cheap guard against entity expansion.
'''
import json
import re
import sys
import xml.etree.ElementTree as ET

ITUNES_DURATION = '{http://www.itunes.com/dtds/podcast-1.0.dtd}duration'
DEFAULT_TOLERANCE_MS = 500
MAX_TOLERANCE_MS = 1000
MAX_I64 = 2**63 - 1
_CLOCK = re.compile(r'([0-9]+(?::[0-9]{1,2}){0,2})(?:\.([0-9]{1,3}))?')
_DIGITS = re.compile(r'[0-9]+')


class RssPlanError(ValueError):
    '''Raised when the feed or observations cannot be turned into plans.'''


def parse_duration_ms(text):
    '''Parse itunes:duration (SS, MM:SS or HH:MM:SS, optional .mmm) to ms.'''
    match = _CLOCK.fullmatch((text or '').strip())
    if not match:
        raise RssPlanError(f'invalid duration: {text!r}')
    parts = [int(p) for p in match.group(1).split(':')]
    if any(p >= 60 for p in parts[1:]):
        raise RssPlanError(f'invalid duration: {text!r}')
    seconds = 0
    for part in parts:
        seconds = seconds * 60 + part
    millis = seconds * 1000 + int((match.group(2) or '0').ljust(3, '0'))
    if not 1 <= millis <= MAX_I64:
        raise RssPlanError(f'invalid duration: {text!r}')
    return millis


def parse_length(text):
    '''Parse an enclosure length attribute: positive base-10 integer.'''
    value = (text or '').strip()
    if not _DIGITS.fullmatch(value) or not 1 <= int(value) <= MAX_I64:
        raise RssPlanError(f'invalid enclosure length: {text!r}')
    return int(value)


def parse_feed(data):
    '''Return [{guid, url, feed_duration_ms, enclosure_bytes}] from RSS bytes.'''
    try:
        text = data.decode('utf-8-sig')
    except UnicodeDecodeError as exc:
        raise RssPlanError('expected UTF-8 XML') from exc
    if '\x00' in text:
        raise RssPlanError('expected UTF-8 XML')
    if '<!DOCTYPE' in text or '<!ENTITY' in text:
        raise RssPlanError('DOCTYPE and ENTITY declarations are not allowed')
    try:
        root = ET.fromstring(text)
    except ET.ParseError as exc:
        raise RssPlanError(f'invalid XML: {exc}') from exc
    if root.tag != 'rss' or root.get('version') != '2.0':
        raise RssPlanError('not an RSS 2.0 document')
    if len(root.findall('channel')) != 1:
        raise RssPlanError('expected one channel')
    channel = root.find('channel')

    items = []
    guids = set()
    urls = set()
    for number, item in enumerate(channel.findall('item'), 1):
        for field in ('guid', 'enclosure', ITUNES_DURATION):
            nodes = item.findall(field)
            if len(nodes) > 1 or any(len(node) for node in nodes):
                raise RssPlanError(f'item {number}: ambiguous {field}')
        guid = (item.findtext('guid') or '').strip()
        if not guid:
            raise RssPlanError(f'item {number}: missing guid')
        if guid in guids:
            raise RssPlanError(f'duplicate guid: {guid}')
        enclosure = item.find('enclosure')
        url = (enclosure.get('url') or '').strip() if enclosure is not None else ''
        if not url:
            raise RssPlanError(f'item {guid}: missing enclosure url')
        if url in urls:
            raise RssPlanError(f'duplicate enclosure: {url}')
        try:
            enclosure_bytes = parse_length(enclosure.get('length'))
            feed_duration_ms = parse_duration_ms(item.findtext(ITUNES_DURATION))
        except RssPlanError as exc:
            raise RssPlanError(f'item {guid}: {exc}') from None
        guids.add(guid)
        urls.add(url)
        items.append({
            'guid': guid,
            'url': url,
            'feed_duration_ms': feed_duration_ms,
            'enclosure_bytes': enclosure_bytes,
        })
    if not items:
        raise RssPlanError('empty feed')
    return items


def _int(obs, key, guid, minimum, maximum=MAX_I64):
    value = obs.get(key)
    if isinstance(value, bool) or not isinstance(value, int) or not minimum <= value <= maximum:
        raise RssPlanError(f'{guid}: invalid or missing {key}')
    return value


def build_plans(feed_data, observations):
    '''Combine feed bytes and an observations dict into a list of plan dicts.'''
    items = parse_feed(feed_data)
    if not isinstance(observations, dict):
        raise RssPlanError('observations must be a JSON object keyed by guid')
    unknown = sorted(set(observations) - {i['guid'] for i in items})
    if unknown:
        raise RssPlanError(f'observations for unknown guid: {unknown[0]}')

    plans = []
    for item in items:
        guid = item['guid']
        obs = observations.get(guid)
        if not isinstance(obs, dict):
            raise RssPlanError(f'{guid}: missing media observation')
        if set(obs) - {'duration_ms', 'actual_bytes', 'last_chapter_ms',
                       'last_transcript_end_ms', 'tolerance_ms'}:
            raise RssPlanError(f'{guid}: unknown observation field')
        if 'tolerance_ms' in obs:
            tolerance = _int(obs, 'tolerance_ms', guid, 0, MAX_TOLERANCE_MS)
        else:
            tolerance = DEFAULT_TOLERANCE_MS
        plans.append({
            'duration_ms': _int(obs, 'duration_ms', guid, 1),
            'feed_duration_ms': item['feed_duration_ms'],
            'tolerance_ms': tolerance,
            'enclosure_bytes': item['enclosure_bytes'],
            'actual_bytes': _int(obs, 'actual_bytes', guid, 1),
            'last_chapter_ms': _int(obs, 'last_chapter_ms', guid, 0),
            'last_transcript_end_ms': _int(obs, 'last_transcript_end_ms', guid, 1),
        })
    return plans


def unique_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise RssPlanError('duplicate observation key')
        result[key] = value
    return result


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 2:
        print('usage: rss_plan.py FEED.xml OBSERVATIONS.json', file=sys.stderr)
        return 2
    try:
        with open(argv[0], 'rb') as handle:
            feed_data = handle.read()
        with open(argv[1], encoding='utf-8') as handle:
            observations = json.load(handle, object_pairs_hook=unique_keys)
        plans = build_plans(feed_data, observations)
    except (OSError, ValueError) as exc:
        print(f'error: {exc}', file=sys.stderr)
        return 1
    print(json.dumps(plans))
    return 0


if __name__ == '__main__':
    sys.exit(main())
