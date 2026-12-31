"""Endurance acceptance, portable aggregates and signed release controls."""

import io
import json
import os
import shutil
import subprocess
import tempfile
import unittest
import warnings
import zipfile
from pathlib import Path

import duckdb

from batchrift.case import Invalid
from batchrift.portable import family, read
from batchrift.qualification import verify
from batchrift.soak import summary
from batchrift.stream import identical, snapshot


class ExactAggregate(unittest.TestCase):
    def setUp(self):
        self.db = duckdb.connect(config={"threads": 1})
        self.addCleanup(self.db.close)

    def test_huge_sum(self):
        self.db.execute(
            "create view totals as select sum(v) as total from (values (9223372036854775807::bigint),(2::bigint)) t(v)"
        )
        d = read(self.db, "totals", False)
        self.assertEqual(d["columns"], [("total", "HUGEINT")])
        self.assertEqual(d["rows"], ["[9223372036854775809]"])

    def test_neighboring_values(self):
        with tempfile.TemporaryDirectory() as root:
            samples = []
            for i in (0, 1, 0):
                self.db.execute(
                    f"create or replace view totals as select (1::hugeint << 100)+{i} as v"
                )
                samples.append(snapshot(self.db, "totals", False, root, 1))
            self.assertEqual(samples[0]["encoding"], "portable")
            self.assertTrue(identical(samples[0], samples[2]))
            self.assertFalse(identical(samples[0], samples[1]))

    def test_unsigned(self):
        self.db.execute(
            "create view exact as select 340282366920938463463374607431768211455::uhugeint as v"
        )
        d = read(self.db, "exact", False)
        self.assertEqual(json.loads(d["rows"][0]), [2**128 - 1])

    def test_reject_other(self):
        self.assertRaises(Invalid, family, "STRUCT", False)

    def test_keep_distinct_types(self):
        self.assertNotEqual(family("HUGEINT", False), family(20, True))
        self.assertNotEqual(family("HUGEINT", False), family("UHUGEINT", False))


def encode(d):
    return json.dumps(d).encode() + b"\n"


def fixture(seconds=600, smoke=False):
    # Synthetic audit tests only. No generated journal is retained as release evidence.
    out = {}
    reports = []
    for name in ("duckdb", "postgres"):
        pg = name == "postgres"
        header = dict(
            format="batchrift.server-journal/1" if pg else "batchrift.soak-journal/1",
            engine=name,
            database="test",
            seconds=seconds,
            interval=1,
            interrupt_every=1,
            max_gap=60,
            width=1024,
        )
        times = range(60, seconds, 60)
        rows = []
        for i, t in enumerate([*times, seconds], 1):
            record = dict(cycle=i, rows=i * 1024, elapsed_ms=t * 1000, exit=77, verified=True)
            if pg:
                record["restart_ms"] = 20
            rows.append(record)
        out[name + ".txt"] = b"".join(map(encode, [header, *rows]))
        result = summary(header, rows)
        reports.append(result)
        out[name + ".json"] = out[name + "-verified.json"] = encode(result)
    out["summary.json"] = encode(
        dict(
            format="batchrift.endurance/1",
            requested_seconds=seconds,
            smoke=smoke,
            decision="pass",
            jobs=reports,
        )
    )
    return out


def archive(entries, duplicate=False):
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as z:
        for k, v in entries.items():
            z.writestr(k, v)
        if duplicate:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", UserWarning)
                z.writestr("summary.json", b"{}")
    data.seek(0)
    return data


