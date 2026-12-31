"""Regression tests for graph observation, typed bulk loading and offline exports."""

import json
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory

import duckdb

from batchrift.case import Invalid
from batchrift.cli import main
from batchrift.export import generate, read, render
from batchrift.graph import Graph, first
from batchrift.worker import apply, prepare

ROOT = Path(__file__).resolve().parents[1]
BRANCH = ROOT / "evidence/branch/branch.json"


def dag(**parents):
    return {k: {"parents": list(v)} for k, v in parents.items()}


class Lineage(unittest.TestCase):
    def test_parent_first(self):
        self.assertEqual(first(dag(a="", b="a", c="b"), {"a", "b", "c"}), ["a"])

    def test_transitive(self):
        self.assertEqual(first(dag(a="", b="a", c="b"), {"a", "c"}), ["a"])

    def test_both_branches(self):
        self.assertEqual(first(dag(a="", b="a", c="a", d="bc"), {"b", "c", "d"}), ["b", "c"])

    def test_cycle(self):
        self.assertRaises(Invalid, first, dag(a="b", b="a"), set())

    def test_gap(self):
        self.assertRaises(Invalid, first, dag(b="a"), {"b"})

    def test_stable(self):
        self.assertEqual(Graph("a").report()["verdict"], "stable")

    def test_tie_break(self):
        g = Graph("x")
        g.records = [
            dict(kind=kind, through=step, first=["x"], models={})
            for kind, step in [("unsplit", 4), ("refresh", 2), ("neighbor", 2)]
        ]
        self.assertEqual(g.report()["first_difference"]["kind"], "neighbor")

    def test_hidden(self):
        d = read(ROOT / "evidence/branch/masked.json")
        self.assertEqual(d["target_verdict"], "stable")
        self.assertEqual(d["verdict"], "sensitive")
        self.assertEqual(d["dag"]["first_difference"]["first"], ["model.branch.accepted"])

    def test_propagation(self):
        d = read(BRANCH)
        self.assertEqual(d["dag"]["first_difference"]["first"], ["model.branch.accepted"])
        self.assertEqual(d["target_verdict"], "sensitive")


class Bulk(unittest.TestCase):
    def load(self, rows):
        cfg = {
            "relations": {
                "raw.data": {"columns": {"id": "INTEGER", "memo": "VARCHAR"}, "mode": "append"}
            },
            "steps": [{"raw.data": rows}],
        }
        with duckdb.connect() as c:
            prepare(c, cfg)
            apply(c, cfg, 0, 1)
            return c.execute("select * from raw.data order by id").fetchall()

    def test_quotes_newlines_empty_null(self):
        values = [None, "", "", "\n", "x,y", 'a"b', "NULL", "007", "z\r\nx", "a\x00b"] * 20
        self.assertEqual(
            self.load([[str(n), v] for n, v in enumerate(values)]), list(enumerate(values))
        )

    def test_cast_failure_cleanup(self):
        before = set(Path.cwd().glob("input_*.csv"))
        self.assertRaises(duckdb.Error, self.load, [["bad", "1"]] * 128)
        self.assertEqual(set(Path.cwd().glob("input_*.csv")), before)

    def test_threshold(self):
        for size in [127, 128, 129]:
            self.assertEqual(self.load([["1", None]] * size), [(1, None)] * size)


class Export(unittest.TestCase):
    def test_payload(self):
        report = read(BRANCH)
        report["model"] = "</script><script>malicious()</script>"
        self.assertNotIn(report["model"], render([report]))

    def test_invalid_digest(self):
        d = read(BRANCH)
        d["case_sha256"] = "bad"
        self.assertRaises(Invalid, generate, d)

    def test_guard_is_safe(self):
        d = read(BRANCH)
        d["model"] = "sentinel"
        code = generate(d)
        self.assertNotIn("sentinel", code)
        compile(code, "generated", "exec")

    def test_smart_flags(self):
        d = read(ROOT / "evidence/payments-smart.json")
        code = generate(d)
        self.assertIn("--budget", code)
        self.assertIn("--seed", code)

    def test_no_overwrite(self):
        with TemporaryDirectory() as tmp, redirect_stdout(StringIO()), redirect_stderr(StringIO()):
            path = Path(tmp) / "report.html"
            cmd = ["report", str(BRANCH), "--out", str(path)]
            self.assertEqual(main(cmd), 0)
            self.assertEqual(main(cmd), 2)
            self.assertIn("Model explorer", path.read_text())

    def test_reject_invalid(self):
        with TemporaryDirectory() as tmp:
            f = Path(tmp) / "input.json"
            f.write_text(json.dumps({"format": "batchrift.check/3"}))
            self.assertRaises(Invalid, read, f)
