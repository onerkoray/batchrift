"""Typed, duplicate-preserving comparisons on private scratch snapshots."""

import re
from dataclasses import dataclass

from .case import quote, require


@dataclass
class Snapshot:
    path: str
    schema: list
    count: int

    @property
    def sql(self):
        return f"read_parquet('{self.path}', hive_partitioning=false)"


def schema(con, relation):
    return [(r[0], r[1]) for r in con.execute(f"describe select * from {relation}").fetchall()]


def count(con, relation):
    return con.execute(f"select count(*) from {relation}").fetchone()[0]


def minus(con, left, right):
    return count(con, f"(select * from {left} except all select * from {right})")


def snapshot(con, relation, path, ignore=(), key=()):
    require(re.fullmatch(r"state_[0-9]+\.parquet", path), "Invalid internal snapshot.")
    fields = schema(con, relation)
    columns = {n.lower(): n for n, _ in fields}
    require(len(columns) == len(fields), "Ambiguous output column names.")
    require(all(c.lower() in columns for c in [*ignore, *key]), "Missing key or ignored column.")
    projection = [
        quote(name) for k, name in columns.items() if k not in {x.lower() for x in ignore}
    ]
    require(projection, "No observed columns remain.")
    query = f"(select {','.join(projection)} from {relation})"
    if key:
        names = [quote(c) for c in key]
        is_null = " or ".join(f"{c} is null" for c in names)
        require(not count(con, f"(select 1 from {query} where {is_null})"), "NULL output key.")
        duplicates = f"(select 1 from {query} group by {','.join(names)} having count(*) > 1)"
        require(not count(con, duplicates), "Non-unique output key.")
    result = Snapshot(path, schema(con, query), count(con, query))
    con.execute(f"copy (select * from {query}) to '{path}' (format parquet)")
    require(
        schema(con, result.sql) == result.schema
        and count(con, result.sql) == result.count
        and not minus(con, query, result.sql)
        and not minus(con, result.sql, query),
        "Snapshot round trip changed output. Use lossless scalar columns.",
    )
    return result


def compare(con, left, right, key=()):
    out = {
        "left_rows": left.count,
        "right_rows": right.count,
        "schema_equal": left.schema == right.schema,
    }
    if not out["schema_equal"]:
        return dict(out, equal=False)
    left_sql, right_sql = left.sql, right.sql
    a, b = minus(con, left_sql, right_sql), minus(con, right_sql, left_sql)
    out.update(left_only=a, right_only=b, equal=not (a or b))
    if key:
        join = " and ".join(f"a.{quote(k)} = b.{quote(k)}" for k in key)
        keys = {k.lower() for k in key}
        cols = [n for n, _ in left.schema if n.lower() not in keys]
        diffs = [f"a.{quote(n)} is distinct from b.{quote(n)}" for n in cols]
        metrics = ["count(*)"] + [f"count(*) filter (where {d})" for d in diffs]
        stats = con.execute(
            f"select {','.join(metrics)} from {left_sql} a join {right_sql} b on {join}"
        ).fetchone()
        out.update(
            missing_keys=left.count - stats[0],
            extra_keys=right.count - stats[0],
            changed_keys=a - (left.count - stats[0]),
            changed_columns={c: n for c, n in zip(cols, stats[1:]) if n},
        )
    return out
