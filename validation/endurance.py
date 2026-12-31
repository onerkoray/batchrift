"""Exercise persisted DuckDB inputs, abrupt writer exit, WAL recovery and rollback."""

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory

import duckdb
from scale8 import PROJECT, make

from batchrift.case import load_case, require
from batchrift.portable import inputs

OPTIONS = {"threads": 1, "memory_limit": "768MB"}


def writer(path, cycle):
    con = duckdb.connect(path, config=OPTIONS)
    con.execute("insert into committed values (?)", [cycle])
    con.execute("begin transaction")
    con.execute("insert into raw.events values (-1)")
    con.execute("insert into committed values (-1)")
    os._exit(77)


def verify(con, n, cycle):
    stats = con.execute(
        "select count(*), count(*) filter(where id is distinct from rowid+1),sum(id) from raw.events"
    ).fetchone()
    require(stats == (n, 0, n * (n + 1) // 2), "Recovered input rows differ.")
    require(
        con.execute("select * from committed order by 1").fetchall()
        == [(i,) for i in range(1, cycle + 1)],
        "Unexpected commit sequence.",
    )
    return list(stats)


def run(root, n, cycles):
    case = make(root, n)
    cfg, _ = load_case(case, PROJECT, feed_dir=root, allow_files=True)
    path = root / "recovery.duckdb"
    with duckdb.connect(path, config=OPTIONS) as con:
        inputs(con, cfg, False, 0, 2, True)
        con.execute("create table committed(i integer)")
        con.execute("checkpoint")
        verify(con, n, 0)
    records = []
    start = time.monotonic()
    for i in range(1, cycles + 1):
        code = subprocess.run(
            [sys.executable, str(Path(__file__).resolve()), "--writer", path, str(i)], timeout=180
        ).returncode
        require(code == 77, "Unexpected worker status.")
        wal = path.with_suffix(".duckdb.wal").stat().st_size
        require(wal > 0, "Missing write-ahead log.")
        then = time.monotonic()
        with duckdb.connect(path, config=OPTIONS) as con:
            stats = verify(con, n, i)
            con.execute("checkpoint")
        records.append(
            dict(
                cycle=i,
                wal_bytes=wal,
                writer_exit=code,
                rows=stats[0],
                wrong_positions=stats[1],
                sum_id=stats[2],
                verified_ms=round((time.monotonic() - then) * 1000),
            )
        )
        print(
            f"PASS cycle {i} | {n} positions | committed marker present | uncommitted writes absent",
            flush=True,
        )
    return dict(
        format="batchrift.endurance/1",
        database=duckdb.__version__,
        rows=n,
        elapsed_seconds=round(time.monotonic() - start, 3),
        cycles=records,
    )


if __name__ == "__main__":
    if sys.argv[1:2] == ["--writer"]:
        writer(sys.argv[2], int(sys.argv[3]))
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("output", type=Path)
    p.add_argument("--cycles", type=int, default=12)
    p.add_argument("--rows", type=int, default=100_000_000)
    args = p.parse_args()
    require(
        args.rows >= 2 and args.rows % 2 == 0 and args.cycles >= 1 and not args.output.exists(),
        "Use even rows, positive cycles and a new output.",
    )
    with TemporaryDirectory() as tmp:
        data = run(Path(tmp), args.rows, args.cycles)
    with args.output.open("x") as f:
        json.dump(data, f, indent=2)
        f.write("\n")
