'''Convert a strict UTF-8 plain-text WebVTT on stdin into a captioncheck JSON batch on stdout.

Accepted: a bare WEBVTT header, then cues with an optional unique identifier,
an exact timing line (mm:ss.mmm or hh:mm:ss.mmm, no cue settings) and one or
more text lines. NOTE, STYLE and REGION blocks, header metadata, cue settings,
tags, character references, a byte order mark and bare carriage returns are
rejected. Ordering, overlap, speed, duration and the cue count are left to
captioncheck: the expected count is passed through unchanged.

Text uses the conservative NFC character profile in caption_text.py.
'''
import re
import unicodedata

import caption_text

STAMP = '(?:([0-9]{2,9}):)?([0-9]{2}):([0-9]{2})[.]([0-9]{3})'
TIMING = re.compile(STAMP + ' --> ' + STAMP)
UNSUPPORTED_BLOCK = re.compile('(NOTE|STYLE|REGION)([ \t]|$)')
MARKUP = '<>&'


class VttError(ValueError):
    pass


def _ms(h, m, s, ms):
    if int(m) > 59 or int(s) > 59:
        raise VttError('minutes and seconds must be below 60')
    return ((int(h or 0) * 60 + int(m)) * 60 + int(s)) * 1000 + int(ms)


def _no_controls(line):
    for ch in line:
        if unicodedata.category(ch) == 'Cc':
            raise VttError('control character')


def _parse_cue(block, seen_ids):
    if not block or block.startswith('\n'):
        raise VttError('unexpected blank line')
    lines = block.split('\n')
    if UNSUPPORTED_BLOCK.match(lines[0]):
        raise VttError('NOTE, STYLE and REGION blocks are not supported')
    if '-->' not in lines[0]:
        ident = lines.pop(0)
        if not ident.strip():
            raise VttError('blank cue identifier')
        _no_controls(ident)
        if ident in seen_ids:
            raise VttError('duplicate cue identifier')
        seen_ids.add(ident)
    if len(lines) < 2:
        raise VttError('needs timing and text lines')
    match = TIMING.fullmatch(lines[0])
    if not match:
        raise VttError('malformed timing line (cue settings are not supported)')
    groups = match.groups()
    start, end = _ms(*groups[:4]), _ms(*groups[4:])
    characters = caption_text.count_text(lines[1:], MARKUP, VttError)
    return {'start': start, 'end': end, 'characters': characters}


def parse_vtt(data):
    try:
        text = data.decode('utf-8')
    except UnicodeDecodeError:
        raise VttError('input is not valid UTF-8') from None
    if text.startswith('\ufeff'):
        raise VttError('byte order mark is not supported')
    text = text.replace('\r\n', '\n')
    if '\r' in text:
        raise VttError('bare carriage return')
    text = text.rstrip('\n')
    blocks = text.split('\n\n')
    if blocks[0] != 'WEBVTT':
        raise VttError('header must be exactly WEBVTT followed by a blank line')
    if len(blocks) == 1:
        raise VttError('no cues')
    cues = []
    seen_ids = set()
    for number, block in enumerate(blocks[1:], 1):
        try:
            cues.append(_parse_cue(block, seen_ids))
        except VttError as err:
            raise VttError(f'cue {number}: {err}') from None
    return cues


def build_batch(data, duration_ms, expected_cues, max_cps):
    return [{
        'duration_ms': duration_ms,
        'expected_cues': expected_cues,
        'max_cps': max_cps,
        'cues': parse_vtt(data),
    }]


def main(argv=None):
    return caption_text.run(build_batch, argv, __doc__.splitlines()[0])


if __name__ == '__main__':
    raise SystemExit(main())
