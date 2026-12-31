"""Preflight coverage, bind the project, then execute only selected matrix cases."""

import json
import re
import subprocess
from argparse import Namespace
from pathlib import Path
from tempfile import TemporaryDirectory

from .case import require
from .gate import checked
from .impact import determine, read, select_cases
from .matrix import evaluate
from .project import stage


def git_paths(root, base):
    require(
        re.fullmatch(r"(?:[a-fA-F0-9]{40}|[a-fA-F0-9]{64})", base), "Use a full base commit ID."
    )
    result = subprocess.run(
        [
            "git",
            "-C",
            str(root),
            "diff",
            "--relative",
            "--name-only",
            "--no-renames",
            "-z",
            base,
            "HEAD",
            "--",
            ".",
        ],
        check=True,
        capture_output=True,
        timeout=60,
    )
    return [v.decode("utf-8") for v in result.stdout.split(b"\0") if v]


def run(args):
    require(
        args.timeout > 0 and (not args.pg_major or args.engine == "both"),
        "Check timeout and engine selection.",
    )
    root = args.project.resolve()
    paths = list(args.changed)
    if args.git_base:
        paths.extend(git_paths(root, args.git_base))
    require(args.base or paths or args.git_base, "Select changed paths or a baseline.")
    manifest = read(args.manifest)
    base = read(args.base) if args.base else (manifest if not paths else None)
    selection = determine(manifest, paths, base)
    with TemporaryDirectory() as tmp:
        name, digest, _ = stage(root, Path(tmp) / "project")
    require(name == selection["project"], "Manifest and project names differ.")
    registry = select_cases(selection, args.cases_dir)
    result = dict(
        format="batchrift.ci/1",
        project_sha256=digest,
        selection=selection,
        runs=[],
        decision="block",
    )
    if selection["uncovered"]:
        return dict(result, reason="missing_cases")
    if args.results_dir:
        args.results_dir.mkdir(mode=0o700, exist_ok=False)
    if not registry:
        return dict(result, decision="pass", reason="no_affected_incremental_models")
    for i, (label, (model, case_digest)) in enumerate(registry.items(), 1):
        settings = Namespace(
            case=args.cases_dir / label,
            project=root,
            engine=args.engine,
            pg_major=args.pg_major,
            timeout=args.timeout,
            stream=True,
            explain=True,
            profile_run=True,
            chunk_rows=8192,
            jobs=2,
            reuse_prefixes=False,
            debug=args.debug,
            port_plan=None,
            proposal=None,
            postgres_project=None,
            budget=None,
            seed=None,
        )
        report = evaluate(settings)
        checked(report)
        require(
            (model, case_digest, digest)
            == (report["model"], report["case_sha256"], report["project_sha256"]),
            "Inputs changed during selection.",
        )
        if args.results_dir:
            with (args.results_dir / f"run-{i}.json").open("x", encoding="utf8") as file:
                json.dump(report, file, indent=2)
                file.write("\n")
        result["runs"].append(
            dict(
                case=label,
                case_sha256=case_digest,
                model=model,
                verdict=report["verdict"],
                calls=report["dbt_runs"],
                diagnosis=report["diagnosis"],
            )
        )
    if all(row["verdict"] == "stable" for row in result["runs"]):
        result["decision"] = "pass"
    return result
