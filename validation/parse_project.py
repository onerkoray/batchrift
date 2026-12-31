"""Parse a reviewed checkout on a disposable local profile. Keep manifests private."""

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory


def parse(project, output, utils=None):
    if output.exists() or output.resolve().is_relative_to(project.resolve()):
        raise ValueError("Choose an unused path outside the checkout.")
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        ignored = shutil.ignore_patterns(
            ".git",
            "profiles.yml",
            ".env",
            "target",
            "logs",
            ".user.yml",
            "*.duckdb",
            "*.duckdb.wal",
        )
        folder = root / "project"
        shutil.copytree(project, folder, ignore=ignored)
        if utils:
            dest = folder / "dbt_packages/dbt_utils"
            if not dest.exists():
                shutil.copytree(utils, dest, ignore=ignored)
        (root / "profiles.yml").write_text(
            "batchrift:\n  target: local\n  outputs:\n    local:\n      type: duckdb\n      path: 'parse.duckdb'\n      threads: 1\n"
        )
        env = dict(
            PATH=os.environ["PATH"],
            HOME=tmp,
            DBT_SEND_ANONYMOUS_USAGE_STATS="false",
            DBT_USE_COLORS="false",
            RAW_STORAGE_TARGET="local",
            RFAM_DATA_SOURCE="fixtures",
            DANISH_DEMOCRACY_DATA_SOURCE="fixtures",
        )
        dbt = Path(sys.executable).parent / ("dbt.exe" if os.name == "nt" else "dbt")
        subprocess.run(
            [
                str(dbt),
                "parse",
                "--no-partial-parse",
                "--project-dir",
                "project",
                "--profiles-dir",
                ".",
                "--profile",
                "batchrift",
            ],
            env=env,
            cwd=root,
            check=True,
            timeout=300,
        )
        with output.open("xb") as out:
            out.write((folder / "target/manifest.json").read_bytes())


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("project", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--utils", type=Path)
    args = p.parse_args()
    parse(args.project, args.output, args.utils)
