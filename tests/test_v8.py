"""Regression tests for input handling, diagnostics, selection and historical evidence."""

import json
import subprocess
import unittest
from argparse import Namespace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import duckdb

from batchrift.analysis import structure
from batchrift.case import Invalid, load_case
from batchrift.causes import category, changes, diagnose
from batchrift.feeds import insert, locate, prepare
from batchrift.gate import checked, load
from batchrift.history import database
from batchrift.portable import inputs
from batchrift.regressions import compare, render
from batchrift.selective import git_paths, run

ROOT = Path(__file__).resolve().parents[1]
HERE = ROOT / "examples/ingest"
DATA = ROOT / "evidence/v8"


def record(name="payments-18"):
    return load(DATA / f"matrix/{name}.json")


class LocalFiles(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name).resolve()
        self.file = self.folder / "records.csv"
        self.file.write_bytes(b'id,txt\n1,"first, item"\n2,\\N\n3,""\n4,"multi\nline"\n')
        self.columns = {"id": "BIGINT", "txt": "VARCHAR"}
        self.con = duckdb.connect(config={"threads": 1})
        self.addCleanup(self.con.close)
        self.con.execute("create table dest (id bigint, txt varchar)")

    def feed(self, path="records.csv"):
        meta, local = prepare({"file": path}, self.folder, self.columns, self.folder)
        return dict(meta, path=local)

    def test_csv(self):
        feed = self.feed()
        insert(self.con, False, "dest", self.columns, feed)
        self.assertEqual(
            self.con.execute("select * from dest order by id").fetchall(),
            [(1, "first, item"), (2, None), (3, ""), (4, "multi\nline")],
        )

    def test_csv_preserves_embedded_crlf(self):
        # Keep record and field line endings independent of the host platform.
        self.file.write_bytes(b'id,txt\r\n1,"multi\r\nline"\r\n')
        insert(self.con, False, "dest", self.columns, self.feed())
        self.assertEqual(self.con.execute("from dest").fetchall(), [(1, "multi\r\nline")])

    def test_staged_immutable(self):
        item = self.feed()
        self.file.write_text("id,txt\n12,changed\n")
        self.assertNotEqual(item["sha256"], self.feed()["sha256"])
        insert(self.con, False, "dest", self.columns, item)
        self.assertEqual(self.con.execute("select count(*) from dest").fetchone(), (4,))

    def test_empty_csv(self):
        self.file.write_text("id,txt\n")
        self.assertEqual(self.feed()["rows"], 0)

    def test_csv_header(self):
        self.file.write_text("txt,id\nbad,1\n")
        with self.assertRaises(Invalid):
            self.feed()

    def test_file_cardinality(self):
        with self.assertRaises(Invalid):
            insert(self.con, False, "dest", self.columns, dict(self.feed(), rows=12))

    def test_invalid_paths(self):
        for name in (
            "../records.csv",
            "*.csv",
            "[0].csv",
            "a?.csv",
            "no.txt",
            str(self.file),
            "https://invalid",
            "",
        ):
            with self.subTest(name=name), self.assertRaises(Invalid):
                locate(self.folder, name)

    def test_link(self):
        link = self.folder / "other.csv"
        try:
            link.symlink_to(self.file)
        except OSError:
            self.skipTest("Links unavailable")
        with self.assertRaises(Invalid):
            locate(self.folder, link.name)

    def parquet(self, query):
        name = str(self.folder / "test.parquet").replace("'", "''")
        self.con.execute(f"copy ({query}) to '{name}' (format parquet)")

    def test_parquet(self):
        self.parquet("select 7::bigint id, 'hello' txt")
        insert(self.con, False, "dest", self.columns, self.feed("test.parquet"))
        self.assertEqual(self.con.execute("from dest").fetchall(), [(7, "hello")])

    def test_parquet_order(self):
        self.parquet("select 'hello' txt, 7::bigint id")
        with self.assertRaises(Invalid):
            self.feed("test.parquet")

    def test_parquet_type(self):
        self.parquet("select '7' id, 'hello' txt")
        with self.assertRaises(Invalid):
            self.feed("test.parquet")

    def test_digest_stable(self):
        cfg, _ = load_case(HERE / "case.json", allow_files=True)
        run, _ = load_case(HERE / "case.json", allow_files=True, feed_dir=self.folder)
        self.assertEqual(cfg["digest"], run["digest"])
        self.assertNotIn(str(self.folder), json.dumps(cfg))

    def test_requires_stream(self):
        with self.assertRaises(Invalid):
            load_case(HERE / "case.json")

    def test_replace(self):
        cfg, _ = load_case(HERE / "case.json", allow_files=True, feed_dir=self.folder)
        cfg["relations"]["raw.events"]["mode"] = "replace"
        inputs(self.con, cfg, False, 0, 2, True)
        self.assertEqual(self.con.execute("from raw.events order by id").fetchall(), [(3,), (4,)])

    def test_unknown_property(self):
        with self.assertRaises(Invalid):
            prepare(
                {"file": "records.csv", "url": "unused"}, self.folder, self.columns, self.folder
            )


