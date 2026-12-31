"""Recreate one evidence report using a reviewed external checkout or the ledger."""

import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from cases import PROJECTS, make

ROOT = Path(__file__).resolve().parents[1]
MODEL_SHA256 = {
    "territories": "10959f6eae9ecce61272b9cb33ff1ef24e5f03739c713b042740d57c62707bae",
    "industrial": "9d7ac0c7bb7cb91285246769a8b39bb3e5acc06e7fcb4e7aff31b17ae601903b",
    "energy": "efdb8c4f50ea97412a1ef080d7d4f2b7019b0e570bfa3816858511474afaeaaf",
    "payments": "d216967a5944460a0540900ed08371bfb72329e7de7fae8f123bc4776dbd7f3b",
}
NAMES = [p.stem for p in (ROOT / "evidence").glob("*.json")]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("name", choices=sorted(NAMES))
    parser.add_argument(
        "--checkout", type=Path, help="reviewed repository root with dependencies prepared"
    )
    parser.add_argument(
        "--independent",
        action="store_true",
        help="Disable reuse and compare all non-cost fields with the optimized report",
    )
    args = parser.parse_args()
    kind, _, variant = args.name.partition("-")
    expected = json.loads((ROOT / "evidence" / (args.name + ".json")).read_text(encoding="utf-8"))
    from batchrift import __version__

    expected["version"] = __version__
    with TemporaryDirectory() as temp:
        flags = []
        reduced = ROOT / "validation" / "reduced" / (kind + ".json")
        if kind == "ledger":
            project = ROOT / "examples/ledger"
            case = project / (variant + ".json")
        else:
            if not args.checkout:
                parser.error("An external case requires --checkout.")
            project = args.checkout.resolve() / PROJECTS[kind][2]
            sql = (
                project
                / "models"
                / ("curated" if kind == "territories" else "marts")
                / (expected["model"] + ".sql")
            )
            if hashlib.sha256(sql.read_bytes()).hexdigest() != MODEL_SHA256[kind]:
                raise SystemExit("Model bytes differ from the recorded revision.")
            case = reduced if variant == "reduced" else make(args.name, project, temp)
            if variant == "smart":
                export = Path(temp) / "export.json"
                flags = [
                    "--shrink",
                    str(export),
                    "--max-probes",
                    "6" if kind == "payments" else "3",
                ]
                if kind == "payments":
                    flags.append("--shrink-rows")
        flags.append("--dag")
        if args.independent:
            cost = expected["planning"]["independent_dbt_runs"]
            expected["planning"]["estimated_dbt_runs"] = cost
            expected["planning"]["reuse_prefixes"] = False
            expected["summary"]["dbt_runs"] = cost
        else:
            flags.append("--reuse-prefixes")
        proc = subprocess.run(
            [
                sys.executable,
                "-m",
                "batchrift",
                "check",
                str(case),
                "--project",
                str(project),
                "--json",
                "--timeout",
                "900",
                *flags,
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        code = 0 if expected["verdict"] == "stable" else 1
        if proc.returncode != code or json.loads(proc.stdout) != expected:
            raise SystemExit(f"FAIL {args.name} | exit {proc.returncode} | unexpected result")
        if variant == "smart" and json.loads(export.read_text()) != json.loads(reduced.read_text()):
            raise SystemExit("The reduced input differs from the recorded fixture.")
        mode = "independent" if args.independent else "reuse"
        print(f"PASS {args.name} | {mode} | {expected['verdict']} | exit {proc.returncode}")


if __name__ == "__main__":
    main()
