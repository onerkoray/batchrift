"""Execute independent dbt scenarios, then compare every common output."""

import json
import os
import subprocess
import sys
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
from itertools import zip_longest
from pathlib import Path
from tempfile import TemporaryDirectory

from . import __version__
from .case import load_case, require
from .cluster import cluster
from .project import stage
from .snapshots import distribute
from .stream import identical, unmatched


def tasks_for(cfg):
    n = len(cfg["steps"])
    ends = sorted({n} | {k for p in cfg["plans"] for k in p})
    refs = [dict(id=f"refresh-{k}", refresh=True, ends=[k]) for k in ends]
    return refs + [
        dict(id=f"plan-{i}", refresh=False, ends=[*p, n], cuts=p)
        for i, p in enumerate(cfg["plans"])
    ]


def diff(left, right):
    same = left["columns"] == right["columns"]
    if "file" in left:
        na, nb = left["count"], right["count"]
        la, lb = unmatched(left, right) if same else (None, None)
    else:
        a, b = Counter(left["rows"]), Counter(right["rows"])
        na, nb = a.total(), b.total()
        la, lb = ((a - b).total(), (b - a).total()) if same else (None, None)
    return {
        "equal": same and la == lb == 0,
        "schema_equal": same,
        **(
            {}
            if same
            else {
                "schema_changes": [
                    dict(position=i, left=a, right=b)
                    for i, (a, b) in enumerate(zip_longest(left["columns"], right["columns"]), 1)
                    if a != b
                ]
            }
        ),
        "left_rows": na,
        "right_rows": nb,
        "left_only": la,
        "right_only": lb,
    }


def shard(engine, tasks, cfg, project, timeout, debug):
    with TemporaryDirectory(prefix="batchrift-matrix-") as directory:
        root = Path(directory)
        name, fingerprint, packages = stage(project, root / "project", cfg.get("package_pins"))
        if "proposal" in cfg:
            from .suggest import apply_candidate

            apply_candidate(root / "project", cfg, fingerprint, cfg["proposal"])
        if engine == "postgres" and "port" in cfg:
            from .dialect import apply

            fingerprint = apply(root / "project", fingerprint, cfg["model"], cfg["port"])
        context = (
            cluster(2 * len(tasks), cfg.get("cache", False))
            if engine == "postgres"
            else nullcontext({})
        )
        with context as info:
            job = {
                "cfg": cfg,
                "engine": engine,
                "tasks": tasks,
                "connection": info,
                "uid": f"model.{name}.{cfg['model']}",
            }
            (root / "work.json").write_text(json.dumps(job))
            env = {
                k: v
                for k, v in os.environ.items()
                if k in {"PATH", "LANG", "LC_ALL", "LD_LIBRARY_PATH", "SYSTEMROOT", "WINDIR"}
            }
            env.update(
                {
                    "HOME": directory,
                    "TMPDIR": directory,
                    "DBT_SEND_ANONYMOUS_USAGE_STATS": "false",
                    "DBT_USE_COLORS": "false",
                    "PYTHONPATH": str(Path(__file__).resolve().parents[1]),
                    "DBT_LOG_PATH": str(root / "logs"),
                    "TZ": "UTC",
                }
            )
            stream = sys.stderr if debug else subprocess.DEVNULL
            proc = subprocess.run(
                [sys.executable, "-m", "batchrift.portable"],
                env=env,
                cwd=root,
                timeout=timeout,
                stdin=subprocess.DEVNULL,
                stdout=stream,
                stderr=stream,
            )
            require(
                proc.returncode == 0,
                "Adapter failed or was not repeatable. Use --debug only in a private terminal.",
            )
        data = json.loads((root / "observations.json").read_text())
        return engine, fingerprint, packages, data


