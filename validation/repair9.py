"""Derive time-window edits on reviewed external projects and test disjoint later periods."""

import argparse
import datetime as dt
import json
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from cases import PROJECTS, energy, payments

from batchrift.gate import load

SPECS = {
    "payments": (payments, 10, "raw.payments.created_at"),
    "energy": (energy, 52, "raw.smard_series.ts_utc"),
}


def make(kind, lag, offset):
    doc = SPECS[kind][0](lag)
    doc["plans"] = [[], [1]]
    for step in doc["steps"]:
        for name, rows in step.items():
            for row in rows:
                for i, typ in enumerate(doc["relations"][name]["columns"].values()):
                    if typ in ("DATE", "TIMESTAMP") and row[i] is not None:
                        value = dt.datetime.fromisoformat(row[i]) + dt.timedelta(days=offset)
                        row[i] = (
                            value.date().isoformat() if typ == "DATE" else value.isoformat(sep=" ")
                        )
                if name == "raw.payments":
                    row[0] += offset
                    row[4] = str(20 + offset) + ".99"
                if name == "raw.smard_series":
                    row[2] += offset
    return doc


def run(kind, checkout, output, beyond=False, debug=False, replay_dir=None):
    project = checkout.resolve() / PROJECTS[kind][2]
    _, lag, field = SPECS[kind]
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        train, holdout, proposal = [
            root / name for name in ("train.json", "unseen.json", "proposal.json")
        ]
        train.write_text(json.dumps(make(kind, lag, 0)))
        holdout.write_text(
            json.dumps(make(kind, lag + (1 if beyond else -1), 90 if beyond else 45))
        )
        cmd = [
            sys.executable,
            "-m",
            "batchrift",
            "repair",
            train,
            "--project",
            project,
            "--derive-from",
            field,
            "--holdout",
            holdout,
            "--proposal-out",
            proposal,
            "--out",
            output,
        ]
        if debug:
            cmd.append("--debug")
        code = subprocess.run(cmd, stdout=subprocess.DEVNULL).returncode
        if code != int(beyond) or proposal.exists() == beyond:
            raise ValueError("Unexpected candidate decision or output.")
        d = load(output)
        if d["decision"] != ("block" if beyond else "pass"):
            raise ValueError("Wrong candidate decision.")
        if replay_dir is not None and not beyond:
            replay_dir.mkdir(parents=True, exist_ok=True)
            replay = replay_dir / f"{kind}.json"
            subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "batchrift",
                    "matrix",
                    train,
                    "--project",
                    project,
                    "--engine",
                    "duckdb",
                    "--proposal",
                    proposal,
                    "--stream",
                    "--explain",
                    "--profile-run",
                    "--out",
                    replay,
                ],
                check=True,
                stdout=subprocess.DEVNULL,
            )
            result = load(replay)
            original = d["pairs"][0]["candidate"]
            for report in (result, original):
                report["performance"].pop("elapsed_ms")
            if result != original or result["verdict"] != "stable":
                raise ValueError("Export replay differs from the staged candidate.")
            with (replay_dir / f"{kind}-proposal.json").open("xb") as f:
                f.write(proposal.read_bytes())
            print(f"PASS {kind} | exported proposal replays on training input", flush=True)
        print(
            f"PASS {kind} | {d['edit']['after']} | {d['decision']} | disjoint holdout | export {proposal.exists()}",
            flush=True,
        )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("kind", choices=SPECS)
    p.add_argument("checkout", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--beyond", action="store_true")
    p.add_argument("--debug", action="store_true")
    p.add_argument("--replay-dir", type=Path)
    a = p.parse_args()
    run(a.kind, a.checkout, a.output, a.beyond, a.debug, a.replay_dir)
