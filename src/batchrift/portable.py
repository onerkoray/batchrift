"""Exact portable SQL scalars and isolated dbt work units."""

import datetime as dt
import json
import math
import uuid
from contextlib import contextmanager
from decimal import Decimal
from importlib.metadata import version
from pathlib import Path

import yaml

from .case import Invalid, quote, require, table
from .snapshots import Snapshots
from .stream import identical, snapshot

PG_TYPES = {
    16: "BOOLEAN",
    20: "BIGINT",
    21: "SMALLINT",
    23: "INTEGER",
    25: "VARCHAR",
    1043: "VARCHAR",
    700: "FLOAT",
    701: "DOUBLE",
    1082: "DATE",
    1114: "TIMESTAMP",
    1184: "TIMESTAMPTZ",
    1700: "DECIMAL",
    2950: "UUID",
}
NAMES = set(PG_TYPES.values())


def family(code, pg):
    if pg:
        name = PG_TYPES.get(code)
    else:
        name = str(code).split("(")[0].replace("TIMESTAMP WITH TIME ZONE", "TIMESTAMPTZ")
    # A DuckDB integer SUM can widen to 128 bits. Retain its exact family
    # and route it through the arbitrary-precision row encoder.
    require(
        name in NAMES or (not pg and name in {"HUGEINT", "UHUGEINT"}),
        "Unsupported portable output type.",
    )
    return name


def scalar(v):
    if v is None or type(v) in {bool, str, int}:
        return v
    if isinstance(v, Decimal):
        require(v.is_finite(), "Nonfinite numeric value.")
        s = format(v, "f")
        return "0" if not v else s.rstrip("0").rstrip(".") if "." in s else s
    if isinstance(v, float):
        require(math.isfinite(v), "Nonfinite floating point value.")
        return v.hex() if v else "0"
    if isinstance(v, dt.datetime) and v.tzinfo:
        v = v.astimezone(dt.timezone.utc)
    if isinstance(v, dt.date):
        return v.isoformat()
    if isinstance(v, uuid.UUID):
        return str(v)
    raise Invalid("Unsupported portable value.")


def read(cur, relation, pg, ignore=(), keys=()):
    cur.execute(f"select * from {relation}")
    fields = [(c[0], family(c[1], pg)) for c in cur.description]
    names = [n.lower() for n, _ in fields]
    require(
        len(set(names)) == len(names) and all(k.lower() in names for k in [*ignore, *keys]),
        "Ambiguous or missing output field.",
    )
    positions = [names.index(k.lower()) for k in keys]
    keep = [i for i, n in enumerate(names) if n not in {v.lower() for v in ignore}]
    require(keep, "No observed columns.")
    seen = set()
    data = []
    for row in cur.fetchall():
        if keys:
            key = tuple(scalar(row[i]) for i in positions)
            require(None not in key and key not in seen, "Missing or duplicate key.")
            seen.add(key)
        data.append(
            json.dumps([scalar(row[i]) for i in keep], allow_nan=False, separators=(",", ":"))
        )
    return {"columns": [fields[i] for i in keep], "rows": sorted(data)}


@contextmanager
def connect(info, pg):
    if pg:
        import psycopg2

        db = psycopg2.connect(**info)
        try:
            with db, db.cursor() as cur:
                yield cur
        finally:
            db.close()
    else:
        import duckdb

        with duckdb.connect(info["path"]) as cur:
            yield cur


def inputs(cur, cfg, pg, start, end, create):
    for name, spec in cfg["relations"].items():
        if create:
            cur.execute(f"create schema if not exists {quote(name.split('.')[0])}")
            cols = []
            for col, typ in spec["columns"].items():
                require(typ.split("(")[0] in NAMES, "Unsupported portable input type.")
                if pg:
                    typ = {"DOUBLE": "double precision", "FLOAT": "real"}.get(typ, typ)
                cols.append(f"{quote(col)} {typ}")
            cur.execute(f"create table {table(name)} ({','.join(cols)})")
        for step in cfg["steps"][start:end]:
            if name not in step:
                continue
            if spec["mode"] == "replace":
                cur.execute(f"delete from {table(name)}")
            rows = step[name]
            if isinstance(rows, dict):
                from .feeds import insert

                insert(cur, pg, name, spec["columns"], rows)
            elif rows:
                bind = ",".join(["%s" if pg else "?"] * len(rows[0]))
                cur.executemany(f"insert into {table(name)} values ({bind})", rows)


