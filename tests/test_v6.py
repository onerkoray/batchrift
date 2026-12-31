"""Portability, timing, cache isolation and merge policy regressions."""

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from batchrift.case import Invalid, load_case
from batchrift.dialect import analyze, apply, edits, mask
from batchrift.gate import checked, decide, markdown, policy
from batchrift.history import database
from batchrift.matrix import tasks_for
from batchrift.snapshots import Snapshots, branches, distribute
from batchrift.suggest import change, observed_window

ROOT = Path(__file__).resolve().parents[1]


def report(stem="control"):
    return json.loads((ROOT / "evidence/v6/matrix" / (stem + ".json")).read_text())


class Review(unittest.TestCase):
    def test_mask(self):
        s = """-- interval 3 days
        /* qualify /* try_cast(a as date) */ interval 8 hours */
        select 'interval 3 days', $$qualify$$, "qualify", {{ 'interval 5 days' }}
        from {{ ref('m') }} where t > interval 4 days"""
        self.assertEqual([e[2] for e in edits(s)], ["interval"])
        text, refs = mask(s)
        self.assertEqual(len(text), len(s))
        self.assertEqual(refs[0][1], "m")

    def test_unclosed_comment(self):
        with self.assertRaises(Invalid):
            mask("/* select 1")

    def test_dynamic(self):
        self.assertEqual(next(edits("select * from {{ ref(var('x')) }}"))[2], "dynamic_ref")

    def test_try(self):
        typed = list(edits("select try_cast(x as date), try_cast(y as boolean)"))
        self.assertIn("pg_input_is_valid", typed[0][-1])
        self.assertIsNone(typed[1][-1])

    def test_nested_round(self):
        s = "select round(x / nullif(y, 0), 4)"
        self.assertEqual(
            next(edits(s))[-1], "round((x / nullif(y, 0))::numeric, 4)::double precision"
        )

    def test_division_opt_in(self):
        s = "case when y > 0 then t.x / t.y else null end"
        self.assertIsNone(next(edits(s))[-1])
        self.assertIn("double precision", next(edits(s, True))[-1])
        self.assertIsNone(next(edits("select x / y + z", True))[-1])

    def test_scope_and_tamper(self):
        with TemporaryDirectory() as folder:
            f = Path(folder)
            (f / "dbt_project.yml").write_text("name: unit\n")
            root = f / "models"
            root.mkdir()
            (root / "m.sql").write_text("select * from {{ ref('p') }}")
            (root / "p.sql").write_text("select interval 2 days")
            (root / "other.sql").write_text("select interval 5 days")
            plan, changes = analyze(f, "abc", "m")
            self.assertEqual(plan["models"], ["m", "p"])
            self.assertEqual(list(changes), [root / "p.sql"])
            with self.assertRaises(Invalid):
                apply(f, "abc", "m", dict(plan, outputs={}))
            self.assertEqual((root / "p.sql").read_text(), "select interval 2 days")


class Cache(unittest.TestCase):
    def setUp(self):
        self.tasks = tasks_for(dict(steps=range(4), plans=[[], [1], [1, 2], [1, 2, 3], [2]]))

    def test_branches(self):
        self.assertEqual(branches(self.tasks), {(1,), (1, 2)})

    def test_affinity(self):
        bins = distribute(self.tasks, 4, True)
        self.assertEqual(sum(len(group) for group in bins), len(self.tasks))
        self.assertTrue(any({"plan-1", "plan-2", "plan-3"} <= {t["id"] for t in g} for g in bins))

    def test_isolation_and_longest_prefix(self):
        cache = Snapshots({"cfg": {"cache": True}, "tasks": self.tasks, "engine": "duckdb"})
        with patch.object(cache, "clone"):
            cache.save(self.tasks[-2], 0, "a", [1])
            cache.save(self.tasks[-2], 0, "a", [1, 2])
            self.assertEqual(cache.begin(self.tasks[-3], 0, "b"), [1, 2])
            self.assertEqual(cache.begin(self.tasks[-3], 1, "c"), [])
            self.assertEqual(cache.begin(self.tasks[0], 0, "d"), [])
            self.assertEqual(cache.skipped, 2)

    def test_no_cache(self):
        cache = Snapshots({"cfg": {}, "tasks": self.tasks, "engine": "duckdb"})
        with patch.object(cache, "clone") as fn:
            self.assertEqual(cache.begin(self.tasks[-1], 0, "x"), [])
            fn.assert_not_called()

    def test_actual_cache_equivalence(self):
        a, b = report("payment-independent"), report("payment-cache")
        for d in (a, b):
            checked(d)
            d.pop("performance")
            d.pop("dbt_runs")
        self.assertEqual(a, b)


