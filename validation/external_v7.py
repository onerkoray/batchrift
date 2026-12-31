"""Run one streaming matrix on a reviewed checkout. Preserve unexpected differences."""

import argparse
import json
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from cases import PROJECTS, make

from batchrift.gate import checked

ROOT = Path(__file__).resolve().parents[1]
OLD = ROOT / "evidence/v6"
BASELINES = {
    "payments": "payment-cache",
    "industrial": "industrial-promoted",
    "territories": "territories",
    "energy": "energy",
}


def comparable(d):
    return {k: v for k, v in d.items() if k not in ("version", "versions", "performance", "stream")}


def replay(kind, repo, major, destination, debug=False):
    tag = BASELINES[kind]
    prev = json.loads((OLD / "matrix" / (tag + ".json")).read_text())
    project = repo.resolve() / PROJECTS[kind][2]
    flags = [
        "--project",
        project,
        "--pg-major",
        str(major),
        "--stream",
        "--chunk-rows",
        "3",
        "--profile-run",
        "--out",
        destination,
    ]
    if debug:
        flags.append("--debug")
    with TemporaryDirectory() as tmp:
        if kind == "payments":
            case = make("payments-8", project, Path(tmp))
            flags.extend(["--reuse-prefixes", "--jobs", "4"])
        else:
            case = (
                ROOT / "validation/reduced/energy.json"
                if kind == "energy"
                else make(kind, project, Path(tmp))
            )
            flags.extend(
                [
                    "--port-plan",
                    OLD / "scans" / (("promote" if kind == "industrial" else kind) + ".json"),
                ]
            )
        code = subprocess.run(
            [sys.executable, "-m", "batchrift", "matrix", case, *flags], stdout=subprocess.DEVNULL
        ).returncode
    if code not in (0, 1):
        raise SystemExit("Matrix failed to complete.")
    data = json.loads(destination.read_text())
    checked(data)
    if (
        comparable(prev) != comparable(data)
        or int(data["versions"]["postgres"]["database"]) // 10000 != major
        or code != int(data["verdict"] != "stable")
    ):
        raise SystemExit("Unexpected result. Inspect the newly written report.")
    print(
        f"PASS {kind} | PostgreSQL {major} | {data['verdict']} | {data['dbt_runs']} calls | same outcome as 0.6.0"
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("kind", choices=sorted(BASELINES))
    p.add_argument("repo", type=Path)
    p.add_argument("major", type=int, choices=[16, 17, 18])
    p.add_argument("destination", type=Path)
    p.add_argument("--debug", action="store_true")
    args = p.parse_args()
    replay(args.kind, args.repo, args.major, args.destination, args.debug)
