"""Streaming equivalence, historical regression and change-impact tests."""

import copy
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import duckdb

from batchrift.case import Invalid
from batchrift.gate import checked, decide
from batchrift.history import database
from batchrift.impact import determine, select_cases
from batchrift.matrix import diff
from batchrift.portable import read
from batchrift.stream import identical, snapshot
from batchrift.trend import assess, threshold

ROOT = Path(__file__).resolve().parents[1]


class Streams(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = tmp.name
        self.con = duckdb.connect(config={"threads": 1})
        self.addCleanup(self.con.close)

    def snap(self, name, keys=(), ignore=(), batch=2):
        return snapshot(self.con, name, False, self.root, batch, ignore, keys)

    def test_numeric_order(self):
        self.con.execute(
            "create table a as select * from (values (-11),(10),(2),(null),(2)) t(n);create table b as select * from (values (2),(10),(-11),(null),(3)) t(n)"
        )
        a, b = self.snap("a"), self.snap("b")
        self.assertEqual(diff(a, b)["left_only"], 1)
        self.assertEqual(diff(a, b)["right_only"], 1)
        self.assertEqual(a["encoding"], "integer")
        self.assertFalse(identical(a, b))

    def test_empty(self):
        self.con.execute("create table t(a int, b varchar)")
        a, b = self.snap("t"), self.snap("t")
        self.assertTrue(identical(a, b))
        self.assertEqual(a["count"], 0)

    def test_mixed_bag(self):
        self.con.execute(
            "create table a(id bigint, txt varchar, amount decimal(10,3)); create table b as from a"
        )
        data = [(1, "a\nx", 1.25), (2, "", None), (3, "😀", 4.5), (4, None, 0), (2, "", None)]
        self.con.executemany("insert into a values (?,?,?)", data)
        self.con.executemany("insert into b values (?,?,?)", data[::-1])
        self.assertTrue(identical(self.snap("a", batch=1), self.snap("b")))
        self.con.execute("delete from b where id=2")
        self.assertEqual(
            diff(self.snap("a"), self.snap("b")),
            diff(read(self.con, "a", False), read(self.con, "b", False)),
        )
        self.assertEqual(diff(self.snap("a"), self.snap("b"))["left_only"], 2)

    def test_key_across_chunks(self):
        self.con.execute(
            "create table a as select * from (values (1,'a'),(2,'b'),(1,'c')) t(id,txt)"
        )
        with self.assertRaises(Invalid):
            self.snap("a", ["id"], batch=1)

    def test_null_key(self):
        self.con.execute("create table a as select null::int as id")
        with self.assertRaises(Invalid):
            self.snap("a", ["id"])

    def test_composite_duplicate(self):
        self.con.execute("create table a as select 1 as a, 2 as b from range(2)")
        with self.assertRaises(Invalid):
            self.snap("a", ["a", "b"])

    def test_schema(self):
        self.con.execute("create table a(i integer); create table b(i bigint)")
        d = diff(self.snap("a"), self.snap("b"))
        self.assertIsNone(d["left_only"])
        self.assertFalse(d["schema_equal"])

    def test_ignored(self):
        self.con.execute(
            "create table a as select 1 as id,'a' as tag;create table b as select 1 as id,'b' as tag"
        )
        self.assertTrue(identical(self.snap("a", ignore=["tag"]), self.snap("b", ignore=["tag"])))

    def test_duplicate_same_bag(self):
        self.con.execute(
            "create table a as select i%4 as x from range(77) r(i);create table b as select * from a order by x desc"
        )
        self.assertTrue(diff(self.snap("a"), self.snap("b"))["equal"])

    def test_large_block_tail(self):
        self.con.execute(
            "create table a as select repeat('z',1100000) as a;create table b as select repeat('z',1099999)||'y' as a"
        )
        self.assertFalse(identical(self.snap("a"), self.snap("b")))


def timed(ms):
    data = json.loads((ROOT / "evidence/v6/matrix/control.json").read_text())
    data["version"] = "0.7.0"
    data["performance"]["elapsed_ms"] = ms
    return data


class Trend(unittest.TestCase):
    def setUp(self):
        self.rows = [checked(timed(n)) for n in (980, 1000, 1020, 990, 50000)]

    def test_robust_limit(self):
        self.assertEqual(
            threshold([980, 1000, 1020, 990, 50000], 20, 0),
            dict(median_ms=1000, mad_ms=20, limit_ms=1200),
        )

    def test_threshold_equality(self):
        self.assertEqual(assess(checked(timed(1200)), self.rows, floor_ms=0)["decision"], "pass")
        self.assertEqual(assess(checked(timed(1201)), self.rows, floor_ms=0)["decision"], "block")

    def test_noise_band(self):
        self.assertEqual(threshold([100, 150, 200], 5, 1)["limit_ms"], 300)

    def test_current_excluded(self):
        with self.assertRaises(Invalid):
            assess(self.rows[0], self.rows[:3])

    def test_dedup(self):
        with self.assertRaises(Invalid):
            assess(self.rows[0], self.rows[1:2] * 6)

    def test_worker_change(self):
        with self.assertRaises(Invalid):
            assess(checked(dict(timed(1100), workers=1)), self.rows)

    def test_version_change(self):
        r = timed(1100)
        r["versions"]["postgres"]["database"] = "180007"
        with self.assertRaises(Invalid):
            assess(checked(r), self.rows)

    def test_stream_change(self):
        r = dict(
            timed(1100), stream={"chunk_rows": 50, "encodings": ["integer"], "observed_rows": 16}
        )
        with self.assertRaises(Invalid):
            assess(checked(r), self.rows)
        with self.assertRaises(Invalid):
            decide(r, {"max_regression_percent": 20}, timed(900))

    def test_project_label(self):
        r = checked(dict(timed(1100), project_sha256="e" * 64))
        with self.assertRaises(Invalid):
            assess(r, self.rows)
        self.assertEqual(
            assess(r, [dict(x, project_label="sample") for x in self.rows], label="sample")[
                "decision"
            ],
            "pass",
        )

    def test_invalid_history_is_atomic(self):
        invalid = timed(2000)
        invalid["comparisons"].pop()
        with TemporaryDirectory() as d:
            path = Path(d) / "runs.db"
            with self.assertRaises(Invalid):
                database(path, [timed(1000), invalid])
            self.assertFalse(path.exists())

    def test_false_row_count(self):
        with self.assertRaises(Invalid):
            checked(
                dict(
                    timed(2000),
                    stream=dict(chunk_rows=1000, encodings=["integer"], observed_rows=0),
                )
            )

    def test_sqlite_round_trip(self):
        with TemporaryDirectory() as d:
            path = Path(d) / "results.db"
            database(path, [timed(i) for i in range(1000, 1007)])
            self.assertEqual(assess(checked(timed(5000)), database(path), window=3)["samples"], 3)


def manifest():
    doc = {"metadata": {"project_name": "demo"}, "nodes": {}, "macros": {}}
    for name, parents in [("a", []), ("b", ["a"]), ("c", ["b"]), ("other", [])]:
        uid = "model.demo." + name
        doc["nodes"][uid] = dict(
            unique_id=uid,
            resource_type="model",
            name=name,
            package_name="demo",
            original_file_path=f"models/{name}.sql",
            raw_code="select 1",
            config=dict(materialized="incremental" if name == "c" else "view"),
            depends_on=dict(nodes=["model.demo." + k for k in parents], macros=[]),
        )
    return doc


class Impact(unittest.TestCase):
    def setUp(self):
        self.doc = manifest()

    def test_descendants(self):
        x = determine(self.doc, ["models/a.sql"])
        self.assertEqual(x["selected_models"], ["a", "b", "c"])
        self.assertEqual(x["incremental_models"], ["c"])
        self.assertEqual(x["max_depth"], 2)

    def test_patch(self):
        self.doc["nodes"]["model.demo.b"]["patch_path"] = "demo://models/contracts.yml"
        self.assertEqual(
            determine(self.doc, ["models/contracts.yml"])["selected_models"], ["b", "c"]
        )

    def test_removed(self):
        old = copy.deepcopy(self.doc)
        del self.doc["nodes"]["model.demo.a"]
        self.doc["nodes"]["model.demo.b"]["depends_on"]["nodes"] = []
        x = determine(self.doc, [], old)
        self.assertEqual((x["removed_resources"], x["selected_models"]), (1, ["b", "c"]))

    def test_identical(self):
        self.assertEqual(determine(self.doc, [], self.doc)["selected_models"], [])

    def test_global(self):
        for change in ["dbt_project.yml", "unknown.sql"]:
            x = determine(self.doc, [change])
            self.assertTrue(x["fallback_all"])
            self.assertEqual(len(x["selected_models"]), 4)

    def test_traversal(self):
        with self.assertRaises(Invalid):
            determine(self.doc, ["../x"])

    def test_base_conflict(self):
        with self.assertRaises(Invalid):
            determine(self.doc, [], dict(self.doc, metadata={"project_name": "different"}))

    def test_macros(self):
        uid = "macro.demo.calc"
        self.doc["macros"][uid] = dict(
            unique_id=uid,
            resource_type="macro",
            name="calc",
            package_name="demo",
            original_file_path="macros/calc.sql",
        )
        self.doc["nodes"]["model.demo.b"]["depends_on"]["macros"] = [uid]
        self.assertEqual(determine(self.doc, ["macros/calc.sql"])["selected_models"], ["b", "c"])

    def test_invalid_case_does_not_cover(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "empty.json").write_text(
                json.dumps({"model": "c", "relations": {}, "steps": []})
            )
            with self.assertRaises(Invalid):
                select_cases(determine(self.doc, ["models/a.sql"]), root)

    def test_case_selection(self):
        result = determine(self.doc, ["models/a.sql"])
        with TemporaryDirectory() as f:
            root = Path(f)
            select_cases(result, root)
            self.assertEqual(result["uncovered"], ["c"])
            (root / "test.json").write_text(
                json.dumps(
                    dict(
                        model="c",
                        relations={"raw.t": {"columns": {"id": "INTEGER"}}},
                        steps=[{"raw.t": [[1]]}, {"raw.t": [[2]]}],
                    )
                )
            )
            select_cases(result, root)
            self.assertEqual(result["selected_cases"], ["test.json"])
