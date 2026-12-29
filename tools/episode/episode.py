'''Hardened whole-episode adapter for the native Cut Clock checker.

Splits shared episode data into single-caption plans, runs the repo-built binary
in bounded batches with --strict --json, and maps each diagnostic to its
manifest ID. Malformed input or any malformed native response fails the whole
run with no partial results. stdlib only; no shell, no network.
'''
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
NATIVE = ROOT / ('cut-clock.exe' if os.name == 'nt' else 'cut-clock')
FIELDS = ('frames', 'num', 'den', 'cuts', 'audio', 'expected_ids', 'captions')
I64 = 2 ** 63
MAX_INPUT = 16 << 20
MAX_IDS = 10000
MAX_ID_LEN = 200
MAX_BATCH = 64
MAX_BATCH_BYTES = 4 << 20
TIMEOUT = 30
MISMATCH = {'audio_mismatch', 'caption_mismatch', 'missing_audio', 'extra_audio',
            'missing_fragment', 'extra_fragment'}
INVALID = {'invalid_clock', 'clock_overflow', 'invalid_caption', 'invalid_cuts',
           'empty_timeline'}


class EpisodeError(ValueError):
    def __init__(self, code, ids=()):
        self.code = code
        self.ids = list(ids)
        super().__init__(code + ': ' + json.dumps(self.ids))


def _pairs(pairs):
    d = {}
    for k, v in pairs:
        if k in d:
            raise ValueError('duplicate key')
        d[k] = v
    return d


def _reject(_):
    raise ValueError('float or non-finite number')


def loads(text):
    '''Strict JSON: no duplicate keys, floats, NaN or Infinity.'''
    try:
        return json.loads(text, object_pairs_hook=_pairs,
                          parse_float=_reject, parse_constant=_reject)
    except (ValueError, RecursionError) as e:
        raise EpisodeError('malformed', ['json: ' + str(e)[:80]])


def _int(v):
    return type(v) is int and -I64 <= v < I64


def _keys(o, names):
    return isinstance(o, dict) and set(o) == set(names)


def _span(s):
    return _keys(s, ('start', 'end')) and _int(s['start']) and _int(s['end'])


def _row(r, extra):
    return (_keys(r, ('source', 'result', extra)) and _span(r['source'])
            and _span(r['result']) and _int(r[extra]))


def _id(s):
    return (isinstance(s, str) and 0 < len(s) <= MAX_ID_LEN
            and s == s.strip() and s.isprintable())


def _caption(c):
    return (_keys(c, ('id', 'caption', 'fragments')) and _id(c['id'])
            and _span(c['caption']) and isinstance(c['fragments'], list)
            and all(_row(f, 'offset') for f in c['fragments']))


def _bad_rows(name, rows, ok):
    for n, row in enumerate(rows):
        if not ok(row):
            return [f'{name}[{n}]']
    return []


def _dups(items):
    seen, out = set(), {}
    for x in items:
        if x in seen:
            out[x] = None
        seen.add(x)
    return list(out)


def build_plans(episode):
    '''Return [(id, plan)] in manifest order. Lists are shared, not copied.

    Raises EpisodeError: malformed, duplicate_expected, duplicate_caption,
    extra_caption or missing_caption. Cut Clock checks the timing geometry.
    '''
    if not isinstance(episode, dict) or set(episode) != set(FIELDS):
        raise EpisodeError('malformed', ['episode'])
    bad = [k for k in FIELDS[:3] if not _int(episode[k])]
    bad += [k for k in FIELDS[3:] if not isinstance(episode[k], list)]
    if bad:
        raise EpisodeError('malformed', bad)
    expected, captions = episode['expected_ids'], episode['captions']
    if not 0 < len(expected) <= MAX_IDS:
        raise EpisodeError('malformed', ['expected_ids'])
    if len(captions) > MAX_IDS:
        raise EpisodeError('malformed', ['captions'])
    bad = [] if all(_id(i) for i in expected) else ['expected_ids']
    bad += _bad_rows('cuts', episode['cuts'], _span)
    bad += _bad_rows('audio', episode['audio'], lambda r: _row(r, 'adjustment'))
    bad += _bad_rows('captions', captions, _caption)
    if bad:
        raise EpisodeError('malformed', bad)

    dup = _dups(expected)
    if dup:
        raise EpisodeError('duplicate_expected', dup)
    got = [c['id'] for c in captions]
    dup = _dups(got)
    if dup:
        raise EpisodeError('duplicate_caption', dup)
    want, have = set(expected), set(got)
    extra = [i for i in got if i not in want]
    if extra:
        raise EpisodeError('extra_caption', extra)
    missing = [i for i in expected if i not in have]
    if missing:
        raise EpisodeError('missing_caption', missing)

    by_id = {c['id']: c for c in captions}
    out = []
    for i in expected:
        c = by_id[i]
        out.append((i, {
            'frames': episode['frames'], 'num': episode['num'], 'den': episode['den'],
            'cuts': episode['cuts'],
            'caption': {'start': c['caption']['start'], 'end': c['caption']['end']},
            'audio': episode['audio'], 'fragments': c['fragments'],
        }))
    return out


