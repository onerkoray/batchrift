"""Run two independent timed recovery jobs, verify them, then write a compact evidence ZIP."""

import argparse
import json
import subprocess
import sys
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from batchrift.gate import load
from batchrift.soak import audit


def supervise(engine, root, seconds, quick):
    prefix = root / engine
    journal = prefix.with_suffix(".txt")
    report = prefix.with_suffix(".json")
    verified = root / f"{engine}-verified.json"
    common = [sys.executable, "-m", "batchrift"]
    cmd = [
        *common,
        "soak",
        "--engine",
        engine,
        "--journal",
        journal,
        "--out",
        report,
        "--seconds",
        str(seconds),
        "--interval",
        "1" if quick else "30",
        "--interrupt-every",
        "1" if quick else "10",
        "--max-gap",
        "120",
    ]
    verify = [
        *common,
        "verify-soak",
        report,
        "--journal",
        journal,
        "--min-seconds",
        str(seconds),
        "--out",
        verified,
    ]
    if engine == "postgres":
        cmd.append("--restart-server")
        verify.append("--require-server-restart")
    for command in (cmd, verify):
        result = subprocess.run(command, stdout=subprocess.DEVNULL, timeout=seconds + 300)
        if result.returncode not in (0, 1):
            raise RuntimeError(f"Could not complete {engine} recovery test.")
    summary = audit(journal)
    if (
        summary != load(verified)
        or summary != load(report)
        or summary["elapsed_ms"] < seconds * 1000
    ):
        raise ValueError("Inconsistent recovery evidence.")
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="New results directory")
    parser.add_argument("--seconds", type=int, default=86400)
    parser.add_argument("--smoke", action="store_true", help="Short seven-second preflight")
    args = parser.parse_args()
    if not args.smoke and not 600 <= args.seconds <= 604800:
        parser.error("Use 600 through 604800 seconds or --smoke.")
    if args.smoke and args.seconds != 86400:
        parser.error("Use --smoke by itself.")
    seconds = 7 if args.smoke else args.seconds
    root = args.output.resolve()
    root.mkdir(mode=0o700, parents=True, exist_ok=False)
    with ThreadPoolExecutor(max_workers=2) as pool:
        jobs = [
            pool.submit(supervise, engine, root, seconds, args.smoke)
            for engine in ("duckdb", "postgres")
        ]
        summaries = [job.result() for job in jobs]
    ok = all(item["decision"] == "pass" for item in summaries)
    result = dict(
        format="batchrift.endurance/1",
        requested_seconds=seconds,
        smoke=args.smoke,
        decision="pass" if ok else "block",
        jobs=summaries,
    )
    (root / "summary.json").write_text(json.dumps(result, indent=2) + "\n")
    files = sorted(root.glob("*.json")) + sorted(root.glob("*.txt"))
    with zipfile.ZipFile(root / "evidence.zip", "x", zipfile.ZIP_DEFLATED) as bundle:
        for file in files:
            bundle.write(file, file.name)
    with zipfile.ZipFile(root / "evidence.zip") as bundle:
        if bundle.testzip() or any(bundle.read(f.name) != f.read_bytes() for f in files):
            raise ValueError("Evidence packaging failed.")
    print(json.dumps(result, indent=2))
    return int(not ok)


if __name__ == "__main__":
    raise SystemExit(main())
