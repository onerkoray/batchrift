"""Create the interactive release explorer from reviewed local evidence."""

import sys
from pathlib import Path

from batchrift.export import read, render

BASE = Path(__file__).resolve().parents[1] / "evidence"
CASES = {
    "branch/branch": "Upstream loss",
    "branch/masked": "Hidden upstream loss",
    "payments-8": "Payments / 8 days",
    "payments-7": "Payments / 7 days",
    "payments-64": "Payments / watched",
    "payments-neutral": "Payments / midpoint",
    "payments-smart": "Payments / reduction",
    "payments-reduced": "Payments / replay",
    "energy-49": "Energy / 49 hours",
    "energy-48": "Energy / 48 hours",
    "energy-smart": "Energy / reduction",
    "energy-reduced": "Energy / replay",
    "industrial": "Industrial snapshots",
    "territories": "Territory merge",
    "ledger-broken": "Ledger / latest only",
    "ledger-fixed": "Ledger / all transfers",
}


def build():
    reports = []
    for stem, label in CASES.items():
        report = read(BASE / (stem + ".json"))
        report["label"] = label
        reports.append(report)
    return render(reports)


if __name__ == "__main__":
    with Path(sys.argv[1]).open("x", encoding="utf-8") as f:
        f.write(build())
