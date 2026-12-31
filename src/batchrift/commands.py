"""Additional commands for the comparison suite."""

import json
import sys
from pathlib import Path

from .case import Invalid, require


def register(actions):
    qualification = actions.add_parser(
        "qualify", help="Verify paired recovery evidence against a 24-hour default"
    )
    qualification.add_argument("archive", type=Path)
    qualification.add_argument("--min-seconds", type=int, default=86400)
    qualification.add_argument("--out", type=Path)
    review = actions.add_parser("review", help="Replay the base case against PR or queue checkouts")
    review.add_argument("--event", required=True, choices=["pull_request", "merge_group"])
    for flag in ["payload", "project", "base-project", "case"]:
        review.add_argument("--" + flag, type=Path, required=True)
    review.add_argument("--percent", type=int, default=30)
    review.add_argument("--pg-major", type=int, choices=(16, 17, 18), required=True)
    review.add_argument("--timeout", type=int, default=900)
    review.add_argument("--summary", type=Path)
    review.add_argument("--out", type=Path)
    repair = actions.add_parser(
        "repair", help="Generate a staged SQL candidate and challenge it on unseen timestamps"
    )
    repair.add_argument("case", type=Path)
    repair.add_argument("--project", type=Path, required=True)
    repair.add_argument("--holdout", type=Path, nargs="+", required=True)
    repair.add_argument("--derive-from", required=True)
    repair.add_argument("--timeout", type=int, default=900)
    repair.add_argument("--out", type=Path)
    repair.add_argument("--proposal-out", type=Path)
    repair.add_argument("--debug", action="store_true")
    soak = actions.add_parser("soak", help="Supervise a timed transaction and recovery test")
    soak.add_argument("--engine", choices=["duckdb", "postgres"], required=True)
    soak.add_argument(
        "--restart-server",
        action="store_true",
        help="Force immediate shutdown and restart of the private PostgreSQL instance at each injection",
    )
    soak.add_argument("--seconds", type=int, default=3600)
    soak.add_argument("--interval", type=int, default=2)
    soak.add_argument("--interrupt-every", type=int, default=5)
    soak.add_argument("--max-gap", type=int, default=60)
    soak.add_argument("--journal", type=Path, required=True)
    soak.add_argument("--out", type=Path, required=True)
    verify = actions.add_parser("verify-soak", help="Audit a completed soak against its journal")
    verify.add_argument("report", type=Path)
    verify.add_argument("--journal", type=Path, required=True)
    verify.add_argument("--require-server-restart", action="store_true")
    verify.add_argument("--min-seconds", type=int, default=1)
    verify.add_argument("--out", type=Path)
    regress = actions.add_parser(
        "regressions", help="Review correctness and timing history offline"
    )
    regress.add_argument("history", type=Path)
    regress.add_argument("--html", type=Path)
    regress.add_argument("--out", type=Path)
    ci = actions.add_parser("ci", help="Check coverage and execute affected incremental cases")
    ci.add_argument("manifest", type=Path)
    ci.add_argument("--project", type=Path, required=True)
    ci.add_argument("--cases-dir", type=Path, required=True)
    ci.add_argument("--changed", nargs="+", default=[])
    ci.add_argument("--base", type=Path)
    ci.add_argument("--git-base")
    ci.add_argument("--engine", choices=["duckdb", "both"], default="duckdb")
    ci.add_argument("--pg-major", type=int, choices=[16, 17, 18])
    ci.add_argument("--debug", action="store_true", help="Show private worker diagnostics")
    ci.add_argument("--timeout", type=int, default=900)
    ci.add_argument("--results-dir", type=Path)
    ci.add_argument("--out", type=Path)
    diagnosis = actions.add_parser(
        "diagnose", help="Locate the first failing checkpoint in a matrix"
    )
    diagnosis.add_argument("report", type=Path)
    diagnosis.add_argument("--out", type=Path)
    impact = actions.add_parser("impact", help="Select affected models from a dbt manifest")
    impact.add_argument("manifest", type=Path)
    impact.add_argument("--changed", nargs="+", default=[])
    impact.add_argument("--base", type=Path)
    impact.add_argument("--cases-dir", type=Path)
    impact.add_argument("--require-coverage", action="store_true")
    impact.add_argument("--out", type=Path)
    trend = actions.add_parser(
        "trend", help="Check a stable run against recent compatible SQLite measurements"
    )
    trend.add_argument("report", type=Path)
    trend.add_argument("--history", type=Path, required=True)
    trend.add_argument("--window", type=int, default=15)
    trend.add_argument("--minimum", type=int, default=3)
    trend.add_argument("--percent", type=int, default=20)
    trend.add_argument("--floor-ms", type=int, default=250)
    trend.add_argument("--project-label")
    trend.add_argument("--out", type=Path)
    gate = actions.add_parser("gate", help="Enforce a merge policy on a completed matrix report")
    gate.add_argument("report", type=Path)
    for flag in ("policy", "baseline", "comment", "out"):
        gate.add_argument("--" + flag, type=Path)
    scan = actions.add_parser(
        "compat", help="Analyze SQL portability and generate a staged PostgreSQL plan"
    )
    scan.add_argument("model")
    scan.add_argument("--project", type=Path, required=True)
    scan.add_argument("--promote-division", action="store_true")
    scan.add_argument("--out", type=Path)
    hist = actions.add_parser("history", help="Store and compare local run summaries")
    hist.add_argument("database", type=Path)
    hist.add_argument("--add", nargs="+", type=Path, default=[])
    hist.add_argument("--project-label")
    hist.add_argument("--run-label")
    hist.add_argument("--portfolio", action="store_true")
    hist.add_argument("--out", type=Path)
    matrix = actions.add_parser("matrix", help="Run local DuckDB and PostgreSQL scenarios")
    matrix.add_argument("case", type=Path)
    matrix.add_argument("--project", type=Path)
    matrix.add_argument("--port-plan", type=Path)
    matrix.add_argument("--proposal", type=Path)
    matrix.add_argument(
        "--postgres-project",
        type=Path,
        help="Reviewed alternative dbt project for the PostgreSQL leg",
    )
    sql = actions.add_parser(
        "suggest", help="Create a source-bound candidate without editing project files"
    )
    sql.add_argument("report", type=Path)
    sql.add_argument("--project", type=Path, required=True)
    sql.add_argument("--cursor")
    sql.add_argument("--case", type=Path)
    sql.add_argument("--derive-from")
    sql.add_argument("--out", type=Path)
    matrix.add_argument("--engine", choices=["both", "postgres", "duckdb"], default="both")
    matrix.add_argument("--jobs", type=int, default=2)
    matrix.add_argument("--timeout", type=int, default=900)
    matrix.add_argument("--budget", type=int)
    matrix.add_argument("--seed", type=int)
    matrix.add_argument("--out", type=Path)
    matrix.add_argument("--history", type=Path)
    matrix.add_argument("--reuse-prefixes", action="store_true")
    matrix.add_argument(
        "--stream", action="store_true", help="Compare sorted snapshots with bounded client buffers"
    )
    matrix.add_argument("--chunk-rows", type=int, default=8192)
    matrix.add_argument("--pg-major", type=int, choices=[16, 17, 18])
    matrix.add_argument("--profile-run", action="store_true")
    matrix.add_argument(
        "--explain",
        action="store_true",
        help="Compare compiled DuckDB branches and diagnose differences",
    )
    matrix.add_argument("--debug", action="store_true")


