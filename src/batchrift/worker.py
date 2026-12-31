"""One serial dbt runner per disposable worker process."""

import csv
import json
import os
import sys
from importlib.metadata import version
from itertools import count
from pathlib import Path
from uuid import uuid4

import duckdb
import yaml

from . import __version__
from .analysis import Compiled, diagnose
from .case import Invalid, quote, require, table
from .compare import compare, minus, schema, snapshot
from .graph import Graph
from .prefix import Prefixes
from .project import stage
from .reduce import shrink


def prepare(con, cfg):
    for name, spec in cfg["relations"].items():
        con.execute(f"create schema if not exists {quote(name.split('.')[0])}")
        body = ",".join(f"{quote(k)} {v}" for k, v in spec["columns"].items())
        con.execute(f"create table {table(name)} ({body})")


def bulk(con, name, rows):
    """Load text through a private CSV. Keep empty fields distinct from NULL."""
    marker = uuid4().hex
    require(all(v != marker for row in rows for v in row), "Unexpected NULL marker collision.")
    path = Path(f"input_{uuid4().hex}.csv")
    cols = ",".join(f"'c{i}':'VARCHAR'" for i in range(len(rows[0])))
    try:
        with path.open("x", encoding="utf-8", newline="") as f:
            writer = csv.writer(f, quoting=csv.QUOTE_ALL, lineterminator="\n")
            writer.writerows([marker if v is None else v for v in row] for row in rows)
        con.execute(
            f"insert into {table(name)} select * from read_csv(?,header=false,auto_detect=false,delim=',',quote=chr(34),escape=chr(34),parallel=false,nullstr=?,columns={{{cols}}})",
            [str(path), marker],
        )
    finally:
        path.unlink(missing_ok=True)


def apply(con, cfg, start, end):
    for step in cfg["steps"][start:end]:
        for name, rows in step.items():
            if cfg["relations"][name]["mode"] == "replace":
                con.execute(f"delete from {table(name)}")
            if rows:
                if len(rows) >= 128 and all(
                    isinstance(v, str) or v is None for row in rows for v in row
                ):
                    bulk(con, name, rows)
                    continue
                bind = ",".join("?" for _ in rows[0])
                con.executemany(f"insert into {table(name)} values ({bind})", rows)


