"""Content-bound local CSV and Parquet feeds for the matrix adapter."""

import csv
import hashlib
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from .case import quote, require, table


def locate(root, name):
    require(
        isinstance(name, str)
        and name
        and not any(c in name for c in "*?[]:\\")
        and not Path(name).is_absolute()
        and ".." not in Path(name).parts,
        "Use a plain relative input file.",
    )
    source = root / name
    require(
        source.resolve() == source
        and source.is_file()
        and source.suffix.lower() in {".csv", ".parquet"},
        "Expected a local CSV or Parquet file without links.",
    )
    return source


def query(path, cols):
    require(
        not any(c in str(path) for c in "*?[]"), "Use a temporary path without glob characters."
    )
    if path.suffix == ".parquet":
        return "select * from read_parquet(?,hive_partitioning=false)"
    types = ",".join(f"'{c}':'VARCHAR'" for c in cols)
    return rf"""select * from read_csv(?,columns={{{types}}},header=true,auto_detect=false,delim=',',quote=chr(34),escape=chr(34),strict_mode=true,parallel=false,hive_partitioning=false,nullstr='\N')"""


def prepare(raw, root, columns, directory):
    import duckdb

    require(set(raw) == {"file"}, "A file input needs one file property.")
    source = locate(root, raw["file"])
    fmt = source.suffix.lower()[1:]
    with TemporaryDirectory() as tmp:
        path = Path(directory or tmp) / (uuid4().hex + "." + fmt)
        sha = hashlib.sha256()
        with source.open("rb") as inp, path.open("xb") as out:
            while block := inp.read(1024 * 1024):
                sha.update(block)
                out.write(block)
        if fmt == "csv":
            with path.open(encoding="utf-8-sig", newline="") as f:
                require(
                    next(csv.reader(f, strict=True), None) == list(columns),
                    "CSV header differs from the declared columns.",
                )
        with duckdb.connect(config={"threads": 1, "memory_limit": "256MB"}) as con:
            sql = query(path, columns)
            result = con.execute(sql + " limit 0", [str(path)])
            require(
                [c[0] for c in result.description] == list(columns),
                "File columns differ from the declared columns.",
            )
            if fmt == "parquet":
                require(
                    all(
                        str(c[1]) == t
                        or (t == "TIMESTAMPTZ" and str(c[1]) == "TIMESTAMP WITH TIME ZONE")
                        for c, t in zip(result.description, columns.values(), strict=True)
                    ),
                    "Parquet types differ from declared types.",
                )
            rows = con.execute("select count(*) from (" + sql + ") src", [str(path)]).fetchone()[0]
        return dict(format=fmt, sha256=sha.hexdigest(), rows=rows), str(path)


def insert(cur, pg, name, columns, feed):
    """Keep Python buffers bounded. PostgreSQL receives quoted CSV through COPY."""
    import duckdb

    path = Path(feed["path"])
    sql = query(path, columns)
    if not pg:
        cur.execute("set threads=1")
        cur.execute("set memory_limit='768MB'")
        cur.execute("insert into " + table(name) + " " + sql, [str(path)])
        count = cur.fetchone()[0]
    else:
        with (
            TemporaryDirectory() as tmp,
            duckdb.connect(config={"threads": 1, "memory_limit": "256MB"}) as reader,
        ):
            filename = Path(tmp) / "copy.csv"
            target = str(filename).replace("'", "''")
            reader.execute(
                rf"COPY ({sql}) TO '{target}' (FORMAT CSV, HEADER false, FORCE_QUOTE *, NULL '\N')",
                [str(path)],
            )
            fields = ",".join(quote(k) for k in columns)
            with filename.open("rb") as f:
                cur.copy_expert(
                    rf"COPY {table(name)} ({fields}) FROM STDIN WITH (FORMAT csv, NULL '\N')", f
                )
                count = cur.rowcount
    require(count == feed["rows"], "File input count changed during ingestion.")
