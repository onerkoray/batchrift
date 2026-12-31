"""Independently audit a BatchRift 1.0.0 two-engine day package with Python 3.11+."""
import hashlib
import io
import json
import math
import re
import stat
import sys
from datetime import datetime
from pathlib import Path
from zipfile import ZipFile

BASE = Path(__file__).resolve().parent
TARGET = 86_400_000
WHEEL = '6abebb4dcef615582d6d55b3eddff6e244506930ee672559a8d0bc1de628b909'
DRIVER = '76e77b43cd9f0fe013caa18e4a2a44a465303b95fd7db87199d2e3572fdbc789'


def require(ok, message):
    if not ok:
        raise ValueError(message)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def unique(items):
    obj = dict(items)
    require(len(obj) == len(items), 'duplicate key')
    return obj


def load(data):
    return json.loads(data, object_pairs_hook=unique)


def canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()


def unpack(data, names):
    with ZipFile(io.BytesIO(data)) as z:
        require(sorted(z.namelist()) == sorted(names) and not z.comment, 'ZIP inventory')
        for info in z.infolist():
            require(0 < info.file_size < 1048576 and not info.flag_bits & 1
                    and not stat.S_ISLNK(info.external_attr >> 16)
                    and not info.comment and not info.extra, 'member metadata')
        require(z.testzip() is None, 'CRC')
        return {n: z.read(n) for n in names}


def latency(values):
    ordered = sorted(values)
    return {k: ordered[math.ceil(p * len(values)) - 1]
            for k, p in [('p50', .5), ('p95', .95), ('p99', .99), ('max', 1)]}


def engine(data, name):
    pg = name == 'postgres'
    raw = data[name + '.txt']
    require(raw.endswith(b'\n'), 'unfinished journal')
    header, *rows = map(load, raw.splitlines())
    expected = dict(format='batchrift.server-journal/1' if pg else 'batchrift.soak-journal/1',
                    database='180007' if pg else '1.4.4', engine=name, seconds=86400,
                    width=1024, interval=30, interrupt_every=10, max_gap=120)
    require(canonical(header) == canonical(expected), 'workload')
    prev = 0
    gaps, restarts = [], []
    for i, r in enumerate(rows, 1):
        elapsed = r['elapsed_ms']
        require(type(elapsed) is int and prev < TARGET, 'invalid timestamp')
        gap = elapsed - prev
        require((1 if i == 1 else 30000) <= gap <= 120000, 'invalid cycle gap')
        gaps.append(gap)
        crash = i % 10 == 0
        exp = {'cycle': i, 'rows': i * 1024, 'verified': True, 'elapsed_ms': elapsed,
               'exit': 77 if crash else 0}
        if pg:
            restart = r['restart_ms']
            require(type(restart) is int and (1 <= restart <= gap if crash else restart == 0),
                    'invalid restart')
            exp['restart_ms'] = restart
            if crash:
                restarts.append(restart)
        require(canonical(r) == canonical(exp), 'unexpected cycle data')
        prev = elapsed
    require(prev >= TARGET and len(rows) >= 10, 'short duration')
    checksum = sha(b''.join(canonical(obj) + b'\n' for obj in [header, *rows]))
    result = dict(format='batchrift.soak/1', engine=name, database=header['database'],
                  requested_seconds=86400, elapsed_ms=prev, cycles=len(rows),
                  recovered=len(rows)//10, rows=len(rows)*1024, worst_gap_ms=max(gaps),
                  limit_ms=120000, journal_sha256=checksum, decision='pass')
    extra = dict(first_to_last_ms=prev-rows[0]['elapsed_ms'], gap_ms=latency(gaps[1:]),
                 max_gap_cycle=gaps.index(max(gaps))+1)
    require(extra['first_to_last_ms'] >= TARGET, 'observations span less than one day')
    if pg:
        result.update(server_restarts=len(restarts), slowest_restart_ms=max(restarts))
        extra.update(restart_ms=latency(restarts), slowest_restart_cycle=(restarts.index(max(restarts))+1)*10)
    for suffix in ['.json', '-verified.json']:
        require(canonical(load(data[name+suffix])) == canonical(result), 'summary mismatch')
    return result, extra


def audit(path):
    raw = path.read_bytes()
    data = unpack(raw, 'clocks.json qualification.json run.json verification.md evidence.zip SHA256SUMS'.split())
    manifest = ''.join(sha(data[n])+'  '+n+'\n' for n in sorted(data) if n!='SHA256SUMS')
    require(data['SHA256SUMS'] == manifest.encode(), 'outer manifest')
    run = load(data['run.json'])
    require(re.fullmatch(r'day-\d{8}T\d{6}Z-[0-9a-f]{8}',run['id']), 'run id')
    require(run == dict(mode='day', id=run['id'], finished_utc=run['finished_utc'],
                        driver_sha256=DRIVER, wheel_sha256=WHEEL, batchrift='1.0.0',
                        outcome='PASS', issue=''), 'run metadata')
    start, finish = [datetime.strptime(t, '%Y%m%dT%H%M%SZ')
                     for t in [run['id'].split('-')[1],run['finished_utc']]]
    clocks = load(data['clocks.json'])
    require(clocks[0] == [0,0] and all(len(c)==2 and all(type(v) is int for v in c)
            for c in clocks), 'clock data')
    maximums = []
    for col in (0,1):
        gaps = [b[col]-a[col] for a,b in zip(clocks,clocks[1:])]
        require(min(gaps)>0 and max(gaps)<=120000 and clocks[-1][col]>=TARGET, 'clock gap')
        maximums.append(max(gaps))
    drift = max(abs(w-m) for w,m in clocks)
    require(drift <= 5000 and abs((finish-start).total_seconds()*1000-clocks[-1][0])<5000,
            'clock discrepancy')
    evidence = data['evidence.zip']
    inner = unpack(evidence, 'summary.json duckdb.json postgres.json duckdb-verified.json postgres-verified.json duckdb.txt postgres.txt'.split())
    jobs, extras = zip(*(engine(inner, e) for e in ['duckdb','postgres']))
    require(max(j['elapsed_ms'] for j in jobs) <= min(clocks[-1]), 'supervision too short')
    summary = dict(format='batchrift.endurance/1', requested_seconds=86400, smoke=False,
                   decision='pass', jobs=jobs)
    q = dict(format='batchrift.qualification/1', requested_seconds=86400, minimum_seconds=86400,
             decision='pass', jobs=jobs, reasons=[])
    require(canonical(summary)==canonical(load(inner['summary.json'])), 'paired summary')
    require(canonical(q)==canonical(load(data['qualification.json'])), 'qualification')
    require(canonical(q)==canonical(load((BASE/'replay.json').read_bytes())), 'CLI mismatch')
    require(evidence==(BASE/'evidence.zip').read_bytes(), 'inner archive mismatch')
    return dict(decision='PASS', run=run, submitted_sha256=sha(raw), evidence_sha256=sha(evidence),
                samples=len(clocks), max_clock_gap_ms=maximums, max_drift_ms=drift,
                elapsed_clocks_ms=clocks[-1], qualification=q,
                statistics=dict(zip(('duckdb','postgres'),extras)))


if __name__ == '__main__':
    path = Path(sys.argv[1]) if len(sys.argv)>1 else BASE/'BatchRift-1.0.0-PASS.zip'
    print(json.dumps(audit(path), indent=2))
