'''Turn explicit loudness measurements and policy into audiocheck Plan JSON.

Stdlib only; no subprocess and no file paths. Reads a JSON array from stdin,
writes a JSON array of Plan objects to stdout and the rounding policy to stderr.

Each input item has: loudnorm (FFmpeg loudnorm input_i and input_tp as numbers
or plain decimal strings; other loudnorm keys are ignored), channels (int),
longest_silence_s (seconds) and policy with expected_channels, target_lufs,
tolerance_lu, max_peak_dbtp and max_silence_s. Unknown keys elsewhere,
duplicate keys, NaN/Infinity, booleans and out-of-range values are rejected.

Usage: python loudness.py < measurements.json > plans.json
'''
import json
import re
import sys
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation, localcontext

ROUNDING_POLICY = (
    'decimal arithmetic, ties round half away from zero; '
    'LUFS, dBTP and LU values to tenths (x10); seconds to whole milliseconds'
)

_PLAIN = re.compile(r'-?[0-9]+([.][0-9]+)?', re.ASCII)


def _no_constant(name):
    raise ValueError('non-finite JSON constant: ' + name)


def _no_dupes(pairs):
    out = {}
    for key, value in pairs:
        if key in out:
            raise ValueError('duplicate key: ' + key)
        out[key] = value
    return out


def _obj(value, where, keys, strict=True):
    if not isinstance(value, dict):
        raise ValueError(where + ': expected object')  # noqa: TRY004 - malformed JSON value
    missing = [k for k in keys if k not in value]
    if missing:
        raise ValueError(where + ': missing ' + ', '.join(missing))
    extra = sorted(set(value) - set(keys))
    if strict and extra:
        raise ValueError(where + ': unknown ' + ', '.join(extra))
    return value


def _int(value, where, lo, hi):
    if type(value) is not int or not lo <= value <= hi:
        raise ValueError(f'{where}: expected integer in [{lo}, {hi}]')
    return value


def _num(value, where, lo, hi):
    if isinstance(value, str):
        if len(value) > 32 or not _PLAIN.fullmatch(value):
            raise ValueError(where + ': expected plain decimal string')
        value = Decimal(value)
    elif type(value) is int:
        value = Decimal(value)
    elif not isinstance(value, Decimal):
        raise ValueError(where + ': expected number')
    if not value.is_finite() or not lo <= value <= hi:
        raise ValueError(f'{where}: expected finite number in [{lo}, {hi}]')
    return value


def _scaled(value, factor):
    with localcontext() as ctx:
        ctx.prec = 100
        return int((value * factor).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def _decimal(token):
    # Bound decimal precision before multiplication so there is no double rounding.
    if len(token) > 32:
        raise ValueError('decimal exceeds 32 characters')
    try:
        return Decimal(token)
    except InvalidOperation as exc:
        raise ValueError('invalid decimal') from exc


def convert_item(item, where):
    keys = ('loudnorm', 'channels', 'longest_silence_s', 'policy')
    item = _obj(item, where, keys)
    ln = _obj(item['loudnorm'], where + '.loudnorm', ('input_i', 'input_tp'), strict=False)
    pol_keys = ('expected_channels', 'target_lufs', 'tolerance_lu', 'max_peak_dbtp', 'max_silence_s')
    pol = _obj(item['policy'], where + '.policy', pol_keys)
    p = where + '.policy.'
    return {
        'channels': _int(item['channels'], where + '.channels', 1, 1024),
        'expected_channels': _int(pol['expected_channels'], p + 'expected_channels', 1, 32),
        'lufs_x10': _scaled(_num(ln['input_i'], where + '.loudnorm.input_i', -1000, 1000), 10),
        'target_x10': _scaled(_num(pol['target_lufs'], p + 'target_lufs', -100, 0), 10),
        'tolerance_x10': _scaled(_num(pol['tolerance_lu'], p + 'tolerance_lu', 0, 10), 10),
        'peak_dbtp_x10': _scaled(_num(ln['input_tp'], where + '.loudnorm.input_tp', -1000, 1000), 10),
        'max_peak_x10': _scaled(_num(pol['max_peak_dbtp'], p + 'max_peak_dbtp', -100, 0), 10),
        'longest_silence_ms': _scaled(_num(item['longest_silence_s'], where + '.longest_silence_s', 0, 1000000), 1000),
        'max_silence_ms': _scaled(_num(pol['max_silence_s'], p + 'max_silence_s', 0, 1000000), 1000),
    }


def convert(text):
    items = json.loads(
        text,
        parse_float=_decimal,
        parse_constant=_no_constant,
        object_pairs_hook=_no_dupes,
    )
    if not isinstance(items, list) or not items:
        raise ValueError('expected a non-empty JSON array')
    return [convert_item(item, f'items[{i}]') for i, item in enumerate(items)]


def main():
    try:
        plans = convert(sys.stdin.read())
    except ValueError as exc:
        print(f'error: {exc}', file=sys.stderr)
        return 1
    print(json.dumps(plans))
    print('rounding: ' + ROUNDING_POLICY, file=sys.stderr)
    return 0


if __name__ == '__main__':
    sys.exit(main())