def worker():
    from dbt.cli.main import dbtRunner

    job = json.loads(Path("work.json").read_text())
    cfg = job["cfg"]

    def observe(cur, relation, pg, ignore=(), keys=()):
        if cfg.get("stream_dir"):
            return snapshot(cur, relation, pg, cfg["stream_dir"], cfg["chunk_rows"], ignore, keys)
        return read(cur, relation, pg, ignore, keys)

    engine = job["engine"]
    pg = engine == "postgres"
    samples = []
    results = []
    runner = dbtRunner()
    cache = Snapshots(job)
    calls = 0
    serial = 0
    for task in job["tasks"]:
        previous = None
        for repeat in range(2):
            database = f"lab{serial}"
            serial += 1
            info = (
                dict(job["connection"], dbname=database)
                if pg
                else {
                    "path": str(Path.cwd() / (database + ".duckdb")),
                    "keep_open": False,
                    "settings": {"threads": 1, "TimeZone": "UTC"},
                }
            )
            profile = {"type": engine, "threads": 1, "schema": "main", **info}
            Path("profiles.yml").write_text(
                yaml.safe_dump({"batchrift": {"target": "local", "outputs": {"local": profile}}})
            )
            points = cache.begin(task, repeat, database)
            start = task["ends"][len(points) - 1] if points else 0
            for end in task["ends"][len(points) :]:
                with connect(info, pg) as cur:
                    inputs(cur, cfg, pg, start, end, start == 0)
                    raw = {n: observe(cur, table(n), pg) for n in cfg["relations"]}
                    if pg:
                        dbversion = str(cur.connection.server_version)
                    else:
                        dbversion = version("duckdb")
                args = [
                    "run",
                    "--project-dir",
                    "project",
                    "--profiles-dir",
                    ".",
                    "--profile",
                    "batchrift",
                    "--target",
                    "local",
                    "--select",
                    "+" + cfg["model"],
                    "--quiet",
                    "--vars",
                    json.dumps(cfg["vars"]),
                ]
                calls += 1
                output = runner.invoke(args + (["--full-refresh"] if task["refresh"] else []))
                require(output.success, "dbt execution failed.")
                nodes = [
                    r.node
                    for r in output.result.results
                    if r.node.unique_id == job["uid"] and str(r.status) == "success"
                ]
                require(
                    len(nodes) == 1
                    and nodes[0].config.materialized == "incremental"
                    and all(
                        getattr(r.node.config, "full_refresh", None) is None
                        for r in output.result.results
                    ),
                    "Invalid incremental graph.",
                )
                node = nodes[0]
                require(
                    node.database == database
                    and (node.schema + "." + node.alias).lower() not in {n.lower() for n in raw},
                    "Invalid local target.",
                )
                relation = f"{quote(node.schema)}.{quote(node.alias)}"
                with connect(info, pg) as cur:
                    if not pg and cfg.get("explain"):
                        from .analysis import structure

                        phase = (
                            "refresh"
                            if task["refresh"]
                            else "initial"
                            if start == 0
                            else "incremental"
                        )
                        try:
                            samples.append(
                                [phase, structure(cur, node.compiled_code, catalog=database)]
                            )
                        except Exception:
                            samples.append([phase, None])
                    for n, expected in raw.items():
                        actual = observe(cur, table(n), pg)
                        require(identical(actual, expected), "Modified source data.")
                        if "file" in actual:
                            for data in (expected, actual):
                                Path(data["file"]).unlink()
                    params = "%s" if pg else "?"
                    cur.execute(
                        f"select count(*) from information_schema.tables where table_schema={params} and table_name={params} and table_type='BASE TABLE'",
                        [node.schema, node.alias],
                    )
                    require(cur.fetchone()[0] == 1, "Target table missing.")
                    points.append(observe(cur, relation, pg, cfg["ignore"], cfg["key"]))
                cache.save(task, repeat, database, points)
                start = end
            require(
                previous is None
                or all(identical(x, y) for x, y in zip(previous, points, strict=True)),
                "Non-repeatable adapter output.",
            )
            if previous is not None and cfg.get("stream_dir") and not cfg.get("cache"):
                for old in previous:
                    Path(old["file"]).unlink()
            previous = points
        results.append({"id": task["id"], "points": points})
    Path("observations.json").write_text(
        json.dumps(
            {
                "samples": samples,
                "calls": calls,
                "hits": cache.hits,
                "skipped": cache.skipped,
                "snapshots": len(cache.saved),
                "results": results,
                "adapter": version("dbt-" + engine),
                "database": dbversion,
            }
        )
    )


if __name__ == "__main__":
    worker()
