"""Compare Python heap peaks during eager and streamed reads in separate processes."""

import argparse
import json
import subprocess
import sys
import tracemalloc
from pathlib import Path
from tempfile import TemporaryDirectory

import duckdb

from batchrift.portable import read
from batchrift.stream import snapshot


def measure(mode, n):
    with TemporaryDirectory() as folder, duckdb.connect(config={"threads": 1}) as con:
        con.execute(
            "create table t as select i as id, repeat('sample',8) || (i%13)::varchar as value_text from range(?) r(i)",
            [n],
        )
        tracemalloc.start()
        if mode == "stream":
            result = snapshot(con, "t", False, folder, 1024, keys=["id"])
            count = result["count"]
        else:
            count = len(read(con, "t", False, keys=["id"])["rows"])
        peak = tracemalloc.get_traced_memory()[1]
        tracemalloc.stop()
        if n != count:
            raise SystemExit("Unexpected row count.")
        return round(peak / 1048576, 3)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=["eager", "stream"])
    args = parser.parse_args()
    n = 100000
    if args.mode:
        print(measure(args.mode, n))
    else:
        out = dict(rows=n, chunk_rows=1024, metric="tracemalloc_peak_mib")
        for mode in ("eager", "stream"):
            out[mode] = float(
                subprocess.check_output(
                    [sys.executable, str(Path(__file__).resolve()), "--mode", mode], text=True
                )
            )
        print(json.dumps(out, indent=2))
