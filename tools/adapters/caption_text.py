"""Shared command line and deliberately narrow text profile for caption plans."""
import argparse
import json
import re
import sys
import unicodedata


def count_text(lines, markup, error):
    # Each supported NFC letter, number, symbol, space or punctuation mark
    # represents a single cluster. Reject unsupported sequences rather than
    # silently counting their individual code points.
    total = 0
    for line in lines:
        text = unicodedata.normalize('NFC', line)
        for ch in text:
            if ch in markup:
                raise error('unsupported markup')
            if not (' ' <= ch <= '~' or '\u00a0' <= ch <= '\u024f'
                    or '\u2000' <= ch <= '\u206f' or '\u2600' <= ch <= '\u26ff'):
                raise error('unsupported character or grapheme sequence')
            if unicodedata.category(ch)[0] in 'CM' or ch in '\u2028\u2029':
                raise error('unsupported control or combining character')
        if not text.strip():
            raise error('blank text line')
        total += len(text.strip())
    return total


def _positive(value):
    if not re.fullmatch('[0-9]{1,19}', value) or not 1 <= int(value) < 2**63:
        raise argparse.ArgumentTypeError('expected a positive signed 64-bit integer')
    return int(value)


def run(build_batch, argv, description):
    parser = argparse.ArgumentParser(description=description, allow_abbrev=False)
    parser.add_argument('--duration-ms', type=_positive, required=True)
    parser.add_argument('--expected-cues', type=_positive, required=True,
                        help='independently known cue count')
    parser.add_argument('--max-cps', type=_positive, required=True)
    args = parser.parse_args(argv)
    try:
        batch = build_batch(sys.stdin.buffer.read(), args.duration_ms,
                            args.expected_cues, args.max_cps)
    except ValueError as err:
        print(f'error: {err}', file=sys.stderr)
        return 1
    print(json.dumps(batch))
    return 0
