"""Release regression tests for revision binding, independent replays and recovery."""

import json
import subprocess
import sys
import unittest
from argparse import Namespace
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

import duckdb

from batchrift import repair, review, soak
from batchrift.case import Invalid
from batchrift.gate import load

V9 = Path(__file__).resolve().parents[1] / "evidence/v9"


class RecoveryAudit(unittest.TestCase):
    def setUp(self):
        self.header = dict(
            format="batchrift.soak-journal/1",
            engine="duckdb",
            database="1.4.4",
            seconds=3,
            interval=1,
            max_gap=2,
            interrupt_every=2,
            width=1024,
        )
        self.records = [
            dict(
                cycle=i,
                elapsed_ms=i * 1000,
                rows=i * 1024,
                exit=77 if i % 2 == 0 else 0,
                verified=True,
            )
            for i in range(1, 4)
        ]

    def result(self):
        return soak.summary(self.header, self.records)

    def test_complete(self):
        out = self.result()
        self.assertEqual((out["decision"], out["recovered"], out["rows"]), ("pass", 1, 3072))

    def test_incomplete(self):
        self.records.pop()
        self.assertEqual(self.result()["decision"], "block")

    def test_missing_start(self):
        self.records.pop(0)
        self.assertRaises(Invalid, self.result)

    def test_time_regression(self):
        self.records[1]["elapsed_ms"] = 992
        self.assertRaises(Invalid, self.result)

    def test_gap(self):
        self.records[2]["elapsed_ms"] = 4999
        self.assertEqual(self.result()["decision"], "block")

    def test_no_crash(self):
        self.header["interrupt_every"] = 4
        self.records[1]["exit"] = 0
        self.assertEqual(self.result()["decision"], "block")

    def test_post_target(self):
        self.header["seconds"] = 2
        self.assertRaises(Invalid, self.result)

    def test_short_gap(self):
        self.records[1]["elapsed_ms"] = 1999
        self.assertRaises(Invalid, self.result)

    def test_skipped_cycle(self):
        self.records.pop(1)
        self.assertRaises(Invalid, self.result)

    def test_invalid_counts(self):
        for k, v in [
            ("exit", False),
            ("cycle", True),
            ("verified", 1),
            ("rows", 1024.0),
            ("elapsed_ms", 1000.0),
            ("exit", 77),
            ("rows", 1025),
            ("verified", False),
            ("extra", "x"),
        ]:
            with self.subTest(k=k, v=v):
                old = self.records[0]
                self.records[0] = old | {k: v}
                self.assertRaises(Invalid, self.result)
                self.records[0] = old

    def test_header(self):
        for k, v in [
            ("seconds", 0),
            ("seconds", 604801),
            ("engine", "other"),
            ("interval", 2),
            ("width", 1),
            ("database", ""),
            ("max_gap", 3601),
            ("format", "new"),
            ("interrupt_every", True),
        ]:
            with self.subTest(k=k):
                self.assertRaises(Invalid, soak.summary, self.header | {k: v}, self.records)

    def test_private_restart(self):
        self.header.update(
            engine="postgres", format="batchrift.server-journal/1", database="170012"
        )
        for i, d in enumerate(self.records):
            d["restart_ms"] = 250 if i == 1 else 0
        self.assertEqual(self.result()["slowest_restart_ms"], 250)
        self.assertEqual(self.result()["server_restarts"], 1)
        self.records[1]["restart_ms"] = 1001
        self.assertRaises(Invalid, self.result)

    def test_duplicate_keys(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "journal.txt"
            path.write_text('{"format":"x","format":"y"}\n')
            self.assertRaises(Invalid, soak.audit, path)

    def test_short_run_cannot_satisfy_day(self):
        args = Namespace(
            command="verify-soak",
            report=V9 / "soak/duckdb.json",
            journal=V9 / "soak/duckdb.txt",
            min_seconds=86400,
            require_server_restart=False,
        )
        self.assertEqual(soak.run(args)["reason"], "duration_shortfall")

    def test_writer_exit_is_not_server_recovery(self):
        args = Namespace(
            command="verify-soak",
            report=V9 / "soak/postgres.json",
            journal=V9 / "soak/postgres.txt",
            min_seconds=1,
            require_server_restart=True,
        )
        self.assertEqual(soak.run(args)["reason"], "server_restart_required")

    def test_changed_summary(self):
        with TemporaryDirectory() as tmp:
            report = Path(tmp) / "report.json"
            report.write_text(json.dumps(load(V9 / "soak/duckdb.json") | {"recovered": 0}))
            args = Namespace(
                command="verify-soak",
                report=report,
                journal=V9 / "soak/duckdb.txt",
                min_seconds=1,
                require_server_restart=False,
            )
            self.assertRaises(Invalid, soak.run, args)

    def test_worker_crash_and_reconnect(self):
        with soak.store(False) as (info, _):
            with duckdb.connect(info["path"]) as db:
                db.execute("create table events(id bigint primary key,amount integer not null)")
            proc = subprocess.run(
                [sys.executable, "-m", "batchrift.soak"],
                input=json.dumps([info, False, 1]),
                text=True,
                timeout=60,
            )
            self.assertEqual(proc.returncode, 77)
            with duckdb.connect(info["path"]) as db:
                soak.inspect(db, 1024)
                db.execute("update events set amount=999 where id=16")
                self.assertRaises(Invalid, soak.inspect, db, 1024)

    def test_server_option_needs_postgres(self):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            args = Namespace(
                command="soak",
                engine="duckdb",
                seconds=3,
                interval=1,
                interrupt_every=1,
                max_gap=3,
                restart_server=True,
                out=folder / "r",
                journal=folder / "j",
            )
            self.assertRaises(Invalid, soak.run, args)
            self.assertFalse(args.journal.exists())


class IndependentCases(unittest.TestCase):
    def setUp(self):
        self.cfg = dict(
            model="m",
            key=["id"],
            ignore=[],
            vars={},
            relations={
                "src.orders": {"columns": {"id": "INTEGER", "t": "TIMESTAMP"}, "mode": "append"}
            },
            steps=[{"src.orders": [[1, "2026-01-01 00:00:00"]]}],
        )
        self.test = deepcopy(self.cfg)
        self.test["steps"][0]["src.orders"][0][1] = "2026-02-01"
        self.pairs = load(V9 / "repairs/payments.json")["pairs"]

    def split(self):
        repair.split([self.cfg, self.test], "src.orders.t")

    def test_disjoint(self):
        self.split()

    def test_repeated_instant(self):
        self.test["steps"][0]["src.orders"][0][1] = "2026-01-01"
        self.assertRaises(Invalid, self.split)

    def test_equivalent_offsets(self):
        for d, stamp in zip(
            (self.cfg, self.test),
            ("2026-01-01T04:00:00+03:00", "2026-01-01T01:00:00Z"),
            strict=True,
        ):
            d["relations"]["src.orders"]["columns"]["t"] = "TIMESTAMPTZ"
            d["steps"][0]["src.orders"][0][1] = stamp
        self.assertRaises(Invalid, self.split)

    def test_invalid_date(self):
        for d in (self.cfg, self.test):
            d["relations"]["src.orders"]["columns"]["t"] = "DATE"
        self.assertRaises(Invalid, self.split)

    def test_empty(self):
        self.test["steps"] = [{}]
        self.assertRaises(Invalid, self.split)

    def test_wrong_contract(self):
        for k, v in [
            ("model", "other"),
            ("key", []),
            ("ignore", ["price"]),
            ("vars", {"draft": True}),
        ]:
            self.assertRaises(Invalid, repair.split, [self.cfg, self.test | {k: v}], "src.orders.t")

    def test_single_case(self):
        self.assertRaises(Invalid, repair.split, [self.cfg], "src.orders.t")

    def test_no_duplicate_evidence(self):
        self.assertRaises(Invalid, repair.assess, [self.pairs[0]] * 2)

    def test_reference_drift(self):
        self.pairs[1]["same_references"] = False
        self.assertEqual(repair.assess(self.pairs), ["reference_changed_1"])

    def test_holdout_does_not_expose_bug(self):
        stable = self.pairs[1]["candidate"].copy()
        stable.pop("candidate")
        self.pairs[1]["original"] = stable
        self.assertEqual(repair.assess(self.pairs), ["no_failing_holdout"])

    def test_different_patch(self):
        self.pairs[1]["candidate"]["candidate"] = "a" * 64
        self.assertRaises(Invalid, repair.assess, self.pairs)

    def test_different_project(self):
        self.pairs[1]["original"]["project_sha256"] = "a" * 64
        self.assertRaises(Invalid, repair.assess, self.pairs)

    def test_disjoint_candidate_results(self):
        for name in ("payments", "energy"):
            a, b = (load(V9 / f"repairs/{name}{suffix}.json") for suffix in ("", "-beyond"))
            self.assertEqual(a["candidate_sql_sha256"], b["candidate_sql_sha256"])
            self.assertEqual(repair.assess(a["pairs"]), [])
            self.assertEqual(repair.assess(b["pairs"]), ["candidate_failed_1"])

    def test_existing_proposal(self):
        args = Namespace(holdout=[1], proposal_out=V9 / "repairs/payments.json")
        self.assertRaises(Invalid, repair.run, args)


class RevisionGate(unittest.TestCase):
    def setUp(self):
        self.a, self.b = "a" * 40, "b" * 40
        self.pr = {"pull_request": {"base": {"sha": self.a}, "head": {"sha": self.b}}}
        self.group = {
            "action": "checks_requested",
            "merge_group": {"base_sha": self.a, "head_sha": self.b},
        }
        self.old, self.new = load(V9 / "queue/pull_request.json")["matrices"]
        self.old["performance"]["elapsed_ms"] = 1000
        self.new["performance"]["elapsed_ms"] = 1300

    def assess(self, percent=30):
        return review.assess("pull_request", self.a, self.b, self.old, self.new, percent)

    def test_events(self):
        for event, payload in [("pull_request", self.pr), ("merge_group", self.group)]:
            self.assertEqual(review.revisions(event, payload), (self.a, self.b))

    def test_invalid_event(self):
        self.assertRaises(Invalid, review.revisions, "workflow_run", self.group)

    def test_wrong_action(self):
        self.group["action"] = "destroyed"
        self.assertRaises(Invalid, review.revisions, "merge_group", self.group)

    def test_invalid_sha(self):
        for head in (self.a, "b" * 39, "B" * 40, "main", "x" * 40, self.b + "\n"):
            self.pr["pull_request"]["head"]["sha"] = head
            self.assertRaises(Invalid, review.revisions, "pull_request", self.pr)

    def test_timing_at_limit(self):
        self.assertEqual(self.assess()["decision"], "pass")

    def test_timing_over_limit(self):
        self.new["performance"]["elapsed_ms"] += 1
        self.assertEqual(self.assess()["reasons"], ["elapsed_regression"])

    def test_invalid_threshold(self):
        for percent in (True, -1, 10001, 0.8):
            self.assertRaises(Invalid, self.assess, percent)

    def test_case_mismatch(self):
        self.new["case_sha256"] = "f" * 64
        self.assertRaises(Invalid, self.assess)

    def test_unstable_base(self):
        self.old = load(V9 / "queue/merge_group.json")["matrices"][1]
        self.assertRaises(Invalid, self.assess)

    def test_dirty_checkout(self):
        with patch.object(
            review.subprocess, "check_output", side_effect=[self.a.encode(), b"!! models/extra.sql"]
        ) as git:
            self.assertRaises(Invalid, review.checkout, Path("."), self.a)
            self.assertIn("--ignored", git.call_args.args[0])

    def test_wrong_head(self):
        with patch.object(review.subprocess, "check_output", return_value=self.b.encode()):
            self.assertRaises(Invalid, review.checkout, Path("."), self.a)

    def test_outside_base(self):
        with patch.object(review, "load", return_value=self.pr):
            for case in (Path("../fixture.json"), V9 / "queue/pull_request.json"):
                self.assertRaises(
                    Invalid,
                    review.run,
                    Namespace(event="pull_request", payload=Mock(), summary=None, case=case),
                )
