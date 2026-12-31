import io
import json
import os
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory

import duckdb

from batchrift.case import Invalid, datatype, load_case, schedules
from batchrift.cli import main
from batchrift.compare import compare, snapshot
from batchrift.project import stage
from batchrift.worker import apply, prepare


class Scratch(unittest.TestCase):
    def setUp(self):
        d = TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.root = Path(d.name).resolve()
        prev = Path.cwd()
        os.chdir(self.root)
        self.addCleanup(os.chdir, prev)
        self.con = duckdb.connect(":memory:")
        self.addCleanup(self.con.close)
        self.project = self.root / "dbt_project.yml"
        self.project.write_text("name: tests\n")
        self.path = self.root / "case.json"
        self.cfg = {
            "model": "x",
            "relations": {"raw.items": {"columns": {"k": "integer", "v": "varchar"}}},
            "steps": [{"raw.items": [[1, "hello"]]}, {"raw.items": [[2, None]]}],
        }

    def load(self):
        self.path.write_text(json.dumps(self.cfg))
        return load_case(self.path)[0]


class Contract(Scratch):
    def test_enumeration(self):
        for i in range(2, 6):
            self.assertEqual(len({tuple(p) for p in schedules(i)}), 2 ** (i - 1))
        self.assertRaises(Invalid, schedules, 6)

    def test_partial(self):
        self.assertEqual(schedules(8, [[1, 7], [], [3]]), [[], [3], [1, 7]])
        for bad in [[[], []], [[1], [2]], [[], [2, 1]], [[], [1, 1]], [[], [True]], [[], [8]]]:
            with self.subTest(bad=bad):
                self.assertRaises(Invalid, schedules, 8, bad)

    def test_reserved_names_and_types(self):
        self.assertEqual(datatype("decimal(38, 18)"), "DECIMAL(38,18)")
        for bad in ["decimal(5,9)", "decimal(39,0)", "VARCHAR INVALID", "integer, x integer"]:
            self.assertRaises(Invalid, datatype, bad)
        self.cfg["model"] = "model-*"
        self.assertRaises(Invalid, self.load)

    def test_unknown_field(self):
        self.cfg["step"] = []
        self.assertRaises(Invalid, self.load)

    def test_duplicate_field(self):
        self.path.write_text('{"model":"x","model":"y"}')
        self.assertRaises(Invalid, load_case, self.path)

    def test_key_ignore_overlap(self):
        self.cfg.update(key=["id"], ignore=["ID"])
        self.assertRaises(Invalid, self.load)

    def test_width(self):
        self.cfg["steps"][0]["raw.items"] = [[1]]
        self.assertRaises(Invalid, self.load)

    def test_json_and_csv_agree(self):
        original = self.load()["digest"]
        Path("in.csv").write_text("k,v\n2,\\N\n")
        self.cfg["steps"][1]["raw.items"] = "in.csv"
        cfg = self.load()
        self.assertNotEqual(original, cfg["digest"])
        prepare(self.con, cfg)
        apply(self.con, cfg, 0, 2)
        self.assertEqual(
            self.con.execute("select * from raw.items order by k").fetchall(),
            [(1, "hello"), (2, None)],
        )

    def test_csv_checks(self):
        self.cfg["steps"][1]["raw.items"] = "bad.csv"
        Path("bad.csv").write_text("v,k\n1,2\n")
        self.assertRaises(Invalid, self.load)
        self.cfg["steps"][1]["raw.items"] = "../other.csv"
        self.assertRaises(Invalid, self.load)

    def test_empty_snapshot_and_noop(self):
        self.cfg["relations"]["raw.items"]["mode"] = "replace"
        self.cfg["steps"][1]["raw.items"] = []
        self.cfg["steps"].insert(1, {})
        cfg = self.load()
        prepare(self.con, cfg)
        apply(self.con, cfg, 0, 2)
        self.assertEqual(self.con.execute("select count(*) from raw.items").fetchone(), (1,))
        apply(self.con, cfg, 2, 3)
        self.assertEqual(self.con.execute("select count(*) from raw.items").fetchone(), (0,))

    def test_profiles_and_hidden_files_excluded(self):
        dest = self.root / "out"
        for name in [
            "models/profiles.yml",
            "models/.user.yml",
            "profiles.yml",
            "target/extra.sql",
            "models/x.sql",
        ]:
            path = Path(name)
            path.parent.mkdir(exist_ok=True)
            path.write_text("test")
        stage(self.root, dest)
        self.assertEqual(
            sorted(p.name for p in dest.rglob("*") if p.is_file()), ["dbt_project.yml", "x.sql"]
        )

    def test_external_package(self):
        Path("dependencies.yml").write_text("packages: []")
        self.assertRaises(Invalid, stage, self.root, Path("staging"))

    def test_project_run_hooks(self):
        self.project.write_text("name: x\non-run-end: [test]\n")
        self.assertRaises(Invalid, stage, self.root, Path("staging"))

    def test_path_escape(self):
        self.project.write_text("name: x\nmodel-paths: ['../outside']\n")
        self.assertRaises(Invalid, stage, self.root, Path("staging"))

    def test_reject_existing_report(self):
        self.load()
        original = self.path.read_bytes()
        with redirect_stdout(io.StringIO()) as text:
            code = main(["check", "case.json", "--out", "case.json", "--json"])
        self.assertEqual(code, 2)
        self.assertEqual(json.loads(text.getvalue())["verdict"], "inconclusive")
        self.assertEqual(self.path.read_bytes(), original)


class Comparison(Scratch):
    def pair(self, a, b, **options):
        x = snapshot(self.con, "(" + a + ")", "state_1.parquet", **options)
        y = snapshot(self.con, "(" + b + ")", "state_2.parquet", **options)
        return compare(self.con, x, y, options.get("key", ()))

    def test_multiplicity(self):
        d = self.pair("values (1),(1),(2)", "values (1),(2),(2)")
        self.assertEqual((d["left_only"], d["right_only"]), (1, 1))

    def test_unordered(self):
        self.assertTrue(self.pair("values (2),(1)", "values (1),(2)")["equal"])

    def test_schema(self):
        d = self.pair("select 1 as a", "select 1::bigint as a")
        self.assertFalse(d["schema_equal"])
        self.assertFalse(d["equal"])

    def test_changed_keys(self):
        d = self.pair(
            "select * from (values (1,1,NULL),(1,2,3)) t(a,b,c)",
            "select * from (values (1,1,4),(2,1,3)) t(a,b,c)",
            key=["a", "b"],
        )
        self.assertEqual(d["changed_keys"], 1)
        self.assertEqual(d["extra_keys"], 1)
        self.assertEqual(d["missing_keys"], 1)
        self.assertEqual(d["changed_columns"], {"c": 1})

    def test_ignored(self):
        d = self.pair("select 1 a, 2 b", "select 1 a, 3 b", ignore=["B"])
        self.assertTrue(d["equal"])

    def test_bad_key(self):
        for query in [
            "(select NULL as k)",
            "(select 1 as k union all select 1)",
            "(select 1 as x)",
        ]:
            self.assertRaises(Invalid, snapshot, self.con, query, "state_0.parquet", key=["k"])

    def test_exact_decimal(self):
        self.assertFalse(
            self.pair("select 1.000000000000000001 as x", "select 1.000000000000000002 as x")[
                "equal"
            ]
        )

    def test_empty_table(self):
        self.assertTrue(self.pair("select 1 x where false", "select 2 x where false")["equal"])
