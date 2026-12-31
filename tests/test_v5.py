"""Regression coverage for local cross-engine checks and summary storage."""

import datetime as dt
import json
import sqlite3
import unittest
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock

from batchrift.case import Invalid
from batchrift.history import append, database, record
from batchrift.matrix import assess, diff, tasks_for
from batchrift.portable import family, read, scalar
from batchrift.suggest import apply_candidate, candidate, change

ROOT = Path(__file__).resolve().parents[1]
SQL = "select max(t) - interval '7 days' from raw.data"
RULE = "bounded_lookback"


def report():
    return json.loads((ROOT / "evidence/v5/matrix/payment-original.json").read_text())


class Comparison(unittest.TestCase):
    def test_exact_decimal(self):
        self.assertEqual(
            scalar(Decimal("123456789012345678901234567890.00100")),
            "123456789012345678901234567890.001",
        )
        self.assertEqual(scalar(Decimal("-0.0")), "0")

    def test_timestamps(self):
        self.assertEqual(
            scalar(dt.datetime.fromisoformat("2026-01-02T02:00:00+02:00")),
            "2026-01-02T00:00:00+00:00",
        )
        self.assertEqual(scalar(dt.date(2026, 1, 2)), "2026-01-02")

    def test_invalid_values(self):
        for val in [float("inf"), float("nan"), Decimal("Infinity"), b"x"]:
            with self.assertRaises(Invalid):
                scalar(val)

    def test_types(self):
        self.assertEqual(family(1700, True), family("DECIMAL(20,4)", False))
        self.assertNotEqual(family(23, True), family("BIGINT", False))
        with self.assertRaises(Invalid):
            family(1234567, True)

    def test_duplicate_key(self):
        cur = Mock(description=[("id", 23)])
        cur.fetchall.return_value = [(2,), (2,)]
        with self.assertRaises(Invalid):
            read(cur, "t", True, keys=["id"])

    def test_bag(self):
        a = {"columns": ["x"], "rows": ["a", "a", "b"]}
        b = {"columns": ["x"], "rows": ["a", "b", "b"]}
        self.assertEqual(diff(a, b)["left_only"], 1)
        self.assertEqual(diff(a, b)["right_only"], 1)
        b["columns"] = ["y"]
        self.assertIsNone(diff(a, b)["left_only"])
        self.assertEqual(diff(a, b)["schema_changes"][0]["position"], 1)

    def test_refresh_planning(self):
        items = tasks_for({"steps": [1, 2, 3, 4], "plans": [[], [2], [2, 3]]})
        self.assertEqual([v["ends"] for v in items], [[2], [3], [4], [4], [2, 4], [2, 3, 4]])

    def test_engine_agreement_can_hide_batch_loss(self):
        tasks = report()["tasks"]
        a = {"rows": ["a"], "columns": ["x"]}
        b = {"rows": ["a", "b"], "columns": ["x"]}
        bad = {"refresh-1": [a], "refresh-2": [b], "plan-0": [b], "plan-1": [a, a]}
        good = {**bad, "plan-1": [a, b]}
        result = assess(tasks, {"duckdb": bad, "postgres": bad})
        self.assertEqual((result["verdict"], result["parity"]), ("sensitive", "equal"))
        self.assertEqual(assess(tasks, {"duckdb": bad, "postgres": good})["verdict"], "different")
        self.assertEqual(assess(tasks, {"postgres": good})["parity"], "not_requested")


class Proposals(unittest.TestCase):
    def test_window(self):
        new, hint = change("-- " + SQL + "\n" + SQL, RULE)
        self.assertEqual(new.count("8 days"), 1)
        self.assertEqual(hint["line"], 2)

    def test_ambiguous_or_inactive(self):
        for s in (
            "/* " + SQL + " */",
            SQL + "\n" + SQL,
            "{# " + SQL + " #}",
            "select 'max(t) - interval 4 hours'",
        ):
            with self.assertRaises(Invalid):
                change(s, RULE)

    def test_cursor(self):
        s = "where stamp > (select max(stamp) from {{ this }})"
        self.assertEqual(change(s, "strict_max_filter", "id")[0], s.replace("stamp", "id"))
        for val in (None, "STAMP", "id)"):
            with self.assertRaises(Invalid):
                change(s, "strict_max_filter", val)

    def test_proposal_binding(self):
        with TemporaryDirectory() as f:
            root = Path(f)
            p = root / "target.sql"
            p.write_text(SQL)
            item, _, edited = candidate(root, "target", "case", "project", RULE)
            cfg = {"model": "target", "digest": "case"}
            for key in (
                "case_sha256",
                "project_sha256",
                "after",
                "candidate_sql_sha256",
                "original_sql_sha256",
            ):
                with self.assertRaises(Invalid):
                    apply_candidate(root, cfg, "project", {**item, key: "other"})
                self.assertEqual(p.read_text(), SQL)
            apply_candidate(root, cfg, "project", item)
            self.assertEqual(p.read_text(), edited)
            with self.assertRaises(Invalid):
                apply_candidate(root, cfg, "project", item)


class History(unittest.TestCase):
    def test_import_compatibility(self):
        data = json.loads((ROOT / "evidence/payments-reduced.json").read_text())
        self.assertEqual(record(data)["case"], record(report())["case"])
        self.assertEqual(record(data)["mode"], "graph")

    def test_store_summary_only(self):
        with TemporaryDirectory() as folder:
            p = Path(folder) / "runs.sqlite"
            append(p, dict(report(), sql="private-value"))
            append(p, report())
            self.assertEqual([r["id"] for r in database(p)], [1, 2])
            self.assertNotIn(b"private-value", p.read_bytes())

    def test_wrong_database(self):
        with TemporaryDirectory() as folder:
            p = Path(folder) / "other.db"
            conn = sqlite3.connect(p)
            conn.execute("create table unrelated (v)")
            conn.close()
            with self.assertRaises(Invalid):
                append(p, report())

    def test_corrupt_parity(self):
        with self.assertRaises(Invalid):
            record(dict(report(), parity="different"))
