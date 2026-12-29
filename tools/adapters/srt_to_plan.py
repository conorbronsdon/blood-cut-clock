'''Convert a strict UTF-8 SRT on stdin into a captioncheck JSON batch on stdout.

Only plain-text cues are accepted. Ordering, overlap, speed, duration and the
cue count are left to captioncheck: the expected count is passed through
unchanged so the checker compares it with the parsed cues independently.

Text uses the conservative NFC character profile in caption_text.py.
'''
import re

import caption_text

STAMP = '([0-9]{2}):([0-9]{2}):([0-9]{2}),([0-9]{3})'
TIMING = re.compile(STAMP + ' --> ' + STAMP)
MARKUP = '<>{}'


class SrtError(ValueError):
    pass


def _ms(h, m, s, ms):
    if int(m) > 59 or int(s) > 59:
        raise SrtError('minutes and seconds must be below 60')
    return ((int(h) * 60 + int(m)) * 60 + int(s)) * 1000 + int(ms)


def _parse_cue(block, number):
    lines = block.split('\n')
    if len(lines) < 3:
        raise SrtError('needs index, timing and text lines')
    if lines[0] != str(number):
        raise SrtError(f'index must be {number}')
    match = TIMING.fullmatch(lines[1])
    if not match:
        raise SrtError('malformed timing line')
    groups = match.groups()
    start, end = _ms(*groups[:4]), _ms(*groups[4:])
    characters = caption_text.count_text(lines[2:], MARKUP, SrtError)
    return {'start': start, 'end': end, 'characters': characters}


def parse_srt(data):
    try:
        text = data.decode('utf-8')
    except UnicodeDecodeError:
        raise SrtError('input is not valid UTF-8') from None
    if text.startswith('\ufeff'):
        raise SrtError('byte order mark is not supported')
    text = text.replace('\r\n', '\n')
    if '\r' in text:
        raise SrtError('bare carriage return')
    text = text.rstrip('\n')
    if not text:
        raise SrtError('no cues')
    cues = []
    for number, block in enumerate(text.split('\n\n'), 1):
        try:
            cues.append(_parse_cue(block, number))
        except SrtError as err:
            raise SrtError(f'cue {number}: {err}') from None
    return cues


def build_batch(data, duration_ms, expected_cues, max_cps):
    return [{
        'duration_ms': duration_ms,
        'expected_cues': expected_cues,
        'max_cps': max_cps,
        'cues': parse_srt(data),
    }]


def main(argv=None):
    return caption_text.run(build_batch, argv, __doc__.splitlines()[0])


if __name__ == '__main__':
    raise SystemExit(main())