class Windows(unittest.TestCase):
    def setUp(self):
        self.cfg, _ = load_case(
            ROOT / "validation/fixtures/payments-12.json", ROOT / "examples/division"
        )
        self.field = "raw.payments.created_at"

    def test_lag(self):
        self.assertEqual(observed_window(self.cfg, self.field, "days"), 12)
        self.assertEqual(observed_window(self.cfg, self.field, "hour"), 288)

    def test_partial_day(self):
        self.cfg["steps"][0]["raw.payments"][0][-1] = "2026-01-20T00:00:00.001"
        self.assertEqual(observed_window(self.cfg, self.field, "day"), 13)

    def test_null(self):
        self.cfg["steps"][1]["raw.payments"][0][-1] = None
        with self.assertRaises(Invalid):
            observed_window(self.cfg, self.field, "days")

    def test_replace(self):
        self.cfg["relations"]["raw.payments"]["mode"] = "replace"
        with self.assertRaises(Invalid):
            observed_window(self.cfg, self.field, "days")

    def test_no_widening(self):
        with self.assertRaises(Invalid):
            change(
                "max(t) - interval '12 days'", "bounded_lookback", cfg=self.cfg, field=self.field
            )


class Merge(unittest.TestCase):
    def test_unknown_policy(self):
        for settings in (
            {"require_piar": False},
            {"allow_candidate": 1},
            {"max_elapsed_ms": 0},
            {"min_plans": True},
        ):
            with self.assertRaises(Invalid):
                policy(settings)

    def test_selective_review(self):
        r = report("late-measured")
        self.assertEqual(decide(r, {})["decision"], "block")
        self.assertEqual(decide(r, {"allow_candidate": True})["decision"], "pass")
        self.assertEqual(
            decide(report("late-probe"), {"allow_candidate": True})["decision"], "block"
        )

    def test_parity_does_not_exempt_loss(self):
        d = decide(report("payment-cache"), {})
        self.assertEqual(d["parity"], "equal")
        self.assertIn("result_sensitive", d["reasons"])

    def test_missing_pair(self):
        d = report()
        d["comparisons"].pop()
        with self.assertRaises(Invalid):
            checked(d)

    def test_inconsistent_count(self):
        d = report("payment-cache")
        d["performance"]["engines"]["postgres"]["hits"] = 0
        with self.assertRaises(Invalid):
            checked(d)

    def test_fake_success(self):
        with self.assertRaises(Invalid):
            checked(dict(report("industrial"), verdict="stable"))

    def test_regression_inclusive(self):
        a, b = report(), report()
        a["performance"]["elapsed_ms"] = 120
        b["performance"]["elapsed_ms"] = 100
        self.assertEqual(decide(a, {"max_regression_percent": 20}, b)["decision"], "pass")
        self.assertEqual(decide(a, {"max_regression_percent": 19}, b)["decision"], "block")
        self.assertEqual(decide(a, {"max_elapsed_ms": 119})["decision"], "block")

    def test_wrong_reference(self):
        with self.assertRaises(Invalid):
            decide(report(), {"max_regression_percent": 15}, report("late-measured"))

    def test_comment(self):
        x = markdown(decide(dict(report(), sql="secret"), {}))
        self.assertIn("PASS", x)
        self.assertNotIn("secret", x)

    def test_label(self):
        with TemporaryDirectory() as d:
            path = Path(d) / "runs.sqlite"
            with self.assertRaises(Invalid):
                database(path, [report()], "<tag>")
            a = database(path, [report()], "Division", "Example")
            self.assertEqual(a[0]["project_label"], "Division")
            self.assertEqual(a[0]["elapsed_ms"], report()["performance"]["elapsed_ms"])
