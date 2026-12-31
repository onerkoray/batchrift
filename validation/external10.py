"""Run one selected real dbt project on late and ordered arrivals without editing the source."""

import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from batchrift.case import load_case, require
from batchrift.gate import checked, load
from batchrift.project import stage

BASE = Path(__file__).resolve().parent / "projects"
INDEX = load(BASE / "index.json")


def fixture(name, ordered):
    case = load(BASE / f"{name}.json")
    if ordered:
        case["steps"][0], case["steps"][1] = case["steps"][1], case["steps"][0]
    return case


def execute(name, checkout, output, ordered=False, debug=False):
    row = INDEX[name]
    project = (checkout / row["project"]).resolve()
    sql = project / row["sql"]
    require(
        sql.is_file()
        and not sql.is_symlink()
        and hashlib.sha256(sql.read_bytes()).hexdigest() == row["sql_sha256"],
        "Target SQL changed.",
    )
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        case = root / "input.json"
        case.write_text(json.dumps(fixture(name, ordered)))
        cfg, _ = load_case(case, project)
        _, digest, _ = stage(project, root / "project", cfg.get("package_pins"))
        baseline = BASE.parents[1] / "evidence/v10/real" / f"{name}.json"
        if baseline.exists():
            require(
                load(baseline)["project_sha256"] == digest,
                "Project resources differ from the reviewed tree.",
            )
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
            "--jobs",
            "2",
            "--out",
            output,
        ]
        if debug:
            cmd.append("--debug")
        result = subprocess.run(cmd, stdout=subprocess.DEVNULL, timeout=1200)
        require(result.returncode in (0, 1), "Matrix inconclusive.")
        report = load(output)
        checked(report)
        require(
            report["case_sha256"] == cfg["digest"]
            and report["project_sha256"] == digest
            and report["model"] == cfg["model"],
            "Replay identity changed.",
        )
        require(result.returncode == int(report["verdict"] != "stable"), "Unexpected exit code.")
        print(
            "PASS",
            name,
            "ordered" if ordered else "late",
            report["verdict"],
            report["dbt_runs"],
            "dbt calls",
        )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("name", choices=INDEX)
    p.add_argument("checkout", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--ordered", action="store_true")
    p.add_argument("--debug", action="store_true")
    a = p.parse_args()
    execute(a.name, a.checkout, a.output, a.ordered, a.debug)
