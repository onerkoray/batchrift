"""Private, short-lived PostgreSQL sandbox for reviewed local model code."""

import os
import secrets
import shutil
import signal
import socket
import subprocess
import time
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

from .case import require


@contextmanager
def cluster(databases=1, snapshots=False, *, durable=False):
    with managed(databases, snapshots, durable=durable) as (info, _):
        yield info


@contextmanager
def managed(databases=1, snapshots=False, *, durable=True):
    """Expose a restart callback scoped to the private postmaster created here."""
    import psycopg2

    init = shutil.which("initdb")
    require(
        init and os.name == "posix" and os.getuid() != 0,
        "Use an unprivileged POSIX account with PostgreSQL binaries on PATH.",
    )
    server = str(Path(init).resolve().with_name("postgres"))
    with TemporaryDirectory(prefix="batchrift-pg-") as folder:
        root = Path(folder)
        data = root / "data"
        pw = root / "password"
        password = secrets.token_hex(24)
        pw.write_text(password + "\n")
        pw.chmod(0o600)
        env = {
            k: v
            for k, v in os.environ.items()
            if k in {"PATH", "LD_LIBRARY_PATH", "LANG", "LC_ALL"}
        }
        env["HOME"] = folder
        subprocess.run(
            [
                init,
                "-D",
                str(data),
                "-U",
                "owner",
                *([] if durable else ["--no-sync"]),
                "--locale=C",
                "--encoding=UTF8",
                "--auth=scram-sha-256",
                "--pwfile",
                str(pw),
            ],
            env=env,
            check=True,
            timeout=60,
            stdout=subprocess.DEVNULL,
        )
        pw.unlink()
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        info = dict(
            host="127.0.0.1",
            port=port,
            user="owner",
            password=password,
            dbname="postgres",
            connect_timeout=3,
        )
        with (root / "server.log").open("w") as log:

            def launch():
                return subprocess.Popen(
                    [
                        server,
                        "-D",
                        str(data),
                        "-h",
                        "127.0.0.1",
                        "-p",
                        str(port),
                        "-k",
                        "",
                        *([] if durable else ["-F"]),
                        "-c",
                        "timezone=UTC",
                        "-c",
                        "shared_buffers=32MB",
                    ],
                    env=env,
                    stdout=log,
                    stderr=log,
                )

            def ready():
                for _ in range(240):
                    require(proc.poll() is None, "PostgreSQL startup failed.")
                    try:
                        return psycopg2.connect(**info)
                    except psycopg2.OperationalError:
                        time.sleep(0.1)
                else:
                    raise RuntimeError("Local database did not start.")

            def restart():
                nonlocal proc
                require(
                    durable and proc.poll() is None, "Restart requires a live, durable test server."
                )
                proc.send_signal(signal.SIGQUIT)
                proc.wait(timeout=20)
                proc = launch()
                ready().close()

            proc = launch()
            try:
                conn = ready()
                conn.autocommit = True
                runner_password = secrets.token_hex(24)
                try:
                    with conn.cursor() as cur:
                        cur.execute("create role runner login password %s", (runner_password,))
                        if snapshots:
                            cur.execute("alter role runner createdb")
                        for i in range(0 if snapshots else databases):
                            cur.execute(f"create database lab{i} owner runner")
                finally:
                    conn.close()
                yield dict(info, user="runner", password=runner_password, dbname="lab0"), restart
            finally:
                if proc.poll() is None:
                    proc.send_signal(signal.SIGINT)
                    try:
                        proc.wait(15)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                        proc.wait()
