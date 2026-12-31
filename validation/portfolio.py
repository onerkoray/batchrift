"""Build a portable, row-free offline report from the twelve release measurements."""

import json
import sys
from argparse import Namespace
from pathlib import Path
from tempfile import TemporaryDirectory

from batchrift.history import database, export

ARCHIVE = Path(__file__).resolve().parents[1] / "evidence/v6"
RUNS = [
    ("control", "Division lab", "Exact quotient"),
    ("repeat", "Division lab", "Repeat"),
    ("division", "Division lab", "Integer division"),
    ("division-promoted", "Division lab", "Explicit promotion"),
    ("territories", "Territory dimension", "Quoted interval"),
    ("energy", "Energy platform", "Dialect adjustments"),
    ("industrial", "Industrial operations", "Validated casts"),
    ("industrial-promoted", "Industrial operations", "Ratio promotion"),
    ("payment-cache", "Subscription analytics", "Shared prefixes"),
    ("payment-independent", "Subscription analytics", "Independent runs"),
    ("late-probe", "Subscription analytics", "Eight-day probe"),
    ("late-measured", "Subscription analytics", "Twelve-day window"),
]


def build(output):
    with TemporaryDirectory() as folder:
        db = Path(folder) / "archive.sqlite"
        for stem, label, run in RUNS:
            report = json.loads((ARCHIVE / "matrix" / (stem + ".json")).read_text())
            database(db, [report], label, run)
        export(
            Namespace(
                database=db, out=output, add=[], project_label=None, run_label=None, portfolio=True
            )
        )


if __name__ == "__main__":
    build(Path(sys.argv[1]))
