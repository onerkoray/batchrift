"""Generate a controlled stable, sensitive, stable sequence by toggling a SQL clause."""

import json
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from batchrift.gate import checked, load

ROOT = Path(__file__).resolve().parents[1]


def run(dest):
    dest.mkdir()
    with TemporaryDirectory() as temp:
        folder = Path(temp)
        project = folder / "ledger"
        shutil.copytree(ROOT / "examples/ledger", project)
        sql = project / "models/balances.sql"
        original = sql.read_text()
        fixed = original.replace("and var('latest_only', true)", "and false")
        case = folder / "ledger.json"
        case.write_text(json.dumps(dict(load(project / "broken.json"), plans=[[], [1]])))
        for step, code in enumerate([0, 1, 0], 1):
            sql.write_text(original if code else fixed)
            destfile = dest / f"run-{step}.json"
            cmd = [
                sys.executable,
                "-m",
                "batchrift",
                "matrix",
                case,
                "--project",
                project,
                "--stream",
                "--engine",
                "duckdb",
                "--explain",
                "--profile-run",
                "--out",
                destfile,
            ]
            proc = subprocess.run(cmd, stdout=subprocess.DEVNULL)
            data = load(destfile)
            checked(data)
            if proc.returncode != code or data["verdict"] != ("sensitive" if code else "stable"):
                raise ValueError("Unexpected example outcome.")
            print(
                "PASS",
                step,
                data["verdict"],
                data["diagnosis"].get("hypothesis", "no_difference"),
                flush=True,
            )


if __name__ == "__main__":
    run(Path(sys.argv[1]))
