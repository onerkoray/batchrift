"""Compiled SQL, independent prefix reuse and local job-summary regressions."""

import json
import os
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import duckdb

from batchrift.analysis import Compiled, delta, diagnose, structure
from batchrift.case import Invalid, schedules
from batchrift.cli import main
from batchrift.github import publish
from batchrift.prefix import Prefixes, configure


class SQL(unittest.TestCase):
    def setUp(self):
        self.db = duckdb.connect(":memory:", config={"threads": 1})
        self.addCleanup(self.db.close)

    def sql(self, text):
        return structure(self.db, text)

    def test_comments_and_literals(self):
        x = self.sql("SELECT 'max(t) - interval' as x")
        y = self.sql("/* qualify row_number() */ select   'max(t) - interval' as x; -- ignore")
        self.assertEqual(x, y)
        self.assertEqual(x["features"], {})
        self.assertNotIn("interval", json.dumps(x))

    def test_literals_change(self):
        d = delta(self.sql("select 1 as id"), self.sql("select 2 as id"))
        self.assertTrue(d["changed"])
        self.assertEqual(d["changed_clauses"], ["select_list"])

    def test_intervals(self):
        for unit in ("48 hours", "'7 days'"):
            x = self.sql(
                f"select * from t where ts >= (select max(ts) - interval {unit} from target)"
            )
            self.assertEqual(x["features"]["bounded_lookback"], 1)

    def test_filter(self):
        x = self.sql("select * from t where seq > (select max(seq) from prev)")
        self.assertEqual(x["features"]["strict_max_filter"], 1)
        self.assertNotIn("strict_max_filter", self.sql("select * from t where seq > 0")["features"])

    def test_qualify(self):
        x = self.sql("select 1 qualify row_number() over ()=1")
        self.assertEqual(x["features"]["qualify_row_number"], 1)

    def test_invalid_or_multiple(self):
        for text in ("", "SELECT {{ x }}", "drop table x", "select 1;select 2"):
            self.assertRaises(Invalid, self.sql, text)

    def test_no_execution(self):
        self.sql("select * from missing_table")
        self.assertEqual(self.db.execute("show tables").fetchall(), [])

    def test_branch_variation(self):
        c = Compiled()
        for phase in c.phases:
            c.record(self.db, phase, "select 1")
        c.record(self.db, "initial", "select 2")
        self.assertEqual(c.report()["status"], "variable")

    def test_no_compiled_sql(self):
        c = Compiled()
        c.record(self.db, "refresh", None)
        self.assertEqual(c.report(), {"status": "unavailable"})

    def test_cli(self):
        with TemporaryDirectory() as d:
            f = Path(d) / "query.sql"
            f.write_text("select 'sentinel'")
            buf = StringIO()
            with redirect_stdout(buf):
                self.assertEqual(main(["sql-diff", str(f), str(f)]), 0)
            self.assertFalse(json.loads(buf.getvalue())["changed"])
            self.assertNotIn("sentinel", buf.getvalue())
            f.write_text("select from")
            with redirect_stdout(StringIO()):
                self.assertEqual(main(["sql-diff", str(f), str(f)]), 2)


class Cause(unittest.TestCase):
    def run_case(self, schema=True, lower=True, available=True):
        diff = {"schema_equal": schema, "equal": False, "left_only": int(lower), "right_only": 0}
        edge = {
            "without": [],
            "with": [2],
            "after_step": 2,
            "comparisons": [{"through": 4, "diff": diff}],
        }
        info = {
            "changed": True,
            "initial_matches_refresh": available,
            "feature_delta": {"bounded_lookback": 1, "lower_bound": 1},
        }
        return diagnose(info, [edge], [], "sensitive", {"2": ["late"]})

    def test_pattern(self):
        diag = self.run_case()
        self.assertEqual(diag["pattern"], "bounded_lookback")
        self.assertEqual(diag["status"], "hypothesis")
        self.assertEqual(diag["witness"]["signals"], ["late"])

    def test_schema(self):
        self.assertEqual(self.run_case(schema=False)["status"], "observed")

    def test_no_assumption(self):
        for kwargs in [{"lower": False}, {"available": False}]:
            self.assertEqual(self.run_case(**kwargs)["pattern"], "unclassified")

    def test_stable(self):
        self.assertEqual(diagnose({}, [], [], "stable", {}), {"status": "no_difference"})

    def test_refresh_only(self):
        trial = {
            "cuts": [1],
            "checkpoints": [{"through": 2, "vs_refresh": {"schema_equal": True, "equal": False}}],
        }
        self.assertEqual(
            diagnose({}, [], [trial], "mismatch", {})["witness"]["comparison"], "refresh"
        )


