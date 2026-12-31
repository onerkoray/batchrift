"""Real dbt executions on small disposable projects."""

import json
import os
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory


class Live(unittest.TestCase):
    def setUp(self):
        d = TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.root = Path(d.name)
        (self.root / "models").mkdir()
        (self.root / "profiles.yml").write_text("unusable: profile")
        (self.root / "dbt_project.yml").write_text(
            "name: small\nversion: '1.0.0'\nprofile: original\n"
        )
        self.cfg = {
            "model": "events",
            "relations": {
                "raw.feed": {"columns": {"id": "BIGINT", "t": "INTEGER", "v": "VARCHAR"}}
            },
            "steps": [{"raw.feed": [[1, 7, "private-fixture"]]}, {"raw.feed": [[2, 7, "later"]]}],
        }

    def check(self, sql, expected, extra=()):
        (self.root / "models/events.sql").write_text(sql)
        case = self.root / "case.json"
        case.write_text(json.dumps(self.cfg))
        cmd = [sys.executable, "-m", "batchrift", "check", str(case), "--json", *extra]
        proc = subprocess.run(
            cmd,
            env=dict(
                os.environ,
                DBT_PROFILES_DIR="unused-profile",
                DBT_TARGET="unused-target",
                DBT_FULL_REFRESH="true",
            ),
            capture_output=True,
            text=True,
            timeout=360,
        )
        self.assertEqual(proc.returncode, expected, proc.stdout + proc.stderr)
        self.assertNotIn("private-fixture", proc.stdout + proc.stderr)
        self.assertNotIn(self.root.name, proc.stdout + proc.stderr)
        self.assertFalse((self.root / "target").exists())
        self.assertFalse((self.root / "logs").exists())
        self.assertEqual((self.root / "profiles.yml").read_text(), "unusable: profile")
        return json.loads(proc.stdout)

    def test_append_loses_tied_event(self):
        self.cfg["key"] = ["id"]
        data = self.check(
            """{{ config(materialized='incremental', incremental_strategy='append') }}
            select * from raw.feed
            {% if is_incremental() %}
            where t > (select max(t) from {{ this }})
            {% endif %}""",
            1,
        )
        self.assertEqual(data["verdict"], "sensitive")
        self.assertEqual(data["edges"][0]["comparisons"][0]["diff"]["missing_keys"], 1)
        self.assertEqual(data["summary"]["dbt_runs"], 10)
        self.assertEqual(data["diagnosis"]["pattern"], "strict_max_filter")

    def test_merge_replaces_one_row(self):
        self.cfg["key"] = ["id"]
        self.cfg["relations"]["raw.feed"]["mode"] = "replace"
        self.cfg["steps"][1]["raw.feed"][0][0] = 1
        data = self.check(
            """{{ config(materialized='incremental', incremental_strategy='merge',unique_key='id') }}
            select * from raw.feed""",
            0,
        )
        self.assertEqual(data["target"]["strategy"], "merge")
        self.assertEqual(data["verdict"], "stable")

    def test_local_macro_and_export(self):
        ext = self.root / "vendor" / "helpers"
        (ext / "macros").mkdir(parents=True)
        (ext / "dbt_project.yml").write_text("name: helpers\nversion: '1.0.0'\n")
        (ext / "macros" / "cursor.sql").write_text("{% macro cursor() %}t{% endmacro %}")
        (self.root / "packages.yml").write_text("packages: [{local: vendor/helpers}]")
        self.cfg["steps"].append({"raw.feed": [[3, 8, "noise"]]})
        self.cfg["watch"] = ["raw.feed.t"]
        out = self.root / "reduced.json"
        data = self.check(
            """{{ config(materialized='incremental',incremental_strategy='append') }}
            select * from raw.feed
            {% if is_incremental() %}
            where {{ helpers.cursor() }} > (select max(t) from {{ this }})
            {% endif %}""",
            1,
            ["--shrink", str(out), "--max-probes", "2", "--budget", "2"],
        )
        self.assertEqual(data["packages"][0]["kind"], "local")
        self.assertEqual(data["reduction"]["status"], "verified")
        self.assertEqual(len(json.loads(out.read_text())["steps"]), 2)

    def test_nonrepeatable(self):
        data = self.check("""{{ config(materialized='incremental') }} select random() as v""", 2)
        self.assertIn("Non-repeatable", data["reason"])

    def test_wrong_materialization(self):
        data = self.check("select * from raw.feed", 2)
        self.assertIn("incremental model", data["reason"])

    def test_invalid_sql_fails_closed(self):
        data = self.check("select * from absent_input", 2)
        self.assertEqual(data["verdict"], "inconclusive")

    def test_timeout(self):
        data = self.check("select * from raw.feed", 2, ["--timeout", "1"])
        self.assertIn("timed out", data["reason"])

    def test_source_mutation(self):
        data = self.check(
            """{{ config(materialized='incremental',post_hook="delete from raw.feed") }}
            select * from raw.feed""",
            2,
        )
        self.assertIn("modified source", data["reason"])


if __name__ == "__main__":
    unittest.main()