def dispatch(args):
    try:
        require(not args.out or not args.out.exists(), "Use a new output path.")
        if args.command == "history":
            from .history import export

            return export(args)
        if getattr(args, "history", None) and args.out:
            require(
                args.history.resolve() != args.out.resolve(),
                "Use separate history and output paths.",
            )
        from .matrix import evaluate

        if args.command == "qualify":
            from .qualification import run

            result = run(args)
        elif args.command == "review":
            from .review import run

            result = run(args)
        elif args.command == "repair":
            from .repair import run

            result = run(args)
        elif args.command in ("soak", "verify-soak"):
            from .soak import run

            result = run(args)
        elif args.command == "regressions":
            from .regressions import run

            result = run(args)
        elif args.command == "ci":
            from .selective import run

            result = run(args)
        elif args.command == "diagnose":
            from .causes import diagnose
            from .gate import load

            result = diagnose(load(args.report))
        elif args.command == "impact":
            from .impact import run

            result = run(args)
        elif args.command == "trend":
            from .trend import run

            result = run(args)
        elif args.command == "gate":
            from .gate import run

            result = run(args)
        elif args.command == "compat":
            from .dialect import scan

            result = scan(args)
        elif args.command == "suggest":
            from .suggest import suggest

            result = suggest(args)
        else:
            result = evaluate(args)
        if args.command == "matrix" and getattr(args, "history", None):
            from .history import append

            append(args.history, result)
        content = json.dumps(result, indent=2, allow_nan=False)
        if args.out:
            with args.out.open("x", encoding="utf-8") as f:
                f.write(content + "\n")
        print(content)
        if "decision" in result:
            return int(result["decision"] != "pass")
        return 0 if result.get("verdict", "stable") == "stable" else 1
    except Exception as exc:
        if getattr(args, "debug", False):
            import traceback

            traceback.print_exc(file=sys.stderr)
        reason = (
            str(exc) if isinstance(exc, Invalid) else "Could not complete the requested operation."
        )
        print(json.dumps({"verdict": "inconclusive", "reason": reason}))
        return 2
