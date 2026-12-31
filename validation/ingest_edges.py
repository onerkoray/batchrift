"""Compare both file importers to a direct value oracle on a disposable cluster."""

import argparse
import csv
from pathlib import Path
from tempfile import TemporaryDirectory

import duckdb

from batchrift.case import require
from batchrift.cluster import cluster
from batchrift.feeds import insert, prepare
from batchrift.portable import connect

VALUES = (
    None,
    "",
    " ",
    'quoted "value"',
    "a,b",
    "two\nlines",
    "literal\\slash",
    "\\.",
    "\u6771\u4eac",
    "007",
    "false",
)
COLUMNS = {"id": "BIGINT", "txt": "VARCHAR"}


def create(root, n):
    path = root / "sample.csv"
    with path.open("w", encoding="utf-8", newline="") as output:
        writer = csv.writer(output, quoting=csv.QUOTE_ALL, lineterminator="\n")
        writer.writerow(list(COLUMNS))
        for i in range(n):
            v = VALUES[i % len(VALUES)]
            writer.writerow([i, r"\N" if v is None else v])
    with duckdb.connect(config={"threads": 1}) as con:
        con.execute("create table sample(id bigint, txt varchar)")
        con.executemany("insert into sample values (?,?)", [(i, v) for i, v in enumerate(VALUES)])
        dest = str(root / "sample.parquet").replace("'", "''")
        con.execute(
            f"copy (select i id,txt from range({n}) a(i) join sample s on s.id=i%{len(VALUES)} order by i) to '{dest}' (format parquet)"
        )


def exercise(major):
    n = 11_000
    with TemporaryDirectory() as tmp, cluster() as info:
        root = Path(tmp)
        create(root, n)
        for pg in (False, True):
            with connect(info if pg else {"path": str(root / "db.duckdb")}, pg) as con:
                if pg:
                    require(
                        con.connection.server_version // 10000 == major,
                        "Unexpected PostgreSQL major.",
                    )
                con.execute("create table imported (id bigint, txt varchar)")
                for fmt in ("csv", "parquet"):
                    con.execute("delete from imported")
                    desc, path = prepare({"file": f"sample.{fmt}"}, root, COLUMNS, root)
                    insert(con, pg, "imported", COLUMNS, dict(desc, path=path))
                    con.execute("select * from imported order by id")
                    count = 0
                    while batch := con.fetchmany(257):
                        for idx, text in batch:
                            require(
                                idx == count and text == VALUES[count % len(VALUES)],
                                "Value changed during ingestion.",
                            )
                            count += 1
                    require(count == n, "Wrong row count.")
                    print(
                        "PASS",
                        f"PostgreSQL {major}" if pg else "DuckDB",
                        fmt,
                        n,
                        "rows | ordered values, NULL, empty text, Unicode, quotes and newlines",
                    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("major", type=int, choices=(16, 17, 18))
    exercise(p.parse_args().major)
