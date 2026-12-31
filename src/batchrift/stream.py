"""Exact comparison with disposable sorted streams and bounded Python batches."""

import json
import sqlite3
from contextlib import closing, nullcontext
from pathlib import Path
from uuid import uuid4

from .case import quote, require

BLOCK = 1024 * 1024


def blocks(stream):
    return iter(lambda: stream.read(BLOCK), b"")


def identical(left, right):
    if "file" not in left:
        return left == right
    if any(left[k] != right[k] for k in ("columns", "count", "encoding")):
        return False
    with open(left["file"], "rb") as a, open(right["file"], "rb") as b:
        return all(chunk == b.read(len(chunk)) for chunk in blocks(a)) and not b.read(1)


def next_key(handle, integer):
    line = handle.readline()
    if not line:
        return None
    if integer:
        return tuple((bool(x), int(x) if x else 0) for x in line[:-1].split(b"\t"))
    return line


def unmatched(left, right):
    """Merge two sorted bags, retaining multiplicity and direction."""
    require(left["encoding"] == right["encoding"], "Incompatible snapshot encodings.")
    if identical(left, right):
        return 0, 0
    integer = left["encoding"] == "integer"
    with open(left["file"], "rb") as a, open(right["file"], "rb") as b:
        x, y = next_key(a, integer), next_key(b, integer)
        common = 0
        while x is not None and y is not None:
            if x == y:
                common += 1
                x, y = next_key(a, integer), next_key(b, integer)
            elif x < y:
                x = next_key(a, integer)
            else:
                y = next_key(b, integer)
    return left["count"] - common, right["count"] - common


def native(cur, pg, relation, columns, keys, path):
    """Export signed integers in numeric order. Empty fields represent NULL."""
    projection = ",".join(quote(c) for c, _ in columns)
    order = ",".join(quote(c) + " asc nulls first" for c, _ in columns)
    if keys:
        group = ",".join(quote(k) for k in keys)
        invalid = " or ".join(quote(k) + " is null" for k in keys)
        cur.execute(
            f"select 1 from {relation} group by {group} having count(*)>1 or {invalid} limit 1"
        )
        require(cur.fetchone() is None, "Missing or duplicate key.")
    if not pg:
        cur.execute("set threads=1")
        cur.execute("set memory_limit='512MB'")
    query = f"select {projection} from {relation} order by {order}"
    if pg:
        with path.open("xb") as f:
            cur.copy_expert(
                f"COPY ({query}) TO STDOUT WITH (FORMAT CSV, DELIMITER E'\\t', NULL '')", f
            )
    else:
        filename = str(path).replace("'", "''")
        cur.execute(
            f"COPY ({query}) TO '{filename}' (FORMAT CSV, DELIMITER '\\t', HEADER false, NULL '')"
        )
    with path.open("rb") as f:
        return sum(chunk.count(b"\n") for chunk in blocks(f))


def encode(row, indexes):
    from .portable import scalar

    return json.dumps(
        [scalar(row[i]) for i in indexes], separators=(",", ":"), allow_nan=False
    ).encode("ascii")


def external(cur, pg, relation, keep, keys, path, batch):
    """Use a private disk index to normalize order across database collations."""
    index = path.with_suffix(".sqlite")
    count = 0
    with closing(sqlite3.connect(index)) as db:
        db.execute("pragma cache_size=-4096")
        db.execute("pragma journal_mode=off")
        db.execute("create table bag (row_bytes blob not null, key_bytes blob unique)")
        db.execute("create index ordered on bag(row_bytes)")

        def pairs(rows):
            for row in rows:
                require(all(row[i] is not None for i in keys), "Missing key.")
                yield encode(row, keep), encode(row, keys) if keys else None

        with (
            cur.connection.cursor(name="batchrift_" + uuid4().hex) if pg else nullcontext(cur)
        ) as reader:
            reader.execute(f"select * from {relation}")
            while rows := reader.fetchmany(batch):
                count += len(rows)
                try:
                    db.executemany("insert into bag values(?,?)", pairs(rows))
                except sqlite3.IntegrityError:
                    require(False, "Duplicate key.")
        with path.open("xb") as out:
            for (row,) in db.execute("select row_bytes from bag order by row_bytes"):
                out.write(row + b"\n")
    index.unlink()
    return count


def snapshot(cur, relation, pg, folder, batch, ignore=(), keys=()):
    from .portable import family

    cur.execute(f"select * from {relation} limit 0")
    fields = [(c[0], family(c[1], pg)) for c in cur.description]
    names = [n.lower() for n, _ in fields]
    require(
        len(set(names)) == len(names) and all(k.lower() in names for k in [*ignore, *keys]),
        "Ambiguous or missing output field.",
    )
    keep = [i for i, n in enumerate(names) if n not in {k.lower() for k in ignore}]
    require(keep, "No observed columns.")
    indexes = [names.index(k.lower()) for k in keys]
    columns = [fields[i] for i in keep]
    path = Path(folder) / (uuid4().hex + ".rows")
    integer = all(t in {"SMALLINT", "INTEGER", "BIGINT"} for _, t in columns)
    if integer:
        count = native(cur, pg, relation, columns, [fields[i][0] for i in indexes], path)
    else:
        count = external(cur, pg, relation, keep, indexes, path, batch)
    return dict(
        columns=columns, count=count, file=str(path), encoding="integer" if integer else "portable"
    )
