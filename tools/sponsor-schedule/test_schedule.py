"""Differential tests using occupied millisecond sets on short read spans."""
import json
import os
import random
import subprocess
import sys

NL = '\n'
KINDS = ('ok', 'invalid policy', 'duplicate id', 'extra id', 'missing id',
         'out of window', 'invalid length', 'collision', 'separation violation')


def oracle(p):
    # Independent model: each read occupies a set of whole milliseconds.
    d, ws, we = p['duration_ms'], p['window_start'], p['window_end']
    lo, hi, g = p['min_ms'], p['max_ms'], p['min_gap_ms']
    exp, rd = p['expected'], p['reads']
    if not (1 <= d <= 86400000 and 0 <= ws < we <= d and 1 <= lo <= hi
            and 0 <= g <= d and 1 <= len(exp) <= 64
            and len(set(exp)) == len(exp) and len(rd) <= 64):
        return 'invalid policy'
    seen = set()
    for j, r in enumerate(rd):
        i = r['id']
        if i in seen:
            return f'duplicate id {i} at read {j}'
        seen.add(i)
    for k, r in enumerate(rd):
        i = r['id']
        if i not in exp:
            return f'extra id {i} at read {k}'
    for i in exp:
        if i not in seen:
            return f'missing id {i}'
    for k, r in enumerate(rd):
        if not (ws <= r['start'] <= we and ws <= r['end'] <= we):
            return f'out of window at read {k}'
    for k, r in enumerate(rd):
        n = len(range(r['start'], r['end']))
        if not lo <= n <= hi:
            return f'invalid length at read {k}'
    if any(r['end'] - r['start'] > 100 for r in rd):
        raise ValueError('reserve the occupancy model for short synthetic reads')
    occ = [set(range(r['start'], r['end'])) for r in rd]
    for a in range(len(rd)):
        for b in range(a + 1, len(rd)):
            if occ[a] & occ[b]:
                return f'collision between reads {a} and {b}'
    for a in range(len(rd)):
        for b in range(a + 1, len(rd)):
            free = min(abs(x - y) for x in occ[a] for y in occ[b]) - 1
            if free < g:
                return f'separation violation between reads {a} and {b}'
    return 'ok'


def P(d, ws, we, lo, hi, g, exp, reads):
    return {'duration_ms': d, 'window_start': ws, 'window_end': we,
            'min_ms': lo, 'max_ms': hi, 'min_gap_ms': g, 'expected': exp,
            'reads': [{'id': a, 'start': b, 'end': c} for a, b, c in reads]}


