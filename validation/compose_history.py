"""Create a fresh snapshot using an ephemeral history database."""

import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]


def reports():
    evidence = ROOT / "evidence"
    matrix = evidence / "v5/matrix"
    first = sorted(evidence.glob("*.json"))
    last = matrix / "payment-candidate.json"
    return first + sorted(p for p in matrix.glob("*.json") if p != last) + [last]


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("Provide a new HTML file path.")
    with TemporaryDirectory() as tmp:
        subprocess.run(
            [
                sys.executable,
                "-m",
                "batchrift",
                "history",
                Path(tmp) / "runs.sqlite",
                "--add",
                *reports(),
                "--out",
                sys.argv[1],
            ],
            check=True,
        )
