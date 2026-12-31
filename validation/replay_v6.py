"""Regenerate one release matrix using a trusted local repository and installed CLI."""

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from cases import PROJECTS, make
from portfolio import ARCHIVE, RUNS
from replay_matrix import cli

from batchrift.gate import checked

ROOT = ARCHIVE.parents[1]


def run(tag, checkout, tmp):
    expected = json.loads((ARCHIVE / "matrix" / (tag + ".json")).read_text())
    from batchrift import __version__

    expected["version"] = __version__
    model = expected["model"]
    key = {
        "fct_payments": "payments",
        "dim_territories": "territories",
        "fct_energy_efficiency": "industrial",
        "fct_energy_hourly": "energy",
    }.get(model)
    if key:
        if not checkout:
            raise SystemExit("Pass --checkout with the reviewed repository root.")
        project = checkout.resolve() / PROJECTS[key][2]
        if key == "payments":
            case = (
                ROOT / "validation/fixtures/payments-12.json"
                if tag.startswith("late-")
                else make("payments-8", project, tmp / "inputs")
            )
        elif key == "energy":
            case = ROOT / "validation/reduced/energy.json"
        else:
            case = make(key, project, tmp / "inputs")
    else:
        project = ROOT / "examples/division"
        case = project / ("even.json" if tag in ("repeat", "control") else "case.json")
    flags = ["--profile-run", "--project", project, "--jobs", str(expected["workers"])]
    if expected["performance"]["reuse"]:
        flags.append("--reuse-prefixes")
    if "postgres_project_sha256" in expected:
        scan = {"industrial-promoted": "promote", "division-promoted": "division"}.get(tag, tag)
        port = tmp / "plan.json"
        promote = ["--promote-division"] if tag.endswith("-promoted") else []
        plan = cli("compat", model, "--project", project, "--out", port, *promote, code=0)
        if plan != json.loads((ARCHIVE / "scans" / (scan + ".json")).read_text()):
            raise SystemExit("Port plan differs.")
        flags += ["--port-plan", port]
    if "candidate" in expected:
        proposal = tmp / "suggestion.json"
        measured = tag == "late-measured"
        source = tmp / "late.json"
        check = cli(
            "check",
            case,
            "--project",
            project,
            "--reuse-prefixes",
            "--dag",
            "--json",
            "--out",
            source,
            code=1,
        )
        if check != dict(json.loads((ARCHIVE / "late.json").read_text()), version=__version__):
            raise SystemExit("Different late arrival diagnosis.")
        extra = ["--case", case, "--derive-from", "raw.payments.created_at"] if measured else []
        record = cli("suggest", source, "--project", project, "--out", proposal, *extra, code=0)
        if record != json.loads(
            (ARCHIVE / ("measured.json" if measured else "probe.json")).read_text()
        ):
            raise SystemExit("Different proposal.")
        flags += ["--proposal", proposal]
    result = cli("matrix", case, *flags, code=int(expected["verdict"] != "stable"))
    checked(result)
    for data in (expected, result):
        data["performance"].pop("elapsed_ms")
    if result["versions"]["postgres"]["database"] != expected["versions"]["postgres"]["database"]:
        print("PostgreSQL build differs. Excluding that build number.")
        expected["versions"]["postgres"]["database"] = result["versions"]["postgres"]["database"]
    if result != expected:
        raise SystemExit("Different result, schedule, adapter or cache counts.")
    print(f"PASS {tag} | {result['verdict']} | {result['dbt_runs']} calls | elapsed time excluded")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("name", choices=[r[0] for r in RUNS])
    p.add_argument("--checkout", type=Path)
    args = p.parse_args()
    with TemporaryDirectory() as folder:
        run(args.name, args.checkout, Path(folder))