class Audit(unittest.TestCase):
    def test_duration(self):
        self.assertEqual(verify(archive(fixture()))["reasons"], ["duration_shortfall"])

    def test_boundary(self):
        self.assertEqual(verify(archive(fixture()), 600)["decision"], "pass")
        self.assertEqual(verify(archive(fixture()), 601)["decision"], "block")

    def test_day_boundary(self):
        self.assertEqual(verify(archive(fixture(86400)))["decision"], "pass")

    def test_smoke_always_blocked(self):
        self.assertEqual(verify(archive(fixture(7, True)), 1)["reasons"], ["smoke_run"])

    def test_missing_file(self):
        d = fixture()
        del d["postgres.json"]
        self.assertRaises(Invalid, verify, archive(d))

    def test_traversal(self):
        self.assertRaises(Invalid, verify, archive(fixture() | {"../extra": b"extra"}))

    def test_duplicate(self):
        self.assertRaises(Invalid, verify, archive(fixture(), True))

    def test_rewritten_summary(self):
        d = fixture()
        d["summary.json"] = d["summary.json"].replace(b"600", b"86400")
        self.assertRaises(Invalid, verify, archive(d))

    def test_duplicate_json_key(self):
        d = fixture()
        d["summary.json"] = d["summary.json"].replace(b'{"format"', b'{"smoke":false,"format"')
        self.assertRaises(Invalid, verify, archive(d))

    def test_wrong_engine(self):
        d = fixture()
        d["postgres.txt"] = d["duckdb.txt"]
        self.assertRaises(Invalid, verify, archive(d))

    def test_final_record_lost(self):
        d = fixture()
        d["postgres.txt"] = b"".join(d["postgres.txt"].splitlines(keepends=True)[:-1])
        self.assertRaises(Invalid, verify, archive(d))

    def test_changed_restart_counter(self):
        d = fixture()
        d["postgres-verified.json"] = d["postgres-verified.json"].replace(
            b'"server_restarts": 10', b'"server_restarts": 11'
        )
        self.assertRaises(Invalid, verify, archive(d))

    def test_no_newline(self):
        d = fixture()
        d["duckdb.txt"] = d["duckdb.txt"].strip()
        self.assertRaises(Invalid, verify, archive(d))

    def test_invalid_threshold(self):
        for limit in (0, True, -1, 604801):
            self.assertRaises(Invalid, verify, archive(fixture()), limit)

    def test_extra_large_item(self):
        self.assertRaises(Invalid, verify, archive(fixture() | {"duckdb.json": b" " * 65537}))

    def test_large_line(self):
        d = fixture()
        d["duckdb.txt"] = b" " * 4097 + d["duckdb.txt"]
        self.assertRaises(Invalid, verify, archive(d))


@unittest.skipUnless(os.name == "posix" and shutil.which("openssl"), "Requires OpenSSL on POSIX")
class Distribution(unittest.TestCase):
    def setUp(self):
        from validation import sign10

        self.sign = sign10
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dest = Path(tmp.name) / "dist"
        self.dest.mkdir()
        self.key = Path(tmp.name) / "key"
        subprocess.run(
            ["openssl", "genpkey", "-algorithm", "ED25519", "-out", self.key], check=True
        )
        for name in sign10.ARTIFACTS:
            (self.dest / name).write_bytes(name.encode())

    def test_signature(self):
        digest = self.sign.sign(self.dest, self.key)
        self.assertEqual(self.sign.verify(self.dest, digest), digest)

    def test_bad_anchor(self):
        self.sign.sign(self.dest, self.key)
        self.assertRaises(ValueError, self.sign.verify, self.dest, "1" * 64)

    def test_modified_wheel(self):
        self.sign.sign(self.dest, self.key)
        (self.dest / self.sign.ARTIFACTS[0]).write_bytes(b"altered")
        self.assertRaises(ValueError, self.sign.verify, self.dest)

    def test_regenerated_manifest(self):
        self.sign.sign(self.dest, self.key)
        (self.dest / self.sign.ARTIFACTS[1]).write_bytes(b"changed")
        (self.dest / "SHA256SUMS").write_bytes(self.sign.manifest(self.dest))
        self.assertRaises(subprocess.CalledProcessError, self.sign.verify, self.dest)

    def test_unsafe_key(self):
        self.key.chmod(0o644)
        self.assertRaises(ValueError, self.sign.sign, self.dest, self.key)

    def test_linked_artifact(self):
        path = self.dest / self.sign.ARTIFACTS[0]
        path.unlink()
        path.symlink_to(self.key)
        self.assertRaises(ValueError, self.sign.manifest, self.dest)

    def test_no_overwrite(self):
        self.sign.sign(self.dest, self.key)
        self.assertRaises(ValueError, self.sign.sign, self.dest, self.key)
