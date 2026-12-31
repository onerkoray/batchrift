"""Exhaustive batch boundary experiment for a two-bin dbt model."""
import argparse
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from importlib.metadata import version

BASE = Path(__file__).resolve().parent
MODES = {"latest": ("seq", ">"), "strict": ("tick", ">"), "inclusive": ("tick", ">="), "sequence": ("seq", ">")}


def validate(events):
    if type(events) is not list or not 1 <= len(events) <= 5:
        raise ValueError("expected 1 to 5 events")
    for i, row in enumerate(events, 1):
        if type(row) is not dict or set(row) != {"seq", "tick", "delta_a"}:
            raise ValueError("each event needs seq, tick and delta_a")
        if not all(type(v) is int and abs(v) <= 10**9 for v in row.values()):
            raise ValueError("use integers of magnitude at most 1 billion")
        if row["seq"] != i or row["tick"] < 0:
            raise ValueError("seq must start at 1 with no gaps, tick must be nonnegative")


def plans(n):
    return [tuple(i for i in range(1, n) if mask & (1 << (i - 1)))
            for mask in range(1 << (n - 1))]


def expected(events):
    change = sum(e["delta_a"] for e in events)
    return {"A": 100 + change, "B": 100 - change}


def describe(trials):
    by_plan = {tuple(t["cuts"]): t["steps"][-1]["stock"] for t in trials}
    baseline = by_plan[()]
    edges = []
    for cuts, stock in by_plan.items():
        for cut in cuts:
            neighbor = tuple(c for c in cuts if c != cut)
            if by_plan[neighbor] != stock:
                edges.append({"after_event": cut, "without": list(neighbor), "with": list(cuts)})
    return {
        "final_differences_vs_unsplit": sum(s != baseline for s in by_plan.values()),
        "plans_with_any_error": sum(any(not s["matches"] for s in t["steps"]) for t in trials),
        "changed_edges": edges,
        "trials": trials,
    }


def experiment(events, modes):
    validate(events)
    os.environ["DBT_SEND_ANONYMOUS_USAGE_STATS"] = "false"
    os.environ["DBT_USE_COLORS"] = "false"
    import duckdb
    from dbt.cli.main import dbtRunner
    schedules = plans(len(events))
    trials = {name: [] for name in modes}
    template = (BASE / "models/stock.sql").read_text(encoding="utf8")
    initial = Path.cwd()
    with TemporaryDirectory(prefix="batchrift-") as tmp:
        os.chdir(tmp)
        try:
            Path("models").mkdir()
            Path("dbt_project.yml").write_text("name: batchrift\nversion: '1.0'\nprofile: batchrift\n")
            Path("profiles.yml").write_text(
                "batchrift:\n  target: local\n  outputs:\n    local:\n"
                "      type: duckdb\n      path: lab.duckdb\n      threads: 1\n")
            for name in modes:
                col, op = MODES[name]
                sql = template.replace("__CURSOR__", col).replace("__OP__", op)
                # A deliberately incorrect optimization for a stream of deltas.
                rank = "qualify row_number() over (order by seq desc) = 1" if name == "latest" else ""
                sql = sql.replace("__RANK__", rank)
                Path(f"models/stock_{name}.sql").write_text(sql, encoding="utf8")
            runner = dbtRunner()
            for cuts in schedules:
                with duckdb.connect("lab.duckdb") as con:
                    for name in modes:
                        con.execute(f"drop table if exists stock_{name}")
                    con.execute("create or replace table transfers(seq bigint, tick bigint, delta_a bigint)")
                checkpoints = {name: [] for name in modes}
                start = 0
                for end in (*cuts, len(events)):
                    with duckdb.connect("lab.duckdb") as con:
                        con.executemany("insert into transfers values (?, ?, ?)",
                                        [(r["seq"],r["tick"],r["delta_a"]) for r in events[start:end]])
                    result = runner.invoke(["run", "--profiles-dir", ".", "--quiet"])
                    if not result.success:
                        raise RuntimeError(f"dbt failed: {result.exception or 'see diagnostics'}")
                    with duckdb.connect("lab.duckdb") as con:
                        for name in modes:
                            rows = con.execute(f"select bin, units from stock_{name} order by bin").fetchall()
                            if [k for k, _ in rows] != ["A", "B"] or any(type(v) is not int for _,v in rows):
                                raise RuntimeError("unexpected model output")
                            stock = dict(rows)
                            checkpoints[name].append({"through": end, "stock": stock,
                                                       "matches": stock == expected(events[:end])})
                    start = end
                for name in modes:
                    trials[name].append({"cuts": list(cuts), "steps": checkpoints[name]})
        finally:
            os.chdir(initial)
    return {"format": "batchrift.lab/1", "versions": {k: version(k) for k in
            ("dbt-core","dbt-duckdb","duckdb")}, "events": events, "expected": expected(events),
            "schedules": len(schedules), "dbt_runs": sum(1+len(p) for p in schedules),
            "modes": {k: describe(v) for k,v in trials.items()}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--events", type=Path, default=BASE / "examples/transfers.json")
    parser.add_argument("--mode", choices=[*MODES, "all"], default="all")
    parser.add_argument("--out", type=Path, help="create a new JSON report, including synthetic inputs")
    args = parser.parse_args()
    try:
        events = json.loads(args.events.read_text(encoding="utf8"))
        report = experiment(events, list(MODES) if args.mode == "all" else [args.mode])
        if args.out:
            with args.out.open("x", encoding="utf8") as f:
                json.dump(report, f, indent=2)
                f.write("\n")
        for name, r in report["modes"].items():
            print(f"{name:10} {r['plans_with_any_error']}/{report['schedules']} schedules fail"
                  f" | {len(r['changed_edges'])} single-cut changes affect final stock")
        return int(any(r["plans_with_any_error"] for r in report["modes"].values()))
    except Exception as exc:
        print(f"Experiment incomplete: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