class Causes(unittest.TestCase):
    def test_paired_loss(self):
        report = diagnose(record())
        self.assertEqual((report["first_step"], report["hypothesis"]), (2, "bounded_lookback"))
        self.assertEqual({x["scope"] for x in report["witnesses"]}, {"duckdb", "postgres"})

    def test_no_hypothesis_without_sql(self):
        data = record()
        del data["sql_change"]
        self.assertIsNone(diagnose(data)["hypothesis"])

    def test_stable(self):
        self.assertEqual(diagnose(record("industrial-16"))["status"], "no_difference")

    def test_schema_drift(self):
        d = diagnose(load(ROOT / "evidence/v6/matrix/industrial.json"))
        self.assertEqual(d["witnesses"][0]["kind"], "schema_drift")

    def test_extra(self):
        self.assertEqual(
            category(dict(schema_equal=True, left_rows=2, right_rows=3, left_only=0, right_only=1)),
            "extra_rows",
        )

    def test_bad_count(self):
        d = record()
        d["engines"]["duckdb"]["refresh_mismatches"][0]["diff"]["right_only"] = 10
        with self.assertRaises(Invalid):
            diagnose(d)

    def test_bad_checkpoint(self):
        d = record()
        d["checkpoints"][0]["rows"] += 1
        with self.assertRaises(Invalid):
            checked(d)

    def test_bad_digest(self):
        d = record()
        d["inputs"][0]["sha256"] = "short"
        with self.assertRaises(Invalid):
            checked(d)

    def test_wrong_pair(self):
        d = record()
        a, b = d["checkpoints"][:2]
        a["rows"] += 1
        b["rows"] -= 1
        with self.assertRaises(Invalid):
            checked(d)

    def test_catalog_only(self):
        with duckdb.connect() as con:

            def sql(db, string):
                return structure(con, f"""select '{string}' from "{db}".main.tab""", catalog=db)

            self.assertEqual(sql("lab1", "fixed"), sql("lab2", "fixed"))
            self.assertNotEqual(sql("lab1", "lab1"), sql("lab2", "lab2"))

    def test_unsupported_syntax(self):
        self.assertEqual(changes([("initial", None)])["status"], "unavailable")
        self.assertEqual(changes([])["status"], "variable_or_incomplete")


class Regression(unittest.TestCase):
    def setUp(self):
        self.rows = [
            dict(checked(load(DATA / f"ledger/run-{i}.json")), id=i, project_label="Ledger")
            for i in (1, 2, 3)
        ]

    def test_transitions(self):
        self.assertEqual(
            [v["status"] for v in compare(self.rows)["events"]],
            ["first", "regression", "recovered"],
        )

    def test_isolation(self):
        self.rows[1].pop("project_label")
        self.assertEqual(
            [v["status"] for v in compare(self.rows)["events"]], ["first", "first", "stable"]
        )

    def test_skip_duplicates(self):
        result = compare([{}, *self.rows, *self.rows])
        self.assertEqual((result["duplicates"], result["skipped"]), (3, 1))

    def test_timing_limit(self):
        rows = [
            dict(self.rows[0], id=i, measurement=str(i), elapsed_ms=t)
            for i, t in enumerate((980, 1000, 1020, 1251), 1)
        ]
        d = compare(rows)["events"]
        self.assertIsNone(d[2]["budget"])
        self.assertEqual(d[3]["budget"]["decision"], "block")

    def test_embedded_escape(self):
        self.rows[0]["project_label"] = "</script><script>throw 1"
        self.assertNotIn("</script><script>throw 1", render(compare(self.rows)))

    def test_empty_history(self):
        self.assertEqual(compare([])["events"], [])

    def test_sqlite(self):
        with TemporaryDirectory() as tmp:
            rows = database(Path(tmp) / "runs.sqlite", [record()])
            self.assertEqual(compare(rows)["events"][0]["cause"]["hypothesis"], "bounded_lookback")


class Selective(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        node = dict(
            unique_id="model.file_lab.received",
            name="received",
            resource_type="model",
            package_name="file_lab",
            config={"materialized": "incremental"},
            original_file_path="models/received.sql",
        )
        self.doc = dict(metadata=dict(project_name="file_lab"), nodes={node["unique_id"]: node})
        self.manifest = root / "manifest.json"
        self.manifest.write_text(json.dumps(self.doc))
        self.args = Namespace(
            project=HERE,
            manifest=self.manifest,
            changed=["models/received.sql"],
            base=None,
            git_base=None,
            cases_dir=HERE,
            results_dir=None,
            engine="duckdb",
            pg_major=None,
            timeout=300,
            debug=False,
        )
        self.root = root

    def test_coverage_block(self):
        self.args.cases_dir = self.root / "empty"
        self.args.cases_dir.mkdir()
        with patch("batchrift.selective.evaluate") as call:
            self.assertEqual(run(self.args)["reason"], "missing_cases")
            call.assert_not_called()

    def test_skip_identical(self):
        self.args.changed = []
        self.args.base = self.manifest
        self.assertEqual(run(self.args)["runs"], [])

    def test_project_mismatch(self):
        self.doc["metadata"]["project_name"] = "unrelated"
        self.manifest.write_text(json.dumps(self.doc))
        with self.assertRaises(Invalid):
            run(self.args)

    def test_preflight_race(self):
        with patch("batchrift.selective.evaluate", return_value=record()):
            with self.assertRaises(Invalid):
                run(self.args)

    def test_git_option(self):
        with self.assertRaises(Invalid):
            git_paths(self.root, "--help")

    def test_git_diff(self):
        def git(*args):
            return (
                subprocess.check_output(
                    [
                        "git",
                        "-C",
                        str(self.root),
                        "-c",
                        "user.name=fixture",
                        "-c",
                        "user.email=",
                        *args,
                    ],
                    stderr=subprocess.DEVNULL,
                )
                .decode()
                .strip()
            )

        git("init", "-q")
        git("add", "manifest.json")
        git("commit", "-qm", "Base")
        base = git("rev-parse", "HEAD")
        self.manifest.rename(self.root / "changed file.json")
        git("add", "-A")
        git("commit", "-qm", "Change")
        self.assertEqual(set(git_paths(self.root, base)), {"manifest.json", "changed file.json"})
