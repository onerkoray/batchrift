"""Generate local policy decisions from archived reports. No remote API calls."""

import argparse
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MATRIX = ROOT / "evidence/v6/matrix"
EXAMPLES = [
    ("control", "strict", 0),
    ("payment-cache", "strict", 1),
    ("late-probe", "evaluate", 1),
    ("late-measured", "strict", 1),
    ("late-measured", "evaluate", 0),
    ("industrial", "variant", 1),
    ("industrial-promoted", "variant", 0),
    ("repeat", "performance", 0),
    ("control", "performance", 1),
]


def run(dest):
    dest.mkdir(exist_ok=True)
    for tag, rule, code in EXAMPLES:
        stem = tag + "-" + rule
        extra = []
        if rule == "performance":
            other = "control" if tag == "repeat" else "repeat"
            extra = ["--baseline", MATRIX / (other + ".json")]
        proc = subprocess.run(
            [
                sys.executable,
                "-m",
                "batchrift",
                "gate",
                MATRIX / (tag + ".json"),
                "--policy",
                ROOT / "examples/policy" / (rule + ".json"),
                "--out",
                dest / (stem + ".json"),
                "--comment",
                dest / (stem + ".txt"),
                *extra,
            ],
            capture_output=True,
            text=True,
        )
        if proc.returncode != code:
            raise SystemExit("Unexpected policy outcome for " + stem)
        print("PASS", stem, "|", json.loads(proc.stdout)["decision"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    run(parser.parse_args().destination)
