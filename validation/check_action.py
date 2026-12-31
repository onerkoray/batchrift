"""Execute the action's actual Bash body locally with disposable environment files."""

import json
import os
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

import yaml

ROOT = Path(__file__).resolve().parents[1]


def main():
    project = ROOT / "examples/ledger"
    step = yaml.safe_load((ROOT / "action.yml").read_text())["runs"]["steps"][0]
    with TemporaryDirectory() as tmp:
        folder = Path(tmp)
        summary = folder / "summary.md"
        for label, expected, text in [
            ("fixed", 0, "stable"),
            ("broken", 1, "sensitive"),
            ("invalid", 2, "inconclusive"),
            ("bad-option", 2, "Expected true or false"),
        ]:
            summary.write_text("", encoding="utf-8")
            case = folder / "input case.json"
            if label in ("fixed", "broken"):
                data = json.loads((project / f"{label}.json").read_text())
                data["plans"] = [[], [2]]
                case.write_text(json.dumps(data), encoding="utf-8")
            else:
                case.write_text("invalid", encoding="utf-8")
            env = dict(
                os.environ,
                GITHUB_STEP_SUMMARY=str(summary),
                DAG_MODE="true",
                CASE_FILE=str(case),
                DBT_ROOT=str(project),
                REUSE="true" if label != "bad-option" else "unexpected",
                PATH=os.path.dirname(sys.executable) + os.pathsep + os.environ["PATH"],
            )
            proc = subprocess.run(
                ["bash", "-c", step["run"]],
                env=env,
                cwd=tmp,
                capture_output=True,
                text=True,
                timeout=600,
            )
            content = summary.read_text(encoding="utf-8")
            annotation = "::error" if expected else "::notice"
            if (
                proc.returncode != expected
                or annotation not in proc.stdout
                or (expected != 2 and "Graph coverage includes 2 models" not in content)
                or text not in (proc.stdout if label == "bad-option" else content)
                or tmp in content
            ):
                raise SystemExit(f"Action simulation failed for {label}, exit {proc.returncode}")
            print(f"PASS {label} | exit {expected} | {annotation}", flush=True)


if __name__ == "__main__":
    main()
