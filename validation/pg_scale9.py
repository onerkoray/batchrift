"""Compare a split and clean dbt build with an independent exact PostgreSQL oracle."""

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

import psycopg2
import yaml

from batchrift.case import require
from batchrift.cluster import cluster

ROOT = Path(__file__).resolve().parents[1]
STAGES = ("initial", "append", "refresh")


def oracle(cur, n):
    cur.execute("set work_mem='384MB'")
    cur.execute("set max_parallel_workers_per_gather=0")
    cur.execute(
        """select count(*),count(*) filter(where id is distinct from expected or amount is distinct from (expected % 101 - 50)),sum(id) from (select id,amount,row_number() over(order by id) as expected from main.entries) q"""
    )
    rows, bad, total = cur.fetchone()
    require((rows, bad, total) == (n, 0, n * (n + 1) // 2), "Position, amount or count mismatch.")
    cur.execute("select pg_relation_size('main.entries')")
    return dict(rows=rows, invalid=bad, sum_id=total, table_bytes=cur.fetchone()[0])


def run(project, info, major, n):
    env = dict(
        HOME=str(project),
        PATH=os.environ["PATH"],
        DBT_SEND_ANONYMOUS_USAGE_STATS="false",
        DBT_USE_COLORS="false",
        TZ="UTC",
    )
    dbt = Path(sys.executable).parent / "dbt"
    outputs = []
    start = time.monotonic()
    with closing(psycopg2.connect(**info)) as conn:
        conn.autocommit = True
        version = conn.server_version
        require(version // 10000 == major, "Unexpected server release.")
        with conn.cursor() as cur:
            cur.execute("show fsync")
            fsync = cur.fetchone()[0]
            for stage, limit in zip(STAGES, [n // 2, n, n], strict=True):
                if stage == "refresh":
                    cur.execute("drop table main.entries")
                cmd = [
                    str(dbt),
                    "run",
                    "--profiles-dir",
                    ".",
                    "--select",
                    "entries",
                    "--vars",
                    json.dumps({"through": limit}),
                    "--quiet",
                ]
                if stage == "refresh":
                    cmd.append("--full-refresh")
                then = time.monotonic()
                subprocess.run(
                    cmd, cwd=project, env=env, check=True, timeout=7200, stdout=subprocess.DEVNULL
                )
                elapsed = round(time.monotonic() - then, 3)
                state = json.loads((project / "target/run_results.json").read_text())
                (result,) = state["results"]
                require(
                    result["status"] == "success"
                    and result["unique_id"] == "model.capacity_lab.entries",
                    "dbt stage incomplete.",
                )
                sql = (
                    (project / "target/compiled/capacity_lab/models/entries.sql")
                    .read_text()
                    .lower()
                )
                require(("max(id)" in sql) == (stage == "append"), "Unexpected incremental branch.")
                then = time.monotonic()
                check = oracle(cur, limit)
                outputs.append(
                    dict(
                        stage=stage,
                        build_s=elapsed,
                        verify_s=round(time.monotonic() - then, 3),
                        **check,
                    )
                )
                print("PASS", major, outputs[-1], flush=True)
    return dict(
        format="batchrift.pgscale/1",
        server=version,
        fsync=fsync,
        dbt=state["metadata"]["dbt_version"],
        rows=n,
        stages=outputs,
        elapsed_s=round(time.monotonic() - start, 3),
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("major", type=int, choices=(16, 17, 18))
    p.add_argument("output", type=Path)
    p.add_argument("--rows", type=int, default=100_000_000)
    a = p.parse_args()
    require(
        2 <= a.rows <= 100_000_000 and not a.rows % 2 and not a.output.exists(),
        "Use an even count up to 100 million and a new output.",
    )
    with TemporaryDirectory() as tmp, cluster() as info:
        project = Path(tmp) / "project"
        shutil.copytree(
            ROOT / "examples/pg_scale",
            project,
            ignore=shutil.ignore_patterns("target", "logs", "profiles.yml"),
        )
        profile = dict(type="postgres", threads=1, schema="main", **info)
        (project / "profiles.yml").write_text(
            yaml.safe_dump({"batchrift": {"target": "local", "outputs": {"local": profile}}})
        )
        report = run(project, info, a.major, a.rows)
    with a.output.open("x") as out:
        json.dump(report, out, indent=2)
        out.write("\n")


if __name__ == "__main__":
    main()
