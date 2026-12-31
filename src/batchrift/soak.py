"""Supervised transaction replay on a private store. Recheck committed data after every writer."""

import hashlib
import json
import os
import subprocess
import sys
import time
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

from .case import require, unique
from .cluster import managed
from .portable import connect

WIDTH = 1024


@contextmanager
def store(pg):
    if pg:
        with managed() as handles:
            yield handles
    else:
        with TemporaryDirectory() as tmp:
            yield {"path": str(Path(tmp) / "stress.duckdb")}, None


def write(info, pg, i, crash):
    lo = (i - 1) * WIDTH + 1
    hi = i * WIDTH
    with connect(info, pg) as cur:
        cur.execute("begin")
        cur.execute(f"insert into events select j,j%101-50 from generate_series({lo},{hi}) t(j)")
        cur.execute("commit")
        if crash:
            cur.execute("begin")
            cur.execute("insert into events values (-1,999)")
            os._exit(77)


def inspect(cur, n):
    cur.execute(
        "select count(*),min(id),max(id),sum(id),count(*) filter(where amount is distinct from id%101-50) from events"
    )
    require(
        cur.fetchone() == (n, 1, n, n * (n + 1) // 2, 0),
        "Committed rows changed or an open transaction survived.",
    )


def summary(header, records):
    restart_mode = header["format"] == "batchrift.server-journal/1"
    require(
        set(header)
        == {
            "format",
            "engine",
            "database",
            "width",
            "seconds",
            "interval",
            "interrupt_every",
            "max_gap",
        }
        and (
            header["engine"] == "postgres"
            if restart_mode
            else header["format"] == "batchrift.soak-journal/1"
        )
        and isinstance(header["database"], str)
        and header["database"]
        and type(header["width"]) is int
        and header["engine"] in ("duckdb", "postgres")
        and header["width"] == WIDTH
        and all(
            type(header[k]) is int and header[k] > 0
            for k in ("seconds", "interval", "interrupt_every", "max_gap")
        )
        and header["seconds"] <= 604800
        and header["interval"] < header["max_gap"] <= 3600
        and header["interrupt_every"] <= 10000,
        "Invalid workload.",
    )
    target = header["seconds"] * 1000
    gap = header["max_gap"] * 1000
    stride = header["interrupt_every"]
    previous = worst = restarts = longest = 0
    digest = hashlib.sha256()

    def add(d):
        digest.update(
            json.dumps(d, sort_keys=True, separators=(",", ":"), allow_nan=False).encode() + b"\n"
        )

    add(header)
    count = 0
    for count, d in enumerate(records, 1):
        injected = count % stride == 0
        now = d["elapsed_ms"]
        expected = {"cycle", "rows", "elapsed_ms", "verified", "exit"}
        if restart_mode:
            expected.add("restart_ms")
            duration = d["restart_ms"]
            require(
                type(duration) is int
                and (1 <= duration <= now - previous if injected else duration == 0),
                "Invalid server restart.",
            )
            longest = max(longest, duration)
        require(
            set(d) == expected
            and all(type(d[k]) is int for k in ("cycle", "rows", "elapsed_ms", "exit"))
            and now >= previous
            and d["cycle"] == count
            and d["rows"] == WIDTH * count
            and d["verified"] is True
            and d["exit"] == (77 if injected else 0)
            and previous < target,
            "Invalid recovery record.",
        )
        require(
            count == 1 or now - previous >= header["interval"] * 1000,
            "Invalid observation interval.",
        )
        restarts += int(injected)
        worst = max(worst, now - previous)
        previous = now
        add(d)
    ok = previous >= target and worst <= gap and restarts > 0
    return dict(
        format="batchrift.soak/1",
        **(dict(server_restarts=restarts, slowest_restart_ms=longest) if restart_mode else {}),
        engine=header["engine"],
        database=header["database"],
        requested_seconds=header["seconds"],
        elapsed_ms=previous,
        cycles=count,
        recovered=restarts,
        rows=count * WIDTH,
        worst_gap_ms=worst,
        limit_ms=gap,
        journal_sha256=digest.hexdigest(),
        decision="pass" if ok else "block",
    )


def audit(path):
    with path.open(encoding="utf8") as f:
        header = json.loads(next(f), object_pairs_hook=unique)
        return summary(header, (json.loads(line, object_pairs_hook=unique) for line in f))


def run(args):
    if args.command == "verify-soak":
        from .gate import load

        result = audit(args.journal)
        require(
            json.dumps(result, sort_keys=True) == json.dumps(load(args.report), sort_keys=True)
            and args.min_seconds >= 1,
            "Summary and journal differ or duration is invalid.",
        )
        if args.require_server_restart and not result.get("server_restarts"):
            return dict(decision="block", reason="server_restart_required")
        if result["elapsed_ms"] < args.min_seconds * 1000:
            return dict(
                decision="block", reason="duration_shortfall", elapsed_ms=result["elapsed_ms"]
            )
        return result
    require(
        args.out.resolve() != args.journal.resolve()
        and 1 <= args.seconds <= 604800
        and 1 <= args.interval < args.max_gap <= 3600
        and 1 <= args.interrupt_every <= 10000,
        "Invalid soak settings.",
    )
    pg = args.engine == "postgres"
    require(pg or not args.restart_server, "Server restarts require PostgreSQL.")
    with args.journal.open("x", encoding="utf8") as out, store(pg) as (info, restart):
        with connect(info, pg) as cur:
            if pg:
                cur.execute("show fsync")
                require(cur.fetchone()[0] == "on", "Durability required.")
                version = str(cur.connection.server_version)
            else:
                import duckdb

                version = duckdb.__version__
            cur.execute("create table events(id bigint primary key,amount integer not null)")

        def emit(data):
            out.write(json.dumps(data) + "\n")
            out.flush()
            os.fsync(out.fileno())

        emit(
            dict(
                format="batchrift.server-journal/1"
                if args.restart_server
                else "batchrift.soak-journal/1",
                engine=args.engine,
                database=version,
                seconds=args.seconds,
                interval=args.interval,
                max_gap=args.max_gap,
                interrupt_every=args.interrupt_every,
                width=WIDTH,
            )
        )
        start = time.monotonic()
        i = 0
        while True:
            i += 1
            fail = i % args.interrupt_every == 0
            millis = 0
            if fail:
                proc = subprocess.run(
                    [sys.executable, "-m", "batchrift.soak"],
                    input=json.dumps([info, pg, i]),
                    text=True,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=args.max_gap,
                )
                require(proc.returncode == 77, "Unexpected writer exit.")
                if args.restart_server:
                    from contextlib import closing

                    import psycopg2

                    with closing(psycopg2.connect(**info)) as active, active.cursor() as cur:
                        cur.execute("insert into events values (-2,999)")
                        before = time.monotonic()
                        restart()
                        millis = int((time.monotonic() - before) * 1000)
            else:
                write(info, pg, i, False)
            with connect(info, pg) as cur:
                inspect(cur, WIDTH * i)
            elapsed = int((time.monotonic() - start) * 1000)
            emit(
                dict(
                    cycle=i,
                    **(dict(restart_ms=millis) if args.restart_server else {}),
                    rows=WIDTH * i,
                    elapsed_ms=elapsed,
                    exit=77 if fail else 0,
                    verified=True,
                )
            )
            if elapsed >= 1000 * args.seconds:
                break
            time.sleep(args.interval)
    return audit(args.journal)


if __name__ == "__main__":
    data = json.load(sys.stdin)
    write(*data, True)
