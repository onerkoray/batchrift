"""Planner, dependency and counterexample regressions."""

import json
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory

import duckdb

from batchrift.case import Invalid, load_case
from batchrift.cli import main
from batchrift.compare import Snapshot
from batchrift.planner import choose, plan
from batchrift.project import stage
from batchrift.reduce import Candidate, same_delta, variants


def example(steps):
    return {
        "model": "result",
        "steps": [{"raw.feed": [[i]]} for i in steps],
        "relations": {"raw.feed": {"mode": "append", "columns": {"t": "INTEGER"}}},
    }


class Planner(unittest.TestCase):
    def test_bounds_connected_and_unique(self):
        for n in [2, 3, 4, 5, 6, 7, 16, 64]:
            for limit in (2, 3, 4, 8, 15, 32):
                chosen = choose(n, {i: set() for i in range(1, n)}, limit, 4)
                self.assertEqual(len(chosen), min(limit, 2 ** (n - 1)))
                self.assertEqual(chosen[0], [])
                seen = {()}
                for p in chosen[1:]:
                    self.assertTrue(all(0 < c < n for c in p))
                    self.assertEqual(p, sorted(set(p)))
                    self.assertNotIn(tuple(p), seen)
                    self.assertTrue(any(tuple(p[:i] + p[i + 1 :]) in seen for i in range(len(p))))
                    seen.add(tuple(p))

    def test_late_uses_historical_peak(self):
        cfg = example([10, 15, 9, 12, 13, 20])
        cfg["watch"] = ["raw.feed.t"]
        plan(cfg, 2)
        self.assertEqual(cfg["planning"]["signals"], {"2": ["late"], "3": ["late"], "4": ["late"]})
        self.assertEqual(cfg["plans"], [[], [3]])

    def test_numeric_strings(self):
        cfg = example(["9", "10", "11", "11", "12", "15"])
        cfg["watch"] = ["raw.feed.t"]
        plan(cfg, 2)
        self.assertEqual(cfg["plans"], [[], [3]])
        self.assertEqual(cfg["planning"]["signals"], {"3": ["tie"]})

    def test_offsets(self):
        cfg = example(["2026-04-01T09:00:00+02:00", "2026-04-01T07:00:00Z"])
        cfg["relations"]["raw.feed"]["columns"]["t"] = "TIMESTAMPTZ"
        cfg["watch"] = ["raw.feed.t"]
        plan(cfg)
        self.assertEqual(cfg["planning"]["signals"], {"1": ["tie"]})

    def test_retry(self):
        cfg = example(range(8))
        cfg["steps"][2] = {}
        plan(cfg, 2)
        self.assertEqual(cfg["plans"], [[], [2]])

    def test_replace(self):
        cfg = example(range(2))
        cfg["relations"]["raw.feed"]["mode"] = "replace"
        plan(cfg, 2)
        self.assertEqual(cfg["planning"]["signals"], {"1": ["replacement"]})

    def test_bad_options(self):
        for changes in (
            {"watch": ["raw.none.t"]},
            {"seed": -1},
            {"seed": True},
            {"budget": 1},
            {"budget": 33},
            {"plans": [[], [1]], "budget": 2},
        ):
            cfg = example(range(8))
            cfg.update(changes)
            self.assertRaises(Invalid, plan, cfg)

    def test_cost(self):
        cfg = example(range(4))
        plan(cfg)
        self.assertEqual(cfg["planning"]["estimated_dbt_runs"], 48)
        self.assertTrue(cfg["planning"]["all_partitions"])

    def test_seed_stability(self):
        a = example(range(64))
        b = example(range(64))
        plan(a, 12, 99)
        plan(b, 12, 99)
        self.assertEqual(a, b)

    def test_automatic_large(self):
        cfg = example(range(64))
        plan(cfg)
        self.assertEqual(len(cfg["plans"]), 8)
        self.assertFalse(cfg["planning"]["all_partitions"])


