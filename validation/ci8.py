"""Exercise real selective CI with a local manifest and a mixed-input case."""

import argparse
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from cases import PROJECTS
from external_v8 import convert
from impact_checks import SOURCES

from batchrift.gate import load


def exercise(kind, repo, manifest, output):
    project = repo.resolve() / PROJECTS[kind][2]
    with TemporaryDirectory() as tmp:
        folder = Path(tmp)
        case = convert(kind, project, folder)
        records = folder / "selected"
        cmd = [
            sys.executable,
            "-m",
            "batchrift",
            "ci",
            manifest,
            "--project",
            project,
            "--changed",
            SOURCES[kind],
            "--cases-dir",
            case.parent,
            "--results-dir",
            records,
            "--out",
            output,
        ]
        if "--debug" in sys.argv:
            cmd.append("--debug")
        code = subprocess.run(cmd, stdout=subprocess.DEVNULL).returncode
        if code not in (0, 1):
            raise ValueError("Selective CI could not complete.")
        report = load(output)
        expected = "pass" if kind == "industrial" else "block"
        if report["decision"] != expected or code != int(expected == "block"):
            raise ValueError("Unexpected decision.")
        if kind == "territories":
            if report["selection"]["uncovered"] != ["fact_sale"] or records.exists():
                raise ValueError("Missing preflight block.")
        else:
            selected = load(records / "run-1.json")
            if len(report["runs"]) != 1 or selected["diagnosis"] != report["runs"][0]["diagnosis"]:
                raise ValueError("Inconsistent CI report.")
        print(f"PASS {kind} | {expected} | {len(report['runs'])} selected executions")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("kind", choices=PROJECTS)
    p.add_argument("--debug", action="store_true")
    for flag in ("repo", "manifest", "output"):
        p.add_argument(flag, type=Path)
    args = p.parse_args()
    exercise(args.kind, args.repo, args.manifest, args.output)
