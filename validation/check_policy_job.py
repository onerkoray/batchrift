"""Run the sample workflow's read-only dbt gate locally. No comments are published."""

import os
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

import yaml

ROOT = Path(__file__).resolve().parents[1]


def main():
    config = yaml.safe_load((ROOT / ".github/workflows/policy.yml").read_text())
    step = config["jobs"]["gate"]["steps"][-1]
    with TemporaryDirectory() as tmp:
        folder = Path(tmp)
        summary = folder / "summary.md"
        output = folder / "output"
        env = dict(
            os.environ,
            GITHUB_OUTPUT=str(output),
            GITHUB_STEP_SUMMARY=str(summary),
            PATH=str(Path(sys.executable).parent) + os.pathsep + os.environ["PATH"],
        )
        subprocess.run(
            ["bash", "-c", step["run"]],
            cwd=ROOT,
            env=env,
            check=True,
            capture_output=True,
            timeout=600,
        )
        if output.read_text().splitlines() != [
            "decision=pass",
            "result=stable",
            "calls=20",
            "plans=2",
        ] or "BatchRift · PASS" not in summary.read_text(encoding="utf8"):
            raise SystemExit("Unexpected policy outputs.")
    print(
        "PASS local policy job | installed wheel, paired exact division, 20 calls, pass and summary"
    )


if __name__ == "__main__":
    main()
