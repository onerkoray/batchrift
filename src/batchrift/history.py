"""Explicit local SQLite history for compact, row-free run summaries."""

import json
import re
import sqlite3
from contextlib import closing
from pathlib import Path

from .case import identifier, require, unique

APP_ID = 0x42524654


def record(data):
    require(data["format"] in ("batchrift.matrix/1", "batchrift.check/4"), "Unknown report.")

    def digest(s):
        require(re.fullmatch("[a-f0-9]{64}", s), "Invalid digest.")
        return s

    def number(n):
        require(type(n) is int and n >= 0, "Invalid metric.")
        return n

    def verdict(v):
        require(v in {"stable", "sensitive", "different", "mismatch"}, "Invalid verdict.")
        return v

    item = dict(
        version=data["version"]
        if re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", data["version"])
        else "unknown",
        model=identifier(data["model"]),
        case=digest(data["case_sha256"]),
        project=digest(data["project_sha256"]),
        verdict=verdict(data["verdict"]),
    )
    if "performance" in data:
        perf = data["performance"]
        if data["format"] == "batchrift.matrix/1" and data.get("version") != "0.6.0":
            from .trend import identity

            item.update(identity(data))
        require(type(perf["reuse"]) is bool and number(perf["elapsed_ms"]) > 0, "Invalid timing.")
        item.update(
            elapsed_ms=perf["elapsed_ms"],
            reuse=perf["reuse"],
            saved=number(perf["independent_runs"] - data["dbt_runs"]),
        )
    if data.get("candidate"):
        item["candidate"] = digest(data["candidate"])
    if data.get("postgres_project_sha256"):
        item["port"] = digest(data["postgres_project_sha256"])
    if data["format"] == "batchrift.matrix/1":
        require(
            set(data["engines"]) in ({"duckdb"}, {"postgres"}, {"duckdb", "postgres"}),
            "Invalid engines.",
        )
        item.update(
            mode="matrix",
            workers=number(data["workers"]),
            calls=number(data["dbt_runs"]),
            plans=sum(not t["refresh"] for t in data["tasks"]),
            parity=data["parity"],
            engines={
                k: {"verdict": verdict(v["verdict"]), "mismatches": len(v["refresh_mismatches"])}
                for k, v in data["engines"].items()
            },
            checks=[
                dict(
                    through=number(c["through"]),
                    equal=c["equal"] is True,
                    schema=c["schema_equal"] is True,
                    left=number(c["left_rows"]),
                    right=number(c["right_rows"]),
                    task=number(i),
                    label=c["task"]
                    if re.fullmatch(r"(?:plan|refresh)-[0-9]+", c["task"])
                    else "unknown",
                )
                for i, c in enumerate(data["comparisons"], 1)
            ],
        )
        if data.get("version") in ("0.8.0", "0.9.0", "1.0.0"):

            def runtime(name, version):
                if name == "postgres" and version.isdigit():
                    return f"PostgreSQL {int(version) // 10000}.{int(version) % 10000}"
                return f"{name} {version}"

            item["runtime"] = " / ".join(
                runtime(name, v["database"]) for name, v in data["versions"].items()
            )
            item["files"] = [
                dict(format=f["format"], rows=number(f["rows"])) for f in data.get("inputs", [])
            ]
            if "diagnosis" in data:
                diagnosis = data["diagnosis"]
                item["cause"] = {
                    key: diagnosis.get(key)
                    for key in ("first_step", "hypothesis", "next_check", "findings")
                }
        expected = (
            "different"
            if any(not c["equal"] for c in item["checks"])
            else "equal"
            if item["checks"]
            else "not_requested"
        )
        require(
            expected == item["parity"] and bool(item["checks"]) == (len(item["engines"]) == 2),
            "Inconsistent parity data.",
        )
    else:
        s = data["summary"]
        item.update(
            mode="graph" if data.get("dag") else "target",
            workers=1,
            calls=number(s["dbt_runs"]) + number(data.get("reduction", {}).get("dbt_runs", 0)),
            plans=number(s["tested_plans"]),
            parity="not_requested",
            checks=[],
            engines={
                "duckdb": {
                    "verdict": verdict(data["target_verdict"]),
                    "mismatches": sum(
                        not c["vs_refresh"]["equal"]
                        for t in data["trials"]
                        for c in t["checkpoints"]
                    ),
                }
            },
        )
    return item


def database(path, values=(), label=None, run_label=None):
    require(
        path.suffix in {".db", ".sqlite", ".sqlite3"} and not path.is_symlink(),
        "Use a dedicated SQLite file.",
    )
    from .gate import checked

    items = [
        checked(v)
        if v.get("format") == "batchrift.matrix/1"
        and "performance" in v
        and v.get("version") != "0.6.0"
        else record(v)
        for v in values
    ]
    for key, tag in [("project_label", label), ("run_label", run_label)]:
        if tag is not None:
            require(
                items and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 ._-]{0,47}", tag),
                "Use a short label with imported reports.",
            )
            for item in items:
                item[key] = tag
    require(path.exists() or items, "History does not exist.")
    with closing(sqlite3.connect(path, timeout=15)) as con:
        con.execute("pragma trusted_schema=off")
        with con:
            con.execute("begin immediate" if items else "begin")
            app = con.execute("pragma application_id").fetchone()[0]
            if not app and items:
                require(
                    not con.execute("select 1 from sqlite_master").fetchone(),
                    "Use a separate empty history database.",
                )
                con.execute(f"pragma application_id={APP_ID}")
                con.execute(
                    "create table runs(id integer primary key, recorded text default current_timestamp, payload text not null)"
                )
            else:
                require(app == APP_ID, "Not a BatchRift history database.")
            con.executemany(
                "insert into runs(payload) values (?)", [(json.dumps(v),) for v in items]
            )
            return [
                dict(json.loads(data), id=i, recorded=stamp)
                for i, stamp, data in con.execute("select * from runs order by id")
            ]


def append(path, result):
    database(path, [result])


def export(args):
    require(
        not args.out or args.out.resolve() != args.database.resolve(), "Use distinct output paths."
    )
    values = [json.loads(p.read_text(encoding="utf-8"), object_pairs_hook=unique) for p in args.add]
    rows = database(args.database, values, args.project_label, args.run_label)
    if args.out:
        page = (
            Path(__file__)
            .with_name("portfolio.html" if args.portfolio else "history.html")
            .read_text(encoding="utf-8")
        )
        payload = (
            json.dumps(rows, allow_nan=False)
            .replace("<", "\\u003c")
            .replace(">", "\\u003e")
            .replace("&", "\\u0026")
        )
        with args.out.open("x", encoding="utf-8") as f:
            f.write(page.replace("<!--DATA-->", payload))
    print(json.dumps(dict(runs=len(rows), imported=len(values), exported=bool(args.out))))
    return 0
