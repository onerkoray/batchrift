"""Test the two SQL hypotheses in isolated project copies with identical file inputs."""

import argparse
import json
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from cases import PROJECTS
from external_v8 import convert

from batchrift.gate import checked, load
from batchrift.project import stage

EDITS = {
    "payments": ("fct_payments", "interval '7 days'", "interval '8 days'"),
    "energy": ("fct_energy_hourly", "interval 48 hours", "interval 49 hours"),
}


def verify(data):
    before, after = data["before"], data["after"]
    for d in (before, after):
        checked(d)
    if (
        any(
            before[k] != after[k]
            for k in ("case_sha256", "inputs", "tasks", "versions", "model", "workers", "dbt_runs")
        )
        or before["project_sha256"] == after["project_sha256"]
    ):
        raise ValueError("Invalid experiment.")
    if (
        before["diagnosis"]["hypothesis"] != "bounded_lookback"
        or before["verdict"] != "sensitive"
        or after["verdict"] != "stable"
    ):
        raise ValueError("Window experiment did not resolve this case.")
    if (
        before["sql_change"]["before_sha256"] != after["sql_change"]["before_sha256"]
        or before["sql_change"]["after_sha256"] == after["sql_change"]["after_sha256"]
    ):
        raise ValueError("Unexpected compiled query branch.")


def test(kind, checkout):
    with TemporaryDirectory() as t:
        tmp = Path(t)
        root = checkout.resolve() / PROJECTS[kind][2]
        project = tmp / "project"
        stage(root, project)
        case = convert(kind, root, tmp)
        model, old, new = EDITS[kind]
        (target,) = project.rglob(model + ".sql")
        source = target.read_bytes()
        if source.count(old.encode()) != 1:
            raise ValueError("Review the project revision.")
        results = dict(format="batchrift.window_probe/1", model=model, original=old, trial=new)
        for label, code in [("before", 1), ("after", 0)]:
            if label == "after":
                target.write_bytes(source.replace(old.encode(), new.encode()))
            out = tmp / f"{label}.json"
            cmd = [
                sys.executable,
                "-m",
                "batchrift",
                "matrix",
                case,
                "--project",
                project,
                "--engine",
                "duckdb",
                "--stream",
                "--explain",
                "--profile-run",
                "--out",
                out,
            ]
            proc = subprocess.run(cmd, stdout=subprocess.DEVNULL)
            if proc.returncode != code:
                raise ValueError("Unexpected status.")
            results[label] = load(out)
        verify(results)
        return results


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("kind", choices=EDITS)
    p.add_argument("checkout", type=Path)
    p.add_argument("output", type=Path)
    args = p.parse_args()
    if args.output.exists():
        raise SystemExit("Use a new output.")
    data = test(args.kind, args.checkout)
    with args.output.open("x") as f:
        json.dump(data, f, indent=2)
        f.write("\n")
    print(
        f"PASS {args.kind} | one window edit | identical case and refresh query | sensitive to stable",
        flush=True,
    )
