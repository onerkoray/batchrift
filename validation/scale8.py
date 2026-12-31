"""Materialize a large mixed-file case and verify independent repeats in dbt."""

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory

import duckdb
from scale import tree

from batchrift.gate import checked, load

PROJECT = Path(__file__).resolve().parents[1] / "examples/ingest"


def make(folder, n):
    doc = load(PROJECT / "case.json")
    doc["steps"][1]["raw.events"]["file"] = "finish.parquet"
    with duckdb.connect(config={"threads": 1, "memory_limit": "512MB"}) as con:
        for start, end, name, fmt in [
            (1, n // 2, "start.csv", "CSV, HEADER true"),
            (n // 2 + 1, n, "finish.parquet", "PARQUET"),
        ]:
            target = str(folder / name).replace("'", "''")
            con.execute(
                f"copy (select i as id from range({start},{end + 1}) t(i)) to '{target}' (format {fmt})"
            )
    case = folder / "case.json"
    case.write_text(json.dumps(doc))
    return case


def verify(data, n):
    item = checked(data)
    if not (
        item["verdict"] == "stable"
        and item["calls"] == 10
        and set(item["engines"]) == {"duckdb"}
        and data["stream"]["observed_rows"] == 4 * n
        and [(x["format"], x["rows"]) for x in data["inputs"]]
        == [("csv", n // 2), ("parquet", n // 2)]
        and [c["rows"] for c in data["checkpoints"]] == [n // 2, n, n, n // 2, n]
    ):
        raise ValueError("Unexpected scale result.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--rows", type=int, default=100_000_000)
    parser.add_argument("--debug", action="store_true")
    args = parser.parse_args()
    n = args.rows
    if n < 2 or n % 2 or args.output.exists():
        raise SystemExit("Use an even row count and an unused destination.")
    with TemporaryDirectory() as d:
        folder = Path(d)
        case = make(folder, n)
        out = folder / "report.json"
        start = time.monotonic()
        cmd = [
            sys.executable,
            "-m",
            "batchrift",
            "matrix",
            str(case),
            "--project",
            str(PROJECT),
            "--stream",
            "--engine",
            "duckdb",
            "--jobs",
            "1",
            "--timeout",
            "7200",
            "--profile-run",
            "--out",
            str(out),
        ]
        if args.debug:
            cmd.append("--debug")
        proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL)
        peak = samples = 0
        while proc.poll() is None:
            peak = max(peak, tree(proc.pid))
            samples += 1
            time.sleep(0.25)
        if proc.returncode:
            raise SystemExit("Scale matrix failed.")
        seconds = round(time.monotonic() - start, 3)
        data = load(out)
        verify(data, n)
    report = dict(
        format="batchrift.scale/2",
        rows=n,
        matrix=data,
        elapsed_seconds=seconds,
        rss_mib=round(peak / 1024, 2),
        samples=samples,
    )
    with args.output.open("x") as f:
        json.dump(report, f, indent=2)
        f.write("\n")
    print(f"PASS {n} rows | 10 dbt calls | {seconds} s | {report['rss_mib']} MiB")


if __name__ == "__main__":
    main()