def parse_native(rc, out, err, n):
    '''Validate a native --strict --json response for n plans; return [(code, row)].'''
    if err:
        raise EpisodeError('native_stderr')
    try:
        text = out.decode('utf-8')
    except UnicodeDecodeError:
        raise EpisodeError('native_malformed', ['utf-8'])
    if not text.endswith('\n'):
        raise EpisodeError('native_truncated')
    lines = text[:-1].split('\n')
    if len(lines) != n:
        raise EpisodeError('native_count', [str(len(lines)), str(n)])
    recs, worst = [], 0
    for i, line in enumerate(lines):
        try:
            d = loads(line)
        except EpisodeError:
            raise EpisodeError('native_malformed', [f'line {i}']) from None
        if not (_keys(d, ('version', 'plan', 'code', 'row')) and d['version'] == 1
                and _int(d['version']) and _int(d['plan']) and d['plan'] == i
                and isinstance(d['code'], str) and _int(d['row'])):
            raise EpisodeError('native_malformed', [f'line {i}'])
        code, row = d['code'], d['row']
        if code == 'ok':
            status, good = 0, row == -1
        elif code in MISMATCH:
            status, good = 1, row >= 0
        elif code in INVALID:
            status, good = 2, row == -1
        else:
            status, good = 0, False
        if not good:
            raise EpisodeError('native_inconsistent', [f'line {i}'])
        worst = max(worst, status)
        recs.append((code, row))
    if rc != worst:
        raise EpisodeError('native_status', [str(rc)])
    return recs


def _run_native(data):
    '''Run the fixed repo-relative binary. The path never comes from input.'''
    try:
        exe = NATIVE.resolve()
        if not exe.is_file() or ROOT not in exe.parents:
            raise EpisodeError('native_unavailable')
        p = subprocess.run([str(exe), '--strict', '--json'], input=data,
                           capture_output=True, timeout=TIMEOUT, shell=False, check=False)
    except (OSError, RuntimeError, subprocess.SubprocessError) as e:
        raise EpisodeError('native_failed', [type(e).__name__])
    return p.returncode, p.stdout, p.stderr


def check_episode(episode, run=_run_native):
    '''Return [{id, code, row}] in manifest order, or raise (no partial results).'''
    pairs = build_plans(episode)
    results, batch, blobs, size = [], [], [], 2  # JSON array brackets

    def flush():
        rc, out, err = run(b'[' + b','.join(blobs) + b']')
        for (i, plan), (code, row) in zip(batch, parse_native(rc, out, err, len(batch)), strict=True):
            if code in MISMATCH:
                rows = plan['audio'] if 'audio' in code else plan['fragments']
                valid = row == len(rows) if code.startswith('missing_') else row < len(rows)
                if not valid:
                    raise EpisodeError('native_inconsistent', [i])
            results.append({'id': i, 'code': code, 'row': row})
        batch.clear()
        blobs.clear()

    for i, plan in pairs:
        blob = json.dumps(plan, separators=(',', ':')).encode('utf-8')
        if len(blob) + 2 > MAX_BATCH_BYTES:
            raise EpisodeError('plan_too_large', [i])
        if blobs and (len(blobs) >= MAX_BATCH or size + 1 + len(blob) > MAX_BATCH_BYTES):
            flush()
            size = 2
        size += len(blob) + int(bool(blobs))
        batch.append((i, plan))
        blobs.append(blob)
    flush()
    if [r['id'] for r in results] != [i for i, _ in pairs]:
        raise EpisodeError('native_inconsistent')
    return results


def load_path(path):
    if path == '-':
        data = sys.stdin.buffer.read(MAX_INPUT + 1)
    else:
        with open(path, 'rb') as f:
            data = f.read(MAX_INPUT + 1)
    if len(data) > MAX_INPUT:
        raise EpisodeError('malformed', ['input too large'])
    try:
        return loads(data.decode('utf-8'))
    except UnicodeDecodeError:
        raise EpisodeError('malformed', ['utf-8'])


def main(argv):
    if len(argv) != 1:
        sys.stderr.write('usage: episode.py EPISODE.json|-\n')
        return 2
    try:
        results = check_episode(load_path(argv[0]))
        ok = all(r['code'] == 'ok' for r in results)
        report = json.dumps({'ok': ok, 'results': results}) + '\n'
        sys.stdout.write(report)
        sys.stdout.flush()
    except (OSError, ValueError) as e:
        sys.stderr.write(str(e) + '\n')
        return 2
    except Exception:  # noqa: BLE001 - status 1 is reserved for complete reports
        sys.stderr.write('episode verification failed\n')
        return 2
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
