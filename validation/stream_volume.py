"""Linux paired, row-level throughput and sampled memory check."""

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory

from scale import tree

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--pg-major", type=int, required=True, choices=(16, 17, 18))
    parser.add_argument("--small", action="store_true")
    args = parser.parse_args()
    case = "small" if args.small else "ten_million"
    source = ROOT / "examples/stream" / (case + ".json")
    count = 10000 if args.small else 10000000
    dest = args.destination
    if dest.exists():
        raise SystemExit("Use an unused output file.")
    with TemporaryDirectory() as folder:
        path = Path(folder) / "result.json"
        command = [
            sys.executable,
            "-m",
            "batchrift",
            "matrix",
            str(source),
            "--stream",
            "--pg-major",
            str(args.pg_major),
            "--profile-run",
            "--timeout",
            "3600",
            "--out",
            str(path),
        ]
        start = time.monotonic()
        proc = subprocess.Popen(command, stdout=subprocess.DEVNULL)
        peak = samples = 0
        while proc.poll() is None:
            peak = max(tree(proc.pid), peak)
            samples += 1
            time.sleep(0.15)
        seconds = round(time.monotonic() - start, 3)
        if proc.returncode or not peak:
            raise SystemExit("Paired run failed or memory measurement unavailable.")
        report = json.loads(path.read_text())
    expected = [count // 2, count, count, count // 2, count]
    if not (
        report["verdict"] == "stable"
        and report["dbt_runs"] == 20
        and report["stream"]["observed_rows"] == sum(expected) * 2
        and [c["left_rows"] for c in report["comparisons"]] == expected
        and all(c["equal"] and c["right_rows"] == c["left_rows"] for c in report["comparisons"])
    ):
        raise SystemExit("Unexpected coverage or nonmatching rows.")
    envelope = dict(
        format="batchrift.volume/1",
        rows_per_final_table=count,
        paired_rows=sum(expected),
        wall_seconds=seconds,
        sampled_tree_rss_mib=round(peak / 1024, 2),
        samples=samples,
        matrix=report,
    )
    with dest.open("x", encoding="utf8") as f:
        json.dump(envelope, f, indent=2)
        f.write("\n")
    print(
        f"PASS PG {args.pg_major} | {count} final rows per engine | {sum(expected)} paired rows | {seconds} s | {peak / 1024:.2f} MiB"
    )


if __name__ == "__main__":
    main()