def hand_cases():
    row = [(i, 3 * i, 3 * i + 1) for i in range(64)]
    big = 2 ** 63
    return [
        P(10, 0, 10, 1, 5, 0, [1, 2], [(1, 0, 3), (2, 3, 6)]),
        P(10, 0, 10, 1, 5, 1, [1, 2], [(2, 3, 6), (1, 0, 3)]),
        P(10, 0, 10, 1, 5, 0, [1, 2], [(1, 0, 4), (2, 3, 6)]),
        P(10, 0, 10, 1, 5, 0, [1, 1], [(1, 0, 2)]),
        P(10, 0, 10, 1, 5, 0, [1, 2], [(1, 0, 2), (2, 3, 5), (1, 6, 8)]),
        P(10, 0, 10, 1, 5, 0, [1, 2], [(1, 0, 2), (2, 3, 5), (9, 6, 8)]),
        P(10, 0, 10, 1, 5, 0, [1, 2, 3], [(1, 0, 2), (2, 3, 5)]),
        P(10, 2, 8, 1, 5, 0, [1, 2], [(1, 1, 3), (2, 4, 6)]),
        P(10, 0, 10, 1, 5, 0, [1, 2], [(1, 5, 5), (2, 7, 9)]),
        P(10, 0, 10, 2, 5, 0, [1, 2], [(1, 0, 1), (2, 3, 5)]),
        P(10, 0, 10, 1, 5, 2, [1, 2], [(1, 0, 2), (2, 3, 5)]),
        P(200, 0, 200, 1, 2, 1, list(range(64)), row),
        P(200, 0, 200, 1, 2, 1, list(reversed(range(64))), list(reversed(row))),
        P(300, 0, 300, 1, 2, 0, list(range(64)), [(i, 3 * i, 3 * i + 1) for i in range(65)]),
        P(300, 0, 300, 1, 2, 0, list(range(65)), [(0, 0, 1)]),
        P(100, 0, 100, 1, 5, 0, [1], [(1, -big, big - 1)]),
        P(100, 0, 100, 1, 5, 0, [1], [(1, big - 1, -big)]),
        P(100, 0, 100, 1, 5, 0, [1], [(1, 5, big - 1)]),
        P(100, 0, 100, 1, 5, 0, [-big], []),
        P(100, 0, 100, 1, 5, 0, [1], [(big - 1, 0, 1)]),
        P(10, 0, 10, 1, 5, 3, [1, 2, 3], [(1, 0, 2), (2, 8, 9), (3, 1, 3)]),
        P(10, 0, 10, 1, 5, 3, [1, 2, 3], [(1, 0, 2), (2, 8, 9), (3, 3, 4)]),
        P(86400000, 0, 86400000, 1, 10, 0, [1, 2],
          [(2, 86399990, 86400000), (1, 0, 10)]),
        P(86400000, 0, 86400000, 1, 10, 0, [1], [(1, 0, 86400000)]),
        P(86400001, 0, 10, 1, 5, 0, [1], [(1, 0, 2)]),
    ]


def mutate(rng, p):
    rd = p['reads']
    k = rng.choice(['dup', 'extra', 'drop', 'append', 'shift', 'shift',
                    'stretch', 'swap', 'policy'])
    if not rd and k not in ('append', 'policy'):
        return
    r = rng.choice(rd) if rd else None
    if k == 'dup':
        r['id'] = rng.choice(rd)['id']
    elif k == 'extra':
        r['id'] = 100 + rng.randint(0, 5)
    elif k == 'drop':
        rd.remove(r)
    elif k == 'append':
        s = rng.randint(0, 40)
        rd.append({'id': 100 + rng.randint(0, 5), 'start': s, 'end': s + rng.randint(1, 4)})
    elif k == 'shift':
        x = rng.randint(-6, 6)
        r['start'] += x
        r['end'] += x
    elif k == 'stretch':
        r['end'] += rng.randint(-4, 4)
    elif k == 'swap':
        r['start'], r['end'] = r['end'], r['start']
    else:
        f = rng.choice(['d', 'we', 'lo', 'g', 'empty', 'dupexp', 'ws'])
        if f == 'd':
            p['duration_ms'] = 0
        elif f == 'we':
            p['window_end'] = p['window_start']
        elif f == 'lo':
            p['min_ms'] = p['max_ms'] + 1
        elif f == 'g':
            p['min_gap_ms'] = -1
        elif f == 'empty':
            p['expected'] = []
        elif f == 'dupexp' and p['expected']:
            p['expected'].append(p['expected'][0])
        else:
            p['window_start'] = -1