def assess(tasks, results):
    engines = {}
    comparisons = []
    for engine, points in results.items():
        mismatches = []
        for task in tasks:
            if task["refresh"]:
                continue
            for k, p in zip(task["ends"], points[task["id"]], strict=True):
                d = diff(points[f"refresh-{k}"][0], p)
                if not d["equal"]:
                    mismatches.append(dict(plan=task["id"], through=k, diff=d))
        differences = []
        plans = {tuple(t["cuts"]): t["id"] for t in tasks if not t["refresh"]}
        for cuts, identity in plans.items():
            if not cuts:
                continue
            if not identical(points[plans[()]][-1], points[identity][-1]):
                differences.append(
                    dict(left=plans[()], right=identity, through=tasks[-1]["ends"][-1])
                )
            for i, cut in enumerate(cuts):
                other = cuts[:i] + cuts[i + 1 :]
                if other in plans:
                    for j, end in enumerate(cuts):
                        if end > cut and not identical(
                            points[plans[other]][j - 1], points[identity][j]
                        ):
                            differences.append(dict(left=plans[other], right=identity, through=end))
        engines[engine] = {
            "verdict": "sensitive" if differences else "mismatch" if mismatches else "stable",
            "refresh_mismatches": mismatches,
            "schedule_differences": differences,
        }
    if len(results) == 2:
        for t in tasks:
            for k, left, right in zip(
                t["ends"], results["duckdb"][t["id"]], results["postgres"][t["id"]], strict=True
            ):
                comparisons.append({"task": t["id"], "through": k, **diff(left, right)})
    status = (
        "different"
        if any(not r["equal"] for r in comparisons)
        else "equal"
        if comparisons
        else "not_requested"
    )
    verdict = (
        "different"
        if status == "different"
        else "sensitive"
        if any(e["verdict"] == "sensitive" for e in engines.values())
        else "mismatch"
        if any(e["verdict"] == "mismatch" for e in engines.values())
        else "stable"
    )
    return dict(engines=engines, parity=status, comparisons=comparisons, verdict=verdict)


def evaluate(args):
    with (
        TemporaryDirectory(prefix="batchrift-stream-")
        if args.stream
        else nullcontext(None) as folder
    ):
        return execute(args, folder)


