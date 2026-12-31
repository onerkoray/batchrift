"""Replay an external project with mixed feeds and verify against prior observations."""

import argparse
import json
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

import duckdb
from cases import PROJECTS, make
from external_v7 import BASELINES, OLD, ROOT

from batchrift.case import load_case, quote
from batchrift.causes import diagnose
from batchrift.gate import checked, load


def convert(kind, project, folder):
    original = (
        ROOT / "validation/reduced/energy.json"
        if kind == "energy"
        else make("payments-8" if kind == "payments" else kind, project, folder / "original")
    )
    doc = load(original)
    cfg, _ = load_case(original, project)
    dest = folder / "cases"
    dest.mkdir()
    with duckdb.connect(config={"threads": 1}) as con:
        for step, entry in enumerate(cfg["steps"]):
            for index, (name, rows) in enumerate(entry.items()):
                cols = cfg["relations"][name]["columns"]
                con.execute(
                    "create or replace table feed ("
                    + ",".join(f"{quote(k)} {v}" for k, v in cols.items())
                    + ")"
                )
                if rows:
                    con.executemany(
                        "insert into feed values (" + ",".join("?" for _ in cols) + ")", rows
                    )
                fmt = "csv" if step % 2 == 0 else "parquet"
                filename = f"part-{step}-{index}.{fmt}"
                output = str(dest / filename).replace("'", "''")
                option = r"CSV, HEADER true, NULL '\N'" if fmt == "csv" else "PARQUET"
                con.execute(f"copy feed to '{output}' (format {option})")
                doc["steps"][step][name] = dict(file=filename)
    case = dest / (kind + ".json")
    case.write_text(json.dumps(doc))
    return case


def check(report, kind, major):
    checked(report)
    previous = load(ROOT / f"evidence/v7/matrix/{kind}-{major}.json")
    exempt = {"version", "case_sha256", "performance"}
    if any(report[k] != v for k, v in previous.items() if k not in exempt):
        raise ValueError("Different result.")
    if report["diagnosis"] != diagnose(report) or {f["format"] for f in report["inputs"]} != {
        "csv",
        "parquet",
    }:
        raise ValueError("Invalid diagnostic evidence.")


def run(args):
    kind = args.kind
    project = args.checkout.resolve() / PROJECTS[kind][2]
    with TemporaryDirectory() as folder:
        case = convert(kind, project, Path(folder))
        flags = (
            ["--reuse-prefixes", "--jobs", "4"]
            if kind == "payments"
            else [
                "--port-plan",
                OLD / "scans" / (("promote" if kind == "industrial" else kind) + ".json"),
            ]
        )
        if args.debug:
            flags.append("--debug")
        cmd = [
            sys.executable,
            "-m",
            "batchrift",
            "matrix",
            case,
            "--project",
            project,
            "--stream",
            "--explain",
            "--chunk-rows",
            "3",
            "--profile-run",
            "--pg-major",
            str(args.major),
            "--out",
            args.output,
            *flags,
        ]
        proc = subprocess.run(cmd, stdout=subprocess.DEVNULL)
        if proc.returncode not in (0, 1):
            raise SystemExit("Matrix could not complete.")
        report = load(args.output)
        check(report, kind, args.major)
        if proc.returncode != int(report["verdict"] != "stable"):
            raise SystemExit("Unexpected exit.")
        print(
            f"PASS {kind} | PG {args.major} | {report['verdict']} | {report['dbt_runs']} calls | matched archived comparisons"
        )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("kind", choices=BASELINES)
    p.add_argument("checkout", type=Path)
    p.add_argument("major", type=int, choices=(16, 17, 18))
    p.add_argument("output", type=Path)
    p.add_argument("--debug", action="store_true")
    run(p.parse_args())