def execute(cfg, source):
    from dbt.cli.main import dbtRunner

    root = Path.cwd()
    project = root / "project"
    package, project_digest, packages = stage(Path(source), project, cfg.get("package_pins"))
    profile = {
        "batchrift": {
            "target": "local",
            "outputs": {
                "local": {
                    "type": "duckdb",
                    "keep_open": False,
                    "path": "{{ env_var('BATCHRIFT_DB') }}",
                    "threads": 1,
                    "schema": "main",
                    "settings": {"TimeZone": "UTC", "threads": 1},
                }
            },
        }
    }
    (root / "profiles.yml").write_text(yaml.safe_dump(profile), encoding="utf-8")
    runner = dbtRunner()
    model = cfg["model"]
    uid = f"model.{package}.{model}"
    args = [
        "run",
        "--project-dir",
        str(project),
        "--profiles-dir",
        str(root),
        "--profile",
        "batchrift",
        "--target",
        "local",
        "--select",
        "+" + model,
        "--quiet",
        "--partial-parse",
        "--vars",
        json.dumps(cfg["vars"]),
    ]
    states = count()
    dbs = count()
    run_count = 0
    identity = {}
    compiled = Compiled()
    graph = Graph(uid) if cfg.get("dag") else None

    def fresh():
        folder = root / f"run{next(dbs)}"
        folder.mkdir()
        path = folder / "lab.duckdb"
        os.environ["BATCHRIFT_DB"] = path.as_posix()
        with duckdb.connect(str(path)) as con:
            prepare(con, cfg)
        return path

    def checkpoint(path, start, end, refresh=False):
        nonlocal run_count
        with duckdb.connect(str(path)) as con:
            apply(con, cfg, start, end)
            raw = {
                n: snapshot(con, table(n), f"state_{next(states)}.parquet")
                for n in cfg["relations"]
            }
        result = runner.invoke(args + (["--full-refresh"] if refresh else []))
        run_count += 1
        require(result.success, "dbt run failed. Review the project and fixtures or use --debug.")
        nodes = [
            r.node
            for r in result.result.results
            if r.node.unique_id == uid and str(r.status) == "success"
        ]
        require(len(nodes) == 1, "Expected one successful, unversioned local target model.")
        node = nodes[0]
        require(
            node.config.materialized == "incremental" and node.config.full_refresh is None,
            "Select an incremental model without a full_refresh override.",
        )
        require(
            not any(
                getattr(r.node.config, "full_refresh", None) is not None
                for r in result.result.results
            ),
            "A selected model overrides full_refresh.",
        )
        require(node.database == "lab", "Target resolved outside the local DuckDB catalog.")
        require(
            node.config.incremental_strategy
            in (None, "default", "append", "delete+insert", "merge"),
            "Unsupported incremental strategy.",
        )
        require(
            f"{node.schema}.{node.alias}".lower()
            not in {name.lower() for name in cfg["relations"]},
            "Target cannot also be a fixture table.",
        )
        observed = {
            "schema": node.schema,
            "alias": node.alias,
            "strategy": node.config.incremental_strategy or "adapter-default",
            "nodes": sorted(r.node.name for r in result.result.results),
        }
        if not identity:
            identity.update(observed)
        require(identity == observed, "Selected graph or output identity changed between runs.")
        target = f"{quote(node.schema)}.{quote(node.alias)}"
        with duckdb.connect(str(path)) as con:
            if "reduction_active" not in cfg:
                compiled.record(
                    con,
                    "refresh" if refresh else "initial" if not start else "incremental",
                    getattr(node, "compiled_code", None),
                )
            is_table = con.execute(
                "select count(*) from information_schema.tables "
                "where lower(table_schema)=lower(?) and lower(table_name)=lower(?) "
                "and table_type='BASE TABLE'",
                [node.schema, node.alias],
            ).fetchone()[0]
            require(is_table == 1, "Target is not a persistent local table.")
            for name, original in raw.items():
                actual = table(name)
                require(
                    original.schema == schema(con, actual)
                    and not minus(con, original.sql, actual)
                    and not minus(con, actual, original.sql),
                    "Model modified source data.",
                )
                (root / original.path).unlink()
            final = snapshot(
                con, target, f"state_{next(states)}.parquet", cfg["ignore"], cfg["key"]
            )
            if graph and "reduction_active" not in cfg:
                graph.capture(con, result.result.results, final, states)
            return final

    def replay(cuts, cache=None):
        path = fresh()
        points = cache.restore(cuts, path) if cache else {}
        start = max(points, default=0)
        for end in [*cuts[len(points) :], len(cfg["steps"])]:
            points[end] = checkpoint(path, start, end)
            if cache and end < len(cfg["steps"]):
                cache.save(tuple(points), path, points)
            start = end
        return points

    n = len(cfg["steps"])
    ends = sorted({k for cuts in cfg["plans"] for k in cuts} | {n})
    refs = {}
    trials = []
    all_states = {}
    edges = []
    with duckdb.connect(":memory:", config={"threads": 1}) as con:

        def diff(a, b):
            return compare(con, a, b, cfg["key"])

        def observe(a, b, kind, end, **history):
            out = diff(a, b)
            if graph:
                graph.evaluate(con, a, b, out, kind, end, **history)
            return out

        for end in ends:
            refs[end] = checkpoint(fresh(), 0, end, True)
            repeat = checkpoint(fresh(), 0, end, True)
            require(
                observe(refs[end], repeat, "repeat", end)["equal"], "Non-repeatable full refresh."
            )
        caches = [
            Prefixes(root / f"pass{i}", cfg["plans"]) if cfg["planning"]["reuse_prefixes"] else None
            for i in range(2)
        ]
        for cuts in cfg["plans"]:
            points = replay(cuts, caches[0])
            repeat = replay(cuts, caches[1])
            checks = []
            for end, state in points.items():
                require(
                    observe(state, repeat[end], "repeat", end)["equal"],
                    "Non-repeatable incremental result.",
                )
                checks.append(
                    {
                        "through": end,
                        "vs_refresh": observe(refs[end], state, "refresh", end, cuts=cuts),
                    }
                )
            trials.append({"cuts": cuts, "checkpoints": checks})
            all_states[tuple(cuts)] = points
        for cuts, points in all_states.items():
            for k in cuts:
                other = tuple(i for i in cuts if i != k)
                if other in all_states:
                    common = sorted(points.keys() & all_states[other].keys())
                    differences = [
                        {
                            "through": j,
                            "diff": observe(
                                all_states[other][j],
                                points[j],
                                "neighbor",
                                j,
                                without=list(other),
                                with_cut=list(cuts),
                                after_step=k,
                            ),
                        }
                        for j in common
                        if j > k
                    ]
                    edges.append(
                        {
                            "after_step": k,
                            "without": list(other),
                            "with": list(cuts),
                            "comparisons": differences,
                        }
                    )
        final_diffs = sum(not diff(all_states[()][n], p[n])["equal"] for p in all_states.values())
        if graph:
            for cuts, points in all_states.items():
                if len(cuts) > 1:
                    observe(all_states[()][n], points[n], "unsplit", n, cuts=list(cuts))
        search_runs = run_count
        require(
            search_runs == cfg["planning"]["estimated_dbt_runs"], "Unexpected dbt execution count."
        )
        cfg["reduction_active"] = True
        reduction = {}
        if "reduction" in cfg:

            def run_variant(candidate, reference=False):
                saved = cfg["steps"]
                try:
                    cfg["steps"] = candidate.steps
                    size = len(candidate.steps)
                    if reference:
                        return checkpoint(fresh(), 0, size, True)
                    return (replay(candidate.before)[size], replay(candidate.after)[size])
                finally:
                    cfg["steps"] = saved

            reduction, small = shrink(
                cfg, con, edges, all_states, refs, run_variant, lambda c: run_variant(c, True), diff
            )
            reduction["dbt_runs"] = run_count - search_runs
            if small is not None:
                (root / "reduced.json").write_text(
                    json.dumps(small, indent=2) + "\n", encoding="utf-8"
                )
    failures = sum(any(not s["vs_refresh"]["equal"] for s in t["checkpoints"]) for t in trials)
    changed = sum(any(not c["diff"]["equal"] for c in edge["comparisons"]) for edge in edges)
    sensitive = bool(changed or final_diffs)
    verdict = "sensitive" if sensitive else "mismatch" if failures else "stable"
    dag = graph.report() if graph else None
    effective = dag["verdict"] if dag else verdict
    sql = compiled.report()
    return {
        "format": "batchrift.check/4",
        "dag": dag,
        "target_verdict": verdict,
        "sql_diff": sql,
        "diagnosis": diagnose(sql, edges, trials, verdict, cfg["planning"]["signals"]),
        "packages": packages,
        "planning": cfg.get("planning", {}),
        **({"reduction": reduction} if reduction else {}),
        "version": __version__,
        "verdict": effective,
        "model": model,
        "case_sha256": cfg["digest"],
        "project_sha256": project_digest,
        "target": identity,
        "versions": {p: version(p) for p in ["dbt-core", "dbt-duckdb", "duckdb"]},
        "key": cfg["key"],
        "ignored": cfg["ignore"],
        "steps": n,
        "summary": {
            "tested_plans": len(trials),
            "possible_plans": 2 ** (n - 1),
            "plans_differing_from_refresh": failures,
            "final_differences_from_unsplit": final_diffs,
            "neighbor_pairs": len(edges),
            "changed_pairs": changed,
            "dbt_runs": search_runs,
            "repeat_count": 2,
            "full_refresh_prefixes": ends,
        },
        "trials": trials,
        "edges": edges,
    }


def main():
    cfg = json.loads(Path("case.json").read_text(encoding="utf-8"))
    try:
        report = execute(cfg, sys.argv[1])
    except Invalid as exc:
        report = {"verdict": "inconclusive", "reason": str(exc)}
    Path("result.json").write_text(json.dumps(report, allow_nan=False), encoding="utf-8")


if __name__ == "__main__":
    main()
