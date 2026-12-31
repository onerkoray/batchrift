"""Command line and isolated worker lifecycle."""

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from . import __version__, github
from .case import Invalid, load_case, require
from .prefix import configure
from .project import stage


def run(cfg, source, root, timeout, debug):
    env = {
        k: v
        for k, v in os.environ.items()
        if k.upper()
        in {
            "PATH",
            "SYSTEMROOT",
            "WINDIR",
            "COMSPEC",
            "PATHEXT",
            "LANG",
            "LC_ALL",
            "TZ",
            "LD_LIBRARY_PATH",
        }
    }
    env.update(
        {
            "HOME": str(root),
            "USERPROFILE": str(root),
            "TMPDIR": str(root),
            "TEMP": str(root),
            "TMP": str(root),
            "DBT_SEND_ANONYMOUS_USAGE_STATS": "false",
            "DBT_USE_COLORS": "false",
            "PYTHONUTF8": "1",
            "DBT_LOG_PATH": str(root / "logs"),
            "DBT_WRITE_JSON": "true",
            "PYTHONPATH": str(Path(__file__).resolve().parents[1]),
        }
    )
    (root / "case.json").write_text(json.dumps(cfg), encoding="utf-8")
    stream = sys.stderr if debug else subprocess.DEVNULL
    proc = subprocess.run(
        [sys.executable, "-m", "batchrift.worker", str(source)],
        cwd=root,
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=stream,
        stderr=stream,
        timeout=timeout,
        check=False,
    )
    require(
        proc.returncode == 0 and (root / "result.json").is_file(),
        "Worker failed. Check types and project dependencies or use --debug.",
    )
    return json.loads((root / "result.json").read_text(encoding="utf-8"))


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="batchrift", description="Test dbt model sensitivity to batch boundaries."
    )
    parser.add_argument("--version", action="version", version=f"BatchRift {__version__}")
    actions = parser.add_subparsers(dest="command", required=True)
    from . import commands

    commands.register(actions)
    for cmd, help_text in (
        ("generate", "Write an independent unittest from a check report"),
        ("report", "Render an offline HTML report"),
    ):
        sub = actions.add_parser(cmd, help=help_text)
        sub.add_argument("inputs", nargs=1 if cmd == "generate" else "+", type=Path)
        sub.add_argument("--out", type=Path, required=True)
    sql = actions.add_parser(
        "sql-diff", help="Compare two compiled SELECT statements without executing them"
    )
    sql.add_argument("before", type=Path)
    sql.add_argument("after", type=Path)
    for cmd in ["check", "validate", "plan"]:
        p = actions.add_parser(cmd)
        p.add_argument("case", type=Path)
        p.add_argument("--project", type=Path, help="override the local dbt project root")
        p.add_argument("--json", action="store_true", help="print machine-readable output")
        p.add_argument(
            "--budget", type=int, help="maximum smart schedules, including the unsplit plan"
        )
        p.add_argument("--seed", type=int, help="tie-breaking seed for smart planning")
        p.add_argument(
            "--reuse-prefixes",
            action="store_true",
            help="Fork identical DuckDB histories within each independent repeat",
        )
        if cmd == "check":
            p.add_argument(
                "--dag",
                action="store_true",
                help="Compare all materialized models in the selected graph",
            )
            p.add_argument(
                "--github",
                action="store_true",
                help="Publish a GitHub Actions job summary and annotation",
            )
            p.add_argument(
                "--shrink", type=Path, help="export a verified case containing raw input values"
            )
            p.add_argument(
                "--shrink-rows", action="store_true", help="allow deletions within atomic steps"
            )
            p.add_argument("--max-probes", type=int, help="candidate evaluation limit, default 8")
            p.add_argument("--out", type=Path, help="create a new report file")
            p.add_argument("--timeout", type=int, default=600, help="worker timeout in seconds")
            p.add_argument(
                "--debug",
                action="store_true",
                help="show raw diagnostics on stderr, may expose data",
            )
    args = parser.parse_args(argv)
    if args.command in (
        "matrix",
        "suggest",
        "history",
        "compat",
        "gate",
        "trend",
        "impact",
        "diagnose",
        "ci",
        "regressions",
        "review",
        "repair",
        "soak",
        "verify-soak",
        "qualify",
    ):
        return commands.dispatch(args)
    if args.command in ("generate", "report"):
        from .export import generate, read, render

        try:
            data = [read(path) for path in args.inputs]
            value = generate(data[0]) if args.command == "generate" else render(data)
            with args.out.open("x", encoding="utf-8") as f:
                f.write(value)
            print(
                "Created regression test."
                if args.command == "generate"
                else "Created offline report."
            )
            return 0
        except Exception:
            print("Use complete v4 reports and a new output path.", file=sys.stderr)
            return 2
    if args.command == "sql-diff":
        try:
            import duckdb

            from .analysis import delta, structure

            with duckdb.connect(":memory:", config={"threads": 1}) as con:
                left, right = (
                    structure(con, p.read_text(encoding="utf-8")) for p in [args.before, args.after]
                )
            print(json.dumps({"format": "batchrift.sql/1", **delta(left, right)}))
            return 0
        except Exception:
            print(
                json.dumps(
                    {
                        "verdict": "inconclusive",
                        "reason": "Expected two readable compiled DuckDB queries.",
                    }
                )
            )
            return 2
    summary_path = None
    try:
        if getattr(args, "github", False):
            summary_path = github.destination(args)
        cfg, source = load_case(args.case, args.project, args.budget, args.seed)
        configure(cfg, args.reuse_prefixes)
        with TemporaryDirectory(prefix="batchrift-") as directory:
            root = Path(directory).resolve()
            if args.command in ("validate", "plan"):
                _, _, packages = stage(source, root / "preview", cfg.get("package_pins"))
                report = {
                    "verdict": "valid",
                    "model": cfg["model"],
                    "plans": len(cfg["plans"]),
                    "packages": packages,
                }
                if args.command == "plan":
                    report.update(planning=cfg["planning"], schedules=cfg["plans"])
            else:
                cfg["dag"] = args.dag
                require(args.timeout > 0, "Timeout must be positive.")
                require(not args.out or not args.out.exists(), "Output already exists.")
                if args.shrink:
                    limit = 8 if args.max_probes is None else args.max_probes
                    require(1 <= limit <= 100, "Use 1 to 100 reduction probes.")
                    require(
                        not args.shrink.exists()
                        and not args.shrink.is_symlink()
                        and (not args.out or args.shrink.resolve() != args.out.resolve()),
                        "Use a distinct new path for the reduced case.",
                    )
                    cfg["reduction"] = {"limit": limit, "rows": args.shrink_rows}
                else:
                    require(
                        not args.shrink_rows and args.max_probes is None,
                        "Reduction options require --shrink.",
                    )
                report = run(cfg, source, root, args.timeout, args.debug)
                if report.get("reduction", {}).get("status") == "verified":
                    content = (root / "reduced.json").read_text(encoding="utf-8")
                    with open(
                        args.shrink, "x", encoding="utf-8", opener=lambda p, f: os.open(p, f, 0o600)
                    ) as dest:
                        dest.write(content)
        if getattr(args, "out", None):
            with args.out.open("x", encoding="utf-8") as out:
                json.dump(report, out, indent=2, allow_nan=False)
                out.write("\n")
    except Invalid as exc:
        report = {"verdict": "inconclusive", "reason": str(exc)}
    except subprocess.TimeoutExpired:
        report = {"verdict": "inconclusive", "reason": "Worker timed out."}
    except Exception:
        if getattr(args, "debug", False):
            import traceback

            traceback.print_exc()
        report = {
            "verdict": "inconclusive",
            "reason": "Could not process the case, project or report.",
        }
    if summary_path:
        try:
            github.publish(summary_path, report)
        except OSError:
            print("Could not write the GitHub Actions summary.", file=sys.stderr)
            return 2
    verdict = report["verdict"]
    if args.json or args.command == "plan":
        print(json.dumps(report, allow_nan=False))
    elif verdict == "inconclusive":
        print("Inconclusive:", report["reason"], file=sys.stderr)
    elif verdict == "valid":
        print(f"{report['model']} | valid structure | {report['plans']} schedules")
    else:
        s = report["summary"]
        print(
            f"{report['model']} | {verdict} | {s['tested_plans']}/{s['possible_plans']} plans | "
            f"{s['plans_differing_from_refresh']} differ from refresh | "
            f"{s['changed_pairs']}/{s['neighbor_pairs']} changed pairs"
        )
        if report.get("dag"):
            dag = report["dag"]
            print(
                f"DAG | {len(dag['nodes'])} models | {dag['different_comparisons']} differing comparisons"
            )
            if dag["first_difference"]:
                event = dag["first_difference"]
                print(
                    f"First observed through step {event['through']} | {', '.join(event['first'])}"
                )
        diag = report["diagnosis"]
        if "pattern" in diag:
            print(f"{diag['status'].capitalize()} | {diag['pattern']} | {diag['next_check']}")
        if "reduction" in report:
            reduction = report["reduction"]
            if reduction["status"] == "verified":
                print(
                    f"Verified reduced case: {reduction['reduced']['steps']} steps, "
                    f"{reduction['reduced']['rows']} rows. Export includes raw values."
                )
            else:
                print("No differing row pair to reduce.")
        for edge in report["edges"]:
            for check in edge["comparisons"]:
                if not check["diff"]["equal"]:
                    print(
                        f"Cut after step {edge['after_step']}: {edge['without']} vs {edge['with']} "
                        f"through step {check['through']}"
                    )
                    break
    return {"valid": 0, "stable": 0, "sensitive": 1, "mismatch": 1, "inconclusive": 2}[verdict]