class Reuse(unittest.TestCase):
    def test_costs(self):
        for n in range(2, 6):
            plans = schedules(n)
            for enabled in (True, False):
                cost = 2 * (n + sum(len(p) + 1 for p in plans))
                cfg = {"planning": {"estimated_dbt_runs": cost}, "plans": plans}
                configure(cfg, enabled)
                self.assertEqual(
                    cfg["planning"]["estimated_dbt_runs"], 2 * (n + 2**n - 1) if enabled else cost
                )

    def test_prefix_history_and_copies(self):
        with TemporaryDirectory() as d:
            f = Path(d) / "lab.duckdb"
            cache = Prefixes(Path(d) / "a", [[1, 2], [1, 2, 3], [2, 3]])
            f.write_bytes(b"original")
            points = {1: "first", 2: "second"}
            cache.save((1, 2), f, points)
            f.write_bytes(b"changed")
            self.assertEqual(cache.restore([2, 3], f), {})
            self.assertEqual(cache.restore([1, 2, 3], f), points)
            self.assertEqual(f.read_bytes(), b"original")
            self.assertEqual(Prefixes(Path(d) / "b", [[1, 2], [1, 2, 3]]).restore([1, 2], f), {})

    def test_active_log(self):
        with TemporaryDirectory() as d:
            f = Path(d) / "lab.duckdb"
            Path(str(f) + ".wal").touch()
            self.assertRaises(Invalid, Prefixes(Path(d) / "p", [[1], [1, 2]]).save, (1,), f, {})


class Actions(unittest.TestCase):
    def test_missing_env(self):
        with patch.dict(os.environ, {}, clear=True), redirect_stderr(StringIO()):
            self.assertEqual(main(["check", "bad.json", "--github"]), 2)

    def test_bad_case(self):
        with TemporaryDirectory() as d:
            f = Path(d) / "job.md"
            with (
                patch.dict(os.environ, GITHUB_STEP_SUMMARY=str(f)),
                redirect_stdout(StringIO()) as out,
                redirect_stderr(StringIO()),
            ):
                self.assertEqual(main(["check", "missing.json", "--github"]), 2)
            self.assertIn("::error", out.getvalue())
            self.assertIn("inconclusive", f.read_text())

    def test_summary(self):
        with TemporaryDirectory() as d:
            f = Path(d) / "job.md"
            with redirect_stdout(StringIO()) as out:
                for result in ["stable", "mismatch", "sensitive"]:
                    publish(
                        f,
                        {
                            "model": "private",
                            "verdict": result,
                            "summary": dict.fromkeys(
                                [
                                    "tested_plans",
                                    "possible_plans",
                                    "plans_differing_from_refresh",
                                    "changed_pairs",
                                    "neighbor_pairs",
                                    "dbt_runs",
                                ],
                                2,
                            ),
                            "planning": {"all_partitions": False},
                            "diagnosis": {"status": "unclassified"},
                        },
                    )
            self.assertEqual(f.read_text().count("## BatchRift"), 3)
            self.assertNotIn("private", f.read_text() + out.getvalue())
            self.assertEqual(out.getvalue().count("::error"), 2)
            self.assertIn("::notice", out.getvalue())
