"""Materialize and process ten million generated events with two schedules."""

import json
import subprocess
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory

from scale import tree


def main():
    source = Path(__file__).resolve().parents[1] / "examples/volume/ten_million.json"
    with TemporaryDirectory() as folder:
        out = Path(folder) / "report.json"
        start = time.monotonic()
        p = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "batchrift",
                "check",
                str(source),
                "--timeout",
                "2400",
                "--out",
                str(out),
            ],
            stdout=subprocess.DEVNULL,
        )
        peak = samples = 0
        while p.poll() is None:
            peak = max(peak, tree(p.pid))
            samples += 1
            time.sleep(0.05)
        elapsed = time.monotonic() - start
        if p.returncode or not peak:
            raise SystemExit("Workload failed or memory unavailable.")
        result = json.loads(out.read_text())
        if (
            result["verdict"] != "stable"
            or result["summary"]["dbt_runs"] != 10
            or not all(
                point["vs_refresh"]["equal"] and point["vs_refresh"]["left_rows"] == 1
                for trial in result["trials"]
                for point in trial["checkpoints"]
            )
        ):
            raise SystemExit("Unexpected coverage.")
        print(
            json.dumps(
                {
                    "version": result["version"],
                    "engine": result["versions"]["duckdb"],
                    "events": 10000000,
                    "input_ranges": 2,
                    "dbt_calls": 10,
                    "seconds": round(elapsed, 3),
                    "peak_tree_rss_mib": round(peak / 1024, 2),
                    "sample_count": samples,
                    "verdict": result["verdict"],
                    "case_sha256": result["case_sha256"],
                    "project_sha256": result["project_sha256"],
                },
                indent=2,
            )
        )


if __name__ == "__main__":
    main()
