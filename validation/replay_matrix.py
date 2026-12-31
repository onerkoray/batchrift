"""Reproduce an archived matrix outcome with local reviewed checkouts."""

import argparse
import json
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from cases import PROJECTS, make
from ports import prepare

ROOT = Path(__file__).resolve().parents[1]
ARCHIVE = ROOT / "evidence/v5"
INPUTS = {"payment": "payments-reduced", "ledger": "ledger-broken", "energy": "energy-49"}


def cli(*args, code):
    proc = subprocess.run(
        [sys.executable, "-m", "batchrift", *args], text=True, capture_output=True
    )
    if proc.returncode != code:
        raise SystemExit(
            f"Unexpected exit {proc.returncode}. Review the model, project revision and local adapters."
        )
    return json.loads(proc.stdout)


def run(name, checkout, tmp):
    expected = json.loads((ARCHIVE / "matrix" / (name + ".json")).read_text())
    from batchrift import __version__

    expected["version"] = __version__
    group = name.split("-")[0]
    if group in {"division", "ledger"}:
        project = ROOT / "examples" / group
        case = project / ("case.json" if group == "division" else "broken.json")
    else:
        if not checkout:
            raise SystemExit("Pass --checkout with the external repository root.")
        key = "payments" if group == "payment" else group
        project = checkout.resolve() / PROJECTS[key][2]
        if group == "payment" or name == "energy-port":
            case = ROOT / "validation/reduced" / (key + ".json")
        else:
            case = make("energy-49" if group == "energy" else group, project, tmp / "inputs")
    flags = []
    if name.endswith("-port"):
        dest = tmp / "variant"
        prepare(group, project, dest)
        flags.extend(["--postgres-project", dest])
    if name.endswith("-candidate"):
        proposal = tmp / "proposal.json"
        record = cli(
            "suggest",
            ROOT / "evidence" / (INPUTS[group] + ".json"),
            "--project",
            project,
            "--out",
            proposal,
            code=0,
        )
        if record != json.loads((ARCHIVE / "suggestions" / (group + ".json")).read_text()):
            raise SystemExit("Different proposal.")
        flags.extend(["--proposal", proposal])
    if "postgres" not in expected["engines"]:
        flags.extend(["--engine", "duckdb"])
    actual = cli(
        "matrix",
        case,
        "--project",
        project,
        "--jobs",
        str(expected["workers"]),
        *flags,
        code=int(expected["verdict"] != "stable"),
    )
    for engine, spec in expected["versions"].items():
        if engine == "postgres" and spec["database"] != actual["versions"][engine]["database"]:
            print("PostgreSQL build differs. Checking all other fields.")
            spec["database"] = actual["versions"][engine]["database"]
    if actual != expected:
        raise SystemExit("Result differs from archived report.")
    print(f"PASS {name} | {actual['verdict']} | {actual['dbt_runs']} dbt calls")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("name", choices=sorted(p.stem for p in (ARCHIVE / "matrix").glob("*.json")))
    parser.add_argument("--checkout", type=Path)
    args = parser.parse_args()
    with TemporaryDirectory() as temp:
        run(args.name, args.checkout, Path(temp))
