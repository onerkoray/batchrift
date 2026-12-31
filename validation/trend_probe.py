"""Assess one held-out duration and explicitly simulate an over-budget duration."""

import json
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1] / "evidence/v7"


def probe():
    history = [ROOT / "matrix/territories-17.json"] + [
        ROOT / f"timings/territories-17-{i}.json" for i in (2, 3)
    ]
    current = ROOT / "timings/territories-17-4.json"
    cli = [sys.executable, "-m", "batchrift"]
    with TemporaryDirectory() as tmp:
        db = Path(tmp) / "timings.sqlite"
        subprocess.run(
            [*cli, "history", db, "--add", *history], check=True, stdout=subprocess.DEVNULL
        )

        def assess(path, expected):
            dest = path.name + ".out"
            output = db.parent / dest
            run = subprocess.run(
                [*cli, "trend", path, "--history", db, "--out", output], stdout=subprocess.DEVNULL
            )
            if run.returncode != expected:
                raise ValueError("Unexpected trend exit code.")
            return json.loads(output.read_text())

        real = assess(current, 0)
        candidate = json.loads(current.read_text())
        candidate["performance"]["elapsed_ms"] = real["limit_ms"] + 1
        simulated = db.parent / "simulated.json"
        simulated.write_text(json.dumps(candidate))
        return dict(measured=real, simulated_one_ms_over=assess(simulated, 1))


if __name__ == "__main__":
    print(json.dumps(probe(), indent=2))