def gen(rng):
    d = rng.randint(8, 48)
    ws = rng.randint(0, d // 3)
    we = rng.randint(d - d // 3, d)
    lo = rng.randint(1, 3)
    hi = lo + rng.randint(0, 4)
    g = rng.randint(0, 4)
    ids = rng.sample(range(-5, 30), rng.randint(1, 7))
    reads = []
    if rng.random() < 0.3:
        for i in ids:
            s = rng.randint(ws, we - 1)
            reads.append((i, s, s + rng.randint(lo, hi)))
    else:
        t = ws + rng.randint(0, 2)
        for i in ids:
            e = t + rng.randint(lo, hi)
            reads.append((i, t, e))
            t = e + g + rng.randint(0, 2)
    p = P(d, ws, we, lo, hi, g, list(ids), reads)
    for _ in range(rng.choice([0, 1, 1, 2, 3])):
        mutate(rng, p)
    rng.shuffle(p['reads'])
    rng.shuffle(p['expected'])
    return p


def diffs(exp, act):
    out = []
    if len(exp) != len(act):
        out.append((-1, f'line count: expected {len(exp)}, got {len(act)}'))
    for i, (e, a) in enumerate(zip(exp, act)):
        if e != a:
            out.append((i, f'expected {e!r}, got {a!r}'))
    return out


def self_test(want):
    # Planted false results: the comparison must flag every one of them.
    if diffs(want, list(want)):
        sys.exit('harness bug: identical output flagged')
    m1 = list(want)
    m1[len(m1) // 2] += ' '
    m2 = list(want)
    m2[0] = 'invalid policy' if m2[0] == 'ok' else 'ok'
    for name, bad in (('trailing space', m1), ('wrong verdict', m2),
                      ('truncated', want[:-1]), ('extra line', want + ['ok'])):
        if not diffs(want, bad):
            sys.exit(f'harness bug: planted false result not caught ({name})')
    print('self-test: planted false results caught')


def check_limits(exe, valid_plan):
    one = json.dumps([valid_plan]).encode()
    at_limit = one.ljust(1 << 20, b' ')
    for data, code, stdout, stderr in [
        (at_limit, 0, b'ok\n', b''),
        (at_limit + b' ', 2, b'', b'input exceeds 1048576 bytes\n'),
        (json.dumps([valid_plan] * 256).encode(), 0, b'ok\n' * 256, b''),
        (json.dumps([valid_plan] * 257).encode(), 2, b'', b'batch exceeds 256 plans\n'),
    ]:
        result = subprocess.run([exe], input=data, capture_output=True, check=False, timeout=60)
        if (result.returncode, result.stdout, result.stderr) != (code, stdout, stderr):
            raise AssertionError(f'{len(data)} bytes: expected exit {code}, '
                                 f'got {result.returncode}, {result.stdout[:100]!r}, '
                                 f'{result.stderr[:100]!r}')


def main():
    if len(sys.argv) != 2:
        print('usage: test_schedule.py <compiled-checker>')
        return 2
    exe = os.path.abspath(sys.argv[1])
    rng = random.Random(20261228)
    plans = hand_cases() + [gen(rng) for _ in range(1500)]
    check_limits(exe, plans[0])
    want = [oracle(p) for p in plans]
    self_test(want)
    counts = {k: sum(w.startswith(k) for w in want) for k in KINDS}
    print('oracle coverage:', counts)
    if min(counts.values()) < 1:
        print('FAIL: generator misses a verdict kind')
        return 2
    shown = 0
    bad = 0
    for lo in range(0, len(plans), 100):
        chunk = plans[lo:lo + 100]
        exp = want[lo:lo + 100]
        try:
            pr = subprocess.run([exe], input=json.dumps(chunk).encode(),
                                check=False, capture_output=True, timeout=60)
            out = pr.stdout.decode('utf-8')
        except (OSError, subprocess.TimeoutExpired, UnicodeDecodeError) as ex:
            print(f'FAIL: batch at {lo}: {ex!r}')
            return 1
        if pr.returncode != 0:
            print(f'FAIL: batch at {lo}: exit {pr.returncode}: {pr.stderr[:200]!r}')
            bad += 1
            continue
        lines = out[:-1].split(NL) if out.endswith(NL) else out.split(NL)
        found = diffs(exp, lines)
        if not out.endswith(NL):
            found.append((-1, 'missing final newline'))
        for idx, msg in found:
            bad += 1
            if shown < 5:
                shown += 1
                case = json.dumps(chunk[idx]) if idx >= 0 else ''
                print(f'FAIL: case {lo + idx}: {msg} {case[:300]}')
    if bad:
        print(f'FAILED: {bad} problem(s) over {len(plans)} cases')
        return 1
    print(f'PASS: {len(plans)} cases matched exactly')
    return 0


if __name__ == '__main__':
    sys.exit(main())
