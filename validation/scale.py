"""Linux end-to-end workload test with sampled process-tree resident memory."""

import argparse
import csv
import hashlib
import json
import sys
import time
from pathlib import Path
from subprocess import DEVNULL, Popen
from tempfile import TemporaryDirectory

from cases import payments

ROOT = Path(__file__).resolve().parents[1]


def tree(pid):
    children = {}
    for path in Path("/proc").glob("[0-9]*/status"):
        try:
            lines = path.read_text().splitlines()
        except (OSError, UnicodeError):
            continue
        fields = {
            line.split(":")[0]: int(line.split()[1])
            for line in lines
            if line.startswith(("PPid:", "VmRSS:"))
        }
        children.setdefault(fields.get("PPid"), []).append(
            (int(path.parent.name), fields.get("VmRSS", 0))
        )

    def descend(parent):
        return sum(rss + descend(child) for child, rss in children.get(parent, ()))

    return sum(
        rss for group in children.values() for child, rss in group if child == pid
    ) + descend(pid)


def inputs(folder, kind, n):
    ledger = kind == "ledger"
    cfg = json.loads((ROOT / "examples/ledger/fixed.json").read_text()) if ledger else payments(8)
    rel = "raw.transfers" if ledger else "raw.payments"
    subscription = cfg["steps"][0].get("raw.subscriptions")
    cfg["steps"] = []
    for i, (start, end) in enumerate(((1, n // 2 + 1), (n // 2 + 1, n + 1))):
        path = folder / f"events{i}.csv"
        with path.open("w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(cfg["relations"][rel]["columns"])
            for seq in range(start, end):
                date = "2026-01-20" if not i else ("2026-01-12" if seq == start else "2026-01-21")
                writer.writerow(
                    [seq, seq % 11 - 5]
                    if ledger
                    else [seq, 77, 51, date, "32.99", "EUR", "succeeded", date]
                )
        cfg["steps"].append({rel: path.name})
    if subscription:
        cfg["steps"][0]["raw.subscriptions"] = subscription
    path = folder / "case.json"
    path.write_text(json.dumps(cfg))
    return path


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("kind", choices=["ledger", "payments"])
    p.add_argument("--rows", type=int, required=True)
    p.add_argument("--checkout", type=Path)
    args = p.parse_args()
    if not sys.platform.startswith("linux") or not 2 <= args.rows <= 10000000:
        p.error("Use Linux and 2 to 10000000 input events.")
    project = ROOT / "examples/ledger"
    if args.kind == "payments":
        if not args.checkout:
            p.error("Supply the reviewed payments checkout.")
        project = args.checkout / "subscription_analytics"
        model = project / "models/marts/fct_payments.sql"
        if (
            hashlib.sha256(model.read_bytes()).hexdigest()
            != "d216967a5944460a0540900ed08371bfb72329e7de7fae8f123bc4776dbd7f3b"
        ):
            p.error("Unexpected external target revision.")
    with TemporaryDirectory() as tmp:
        case = inputs(Path(tmp), args.kind, args.rows)
        out = Path(tmp) / "report.json"
        start = time.monotonic()
        proc = Popen(
            [
                sys.executable,
                "-m",
                "batchrift",
                "check",
                str(case),
                "--project",
                str(project),
                "--dag",
                "--timeout",
                "1800",
                "--out",
                str(out),
            ],
            stdout=DEVNULL,
        )
        peak = samples = 0
        while proc.poll() is None:
            peak = max(peak, tree(proc.pid))
            samples += 1
            time.sleep(0.05)
        elapsed = time.monotonic() - start
        expected = 0 if args.kind == "ledger" else 1
        if proc.returncode != expected or peak <= 0:
            raise SystemExit(f"Unexpected exit {proc.returncode} or missing samples at {peak} KiB.")
        r = json.loads(out.read_text())
        delta = r["edges"][0]["comparisons"][0]["diff"]
        if (
            r["summary"]["dbt_runs"] != 10
            or delta["missing_keys"] != expected
            or delta["left_rows"] != (args.rows if expected else 2)
            or delta["extra_keys"]
            or delta["changed_keys"]
        ):
            raise SystemExit("Unexpected output shape.")
        if r["verdict"] != ("sensitive" if expected else "stable"):
            raise SystemExit("Unexpected graph verdict.")
        print(
            json.dumps(
                dict(
                    case=args.kind,
                    events=args.rows,
                    seconds=round(elapsed, 3),
                    peak_tree_rss_mib=round(peak / 1024, 2),
                    samples=samples,
                    models=len(r["dag"]["nodes"]),
                    verdict=r["verdict"],
                    dbt_calls=r["summary"]["dbt_runs"],
                    delta=delta,
                    case_sha256=r["case_sha256"],
                    project_sha256=r["project_sha256"],
                ),
                indent=2,
            )
        )


if __name__ == "__main__":
    main()