def execute(args, folder, *, references=None):
    started = time.monotonic()
    cfg, project = load_case(
        args.case, args.project, args.budget, args.seed, feed_dir=folder, allow_files=bool(folder)
    )
    require(1 <= args.jobs <= 4 and args.timeout > 0, "Use 1 to 4 workers and a positive timeout.")
    require(
        not args.postgres_project or (args.engine == "both" and not args.proposal),
        "Use --postgres-project only for a paired run without proposals.",
    )
    require(
        1 <= args.chunk_rows <= 65536 and (args.stream or args.chunk_rows == 8192),
        "Choose a stream batch of 1 to 65536 rows.",
    )
    require(
        not args.pg_major or args.engine != "duckdb", "PostgreSQL version requested for DuckDB."
    )
    if args.pg_major:
        import shutil

        init = shutil.which("initdb")
        require(init, "PostgreSQL binaries unavailable.")
        server = Path(init).resolve().with_name("postgres")
        desc = subprocess.check_output([str(server), "--version"], text=True, timeout=10)
        require(
            desc.split()[-1].split(".")[0] == str(args.pg_major)
            or ("PostgreSQL) " + str(args.pg_major) + ".") in desc,
            "Wrong PostgreSQL server major.",
        )
    if folder:
        cfg.update(stream_dir=folder, chunk_rows=args.chunk_rows)
    if args.port_plan:
        from .dialect import load_plan

        require(
            not args.postgres_project and not args.proposal and args.engine == "both",
            "A port plan requires a paired run on one original project without proposals.",
        )
        cfg["port"] = load_plan(args.port_plan)
    if args.proposal:
        from .suggest import load

        cfg["proposal"] = load(args.proposal)
    tasks = tasks_for(cfg)
    engines = ["duckdb", "postgres"] if args.engine == "both" else [args.engine]
    workers = min(len(tasks), max(1, args.jobs // len(engines)))
    samples = []
    cfg["explain"] = getattr(args, "explain", False)
    cfg["cache"] = args.reuse_prefixes
    shards = [(e, group) for group in distribute(tasks, workers, cfg["cache"]) for e in engines]
    counters = {e: dict(calls=0, hits=0, skipped=0, snapshots=0) for e in engines}
    points = {e: {} for e in engines}
    versions = {}
    project_hashes = {}
    inventories = {}
    with ThreadPoolExecutor(max_workers=args.jobs) as pool:
        futures = [
            pool.submit(
                shard,
                e,
                part,
                cfg,
                args.postgres_project.resolve()
                if args.postgres_project and e == "postgres"
                else project,
                args.timeout,
                args.debug,
            )
            for e, part in shards
        ]
        for future in futures:
            engine, digest, packages, data = future.result()
            samples.extend(data.get("samples", []))
            require(
                project_hashes.get(engine, digest) == digest, "Project changed during execution."
            )
            for key in counters[engine]:
                counters[engine][key] += data[key]
            project_hashes[engine] = digest
            inventories[engine] = packages
            if engine == "postgres" and args.pg_major:
                require(
                    int(data["database"]) // 10000 == args.pg_major,
                    "Unexpected running PostgreSQL major.",
                )
            versions[engine] = dict(adapter=data["adapter"], database=data["database"])
            for part in data["results"]:
                points[engine][part["id"]] = part["points"]
    require(all(set(p) == {t["id"] for t in tasks} for p in points.values()), "Missing task.")
    if args.port_plan:
        require(
            project_hashes["duckdb"] == cfg["port"]["project_sha256"],
            "Project changed across adapters.",
        )
    elif not args.postgres_project:
        require(len(set(project_hashes.values())) == 1, "Project changed across adapters.")
    budget = 2 * sum(len(t["ends"]) for t in tasks)
    require(
        all(v["calls"] + v["skipped"] == budget for v in counters.values()),
        "Incomplete scenario execution.",
    )
    if references is not None:
        references.extend(points["duckdb"][t["id"]][0] for t in tasks if t["refresh"])
    outcome = assess(tasks, points)
    metrics = {}
    if samples:
        from .causes import changes

        metrics["sql_change"] = changes(samples)
    if folder:
        feeds = [
            value for step in cfg["steps"] for value in step.values() if isinstance(value, dict)
        ]
        if feeds:
            metrics["checkpoints"] = [
                dict(engine=engine, task=t["id"], through=k, rows=p["count"])
                for engine, group in points.items()
                for t in tasks
                for k, p in zip(t["ends"], group[t["id"]], strict=True)
            ]
            metrics["inputs"] = [{k: v for k, v in x.items() if k != "path"} for x in feeds]
        observed = [p for result in points.values() for task in result.values() for p in task]
        metrics["stream"] = dict(
            chunk_rows=args.chunk_rows,
            encodings=sorted({p["encoding"] for p in observed}),
            observed_rows=sum(p["count"] for p in observed),
        )
    if cfg["cache"] or args.profile_run:
        metrics["performance"] = dict(
            independent_runs=budget * len(engines),
            reuse=cfg["cache"],
            engines=counters,
            elapsed_ms=max(1, round((time.monotonic() - started) * 1000)),
        )
    report = dict(
        format="batchrift.matrix/1",
        version=__version__,
        case_sha256=cfg["digest"],
        project_sha256=project_hashes[engines[0]],
        **(
            {
                "postgres_project_sha256": project_hashes["postgres"],
                "postgres_packages": inventories["postgres"],
            }
            if args.postgres_project or args.port_plan
            else {}
        ),
        model=cfg["model"],
        **({"candidate": cfg["proposal"]["candidate_sql_sha256"]} if "proposal" in cfg else {}),
        packages=inventories[engines[0]],
        versions=versions,
        workers=min(args.jobs, len(shards)),
        repeats=2,
        dbt_runs=sum(v["calls"] for v in counters.values()),
        **metrics,
        tasks=tasks,
        **outcome,
    )
    if cfg["explain"]:
        from .causes import diagnose

        report["diagnosis"] = diagnose(report)
    return report