class OfflinePackages(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.dest = self.base / "out"
        self.root = self.base / "project"
        self.dep = self.root / "dbt_packages" / "metrics"
        (self.dep / "macros").mkdir(parents=True)
        (self.root / "dbt_project.yml").write_text("name: report\n")
        (self.dep / "dbt_project.yml").write_text("name: metrics\n")
        (self.dep / "macros" / "sum.sql").write_text("select 1")
        self.manifest = self.root / "packages.yml"
        self.lock = self.root / "package-lock.yml"
        self.manifest.write_text(
            'packages: [{package: tools/metrics, version: [">=1.0.0","<2.0.0"]}]'
        )
        self.lock.write_text("packages: [{name: metrics, package: tools/metrics, version: 1.3.0}]")

    def test_registry(self):
        (self.dep / "profiles.yml").write_text("unused: true")
        _, _, packages = stage(self.root, self.dest)
        self.assertEqual(packages[0]["locked_version"], "1.3.0")
        self.assertFalse((self.dest / "dbt_packages/metrics/profiles.yml").exists())
        self.assertTrue((self.dest / "dbt_packages/metrics/macros/sum.sql").exists())

    def test_pin_changes(self):
        _, _, packages = stage(self.root, self.dest)
        pins = {"metrics": packages[0]["sha256"]}
        (self.dep / "macros/sum.sql").write_text("select 2")
        self.assertRaises(Invalid, stage, self.root, self.base / "second", pins)

    def test_no_lock(self):
        self.lock.unlink()
        self.assertRaises(Invalid, stage, self.root, self.dest)

    def test_stale_version(self):
        self.lock.write_text("packages: [{package: tools/metrics, version: 2.1.0}]")
        self.assertRaises(Invalid, stage, self.root, self.dest)

    def test_duplicate_dependency(self):
        self.manifest.write_text("packages: [{package: tools/metrics}, {package: tools/metrics}]")
        self.assertRaises(Invalid, stage, self.root, self.dest)

    def test_dependency_name(self):
        (self.dep / "dbt_project.yml").write_text("name: other")
        self.assertRaises(Invalid, stage, self.root, self.dest)

    def test_nested_packages(self):
        helper = self.dep.parent / "helper"
        helper.mkdir()
        (helper / "dbt_project.yml").write_text("name: helper")
        self.lock.write_text(
            "packages: [{package: tools/metrics, version: 1.3.0}, {package: tools/helper, version: 2.0.0}]"
        )
        self.assertRaises(Invalid, stage, self.root, self.dest)
        (self.dep / "packages.yml").write_text(
            "packages: [{package: tools/helper, version: 2.0.0}]"
        )
        self.assertEqual(len(stage(self.root, self.base / "nested")[2]), 2)
        (self.dep / "packages.yml").write_text(
            "packages: [{package: tools/helper, version: 3.0.0}]"
        )
        self.assertRaises(Invalid, stage, self.root, self.base / "stale")

    def test_missing_dependency(self):
        self.dep.rename(self.base / "unused")
        self.assertRaises(Invalid, stage, self.root, self.dest)

    def test_local(self):
        self.lock.unlink()
        self.manifest.unlink()
        self.dep.rename(self.root / "helper")
        (self.root / "dependencies.yml").write_text("packages: [{local: helper}]")
        self.assertEqual(stage(self.root, self.dest)[2][0]["kind"], "local")

    def test_escape(self):
        self.manifest.write_text("packages: [{local: ../helper}]")
        self.assertRaises(Invalid, stage, self.root, self.dest)


class Reduction(unittest.TestCase):
    def test_remapping(self):
        c = Candidate([{}] * 6, (1, 5), 3)
        v = c.remove(0, 2)
        self.assertEqual((v.before, v.after), ((3,), (1, 3)))
        self.assertIsNone(c.remove(0, 3))
        self.assertIsNone(c.remove(3, 6))

    def test_atomic_default(self):
        c = Candidate([{"raw.a": [[1], [2]]}, {"raw.a": [[3]]}], (), 1)
        self.assertEqual(list(variants(c, False)), [])
        self.assertTrue(list(variants(c, True)))
        self.assertEqual(c.size()["rows"], 3)

    def test_no_empty_blocks(self):
        c = Candidate([{"raw.a": [[1]]}, {"raw.a": [[2], [3]]}], (), 1)
        choices = list(variants(c, True))
        self.assertEqual(len(choices), 2)
        self.assertTrue(all(len(s["raw.a"]) >= 1 for v in choices for s in v.steps))

    def test_cut_neighbors_pinned(self):
        c = Candidate(list(range(8)), (), 4)
        for v in variants(c, False):
            self.assertEqual(v.steps[v.cut - 1 : v.cut + 1], [3, 4])

    def test_watch_context(self):
        from batchrift.reduce import watch_context

        cfg = example([10, 20, 12])
        cfg["planning"] = {"watch": ["raw.feed.t"]}
        baseline = Candidate(cfg["steps"], (), 2)
        moved = Candidate([cfg["steps"][0], cfg["steps"][2]], (), 1)
        self.assertNotEqual(watch_context(cfg, baseline), watch_context(cfg, moved))

    def test_same_counts_different_issue(self):
        class Data(Snapshot):
            @property
            def sql(self):
                return self.path

        def data(*xs):
            return Data("(values " + ",".join(f"({x})" for x in xs) + ")", ["INT"], len(xs))

        with duckdb.connect(":memory:") as con:
            first = (data(1, 2, 3), data(1, 2))
            self.assertTrue(same_delta(con, first, (data(1, 3), data(1))))
            self.assertFalse(same_delta(con, first, (data(1, 2), data(1))))
            self.assertFalse(same_delta(con, first, tuple(reversed(first))))

    def test_conflicting_paths(self):
        path = Path(__file__).resolve().parents[1] / "examples/ledger/fixed.json"
        with TemporaryDirectory() as tmp:
            name = str(Path(tmp) / "out.json")
            with redirect_stdout(StringIO()):
                self.assertEqual(
                    main(["check", str(path), "--shrink", name, "--out", name, "--json"]), 2
                )
            self.assertFalse(Path(name).exists())

    def test_bad_pin(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "dbt_project.yml").write_text("name: sample")
            cfg = example([1, 2])
            cfg["package_pins"] = {"x": "wrong"}
            p = root / "input.json"
            p.write_text(json.dumps(cfg))
            self.assertRaises(Invalid, load_case, p)
