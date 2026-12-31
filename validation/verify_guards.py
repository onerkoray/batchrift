"""Run a generated test before and after a repair in a disposable project copy."""

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from batchrift.export import generate, read

ROOT = Path(__file__).resolve().parents[1]


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("name", choices=("branch", "masked", "payments"))
    p.add_argument("--checkout", type=Path)
    args = p.parse_args()
    external = args.name == "payments"
    if external and not args.checkout:
        p.error("Supply a reviewed checkout.")
    source = args.checkout / "subscription_analytics" if external else ROOT / "examples/branch"
    fixture = (
        ROOT / "validation/reduced/payments.json" if external else source / (args.name + ".json")
    )
    report = read(
        ROOT / "evidence" / ("payments-reduced.json" if external else f"branch/{args.name}.json")
    )
    script = ROOT / f"validation/generated/guard_{args.name}.py"
    if generate(report) != script.read_text(encoding="utf-8"):
        raise SystemExit("Generated test has drifted.")
    with TemporaryDirectory() as tmp:
        project = Path(tmp) / "project"
        shutil.copytree(
            source,
            project,
            ignore=shutil.ignore_patterns("logs", "target", "profiles.yml", ".git", "*.duckdb"),
        )
        sql = project / "models" / ("marts/fct_payments.sql" if external else "accepted.sql")
        for fixed in (False, True):
            if fixed:
                old, new = (
                    ("interval '7 days'", "interval '8 days'")
                    if external
                    else ("where t > (select max(t)", "where id > (select max(id)")
                )
                contents = sql.read_text()
                if contents.count(old) != 1:
                    raise SystemExit("Unexpected SQL revision.")
                sql.write_text(contents.replace(old, new))
            result = subprocess.run(
                [sys.executable, str(script)],
                capture_output=True,
                text=True,
                env=dict(os.environ, BATCHRIFT_CASE=str(fixture), BATCHRIFT_PROJECT=str(project)),
            )
            if result.returncode != int(not fixed) or (
                not fixed and "The batch difference is still present." not in result.stderr
            ):
                raise SystemExit("Unexpected regression outcome.")
            print(
                f"PASS {args.name} | {'repaired' if fixed else 'original'} | expected unittest exit {result.returncode}",
                flush=True,
            )


if __name__ == "__main__":
    main()
