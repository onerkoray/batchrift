"""Recompute retained 1.0 checks offline. Historical data never counts toward the endurance gate."""

import io
import json
import re
import zipfile
from pathlib import Path
from tempfile import TemporaryDirectory

from cases import PROJECTS
from external10 import INDEX, fixture
from external_v8 import check as external
from site10 import render

from batchrift.case import load_case, require
from batchrift.causes import diagnose
from batchrift.gate import checked, load
from batchrift.qualification import FILES, verify
from batchrift.review import assess

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "evidence/v10"


def check(result):
    require(result, "Unexpected 1.0 release evidence.")


def paired():
    total = matches = 0
    for kind in PROJECTS:
        for major in (16, 17, 18):
            file = f"matrix/{kind}-{major}.json"
            d = load(DATA / file)
            external(d, kind, major)
            previous = load(ROOT / "evidence/v9" / file)
            check(
                d["version"] == "1.0.0"
                and d["verdict"] == ("sensitive" if kind in ("energy", "payments") else "stable")
            )
            check(all(c["equal"] for c in d["comparisons"]))
            total += d["dbt_runs"]
            matches += len(d["comparisons"])
            for x in (previous, d):
                x.pop("version")
                check(x["performance"].pop("elapsed_ms") > 0)
            check(previous == d)
    check((matches, total) == (78, 300))
    print("PASS 4 projects | 12 paired matrices | 78 matching checkpoints | 300 calls")
    return total


def arrivals():
    ids = {v[0] for v in PROJECTS.values()}
    total = 0
    with TemporaryDirectory() as tmp:
        for slug, row in INDEX.items():
            ids.add(row["repository_id"])
            check(
                re.fullmatch("[0-9a-f]{40}", row["revision"])
                and re.fullmatch("[0-9a-f]{64}", row["sql_sha256"])
            )
            reports = []
            for ordered, folder in enumerate(["real", "ordered"]):
                report = load(DATA / f"{folder}/{slug}.json")
                checked(report)
                path = Path(tmp) / "case.json"
                path.write_text(json.dumps(fixture(slug, bool(ordered))))
                cfg, _ = load_case(path, require_project=False)
                check(report["version"] == "1.0.0" and report["case_sha256"] == cfg["digest"])
                check(report["model"] == cfg["model"] == Path(row["sql"]).stem)
                check(report["diagnosis"] == diagnose(report))
                sensitive = not ordered and slug != "snapshot"
                check(report["verdict"] == ("sensitive" if sensitive else "stable"))
                check(report["versions"] == {"duckdb": {"database": "1.4.4", "adapter": "1.10.1"}})
                check(report["stream"]["observed_rows"] == (21 if sensitive else 24))
                if sensitive:
                    misses = report["engines"]["duckdb"]["refresh_mismatches"]
                    check(report["diagnosis"]["first_step"] == 2 and len(misses) == 3)
                    check(
                        all(
                            x["diff"]["left_only"] == 1 and x["diff"]["right_only"] == 0
                            for x in misses
                        )
                    )
                check(report["dbt_runs"] == 22)
                total += report["dbt_runs"]
                reports.append(report)
            a, b = reports
            check(
                a["project_sha256"] == b["project_sha256"]
                and a["case_sha256"] != b["case_sha256"]
                and a["tasks"] == b["tasks"]
            )
    check(len(ids) == 10 and total == 264)
    print(
        "PASS 6 additional projects | 12 matrices | 6 stable ordered controls | 5 late losses | 264 calls"
    )
    return total


def review():
    total = 0
    for event, verdict in (("pull_request", "pass"), ("merge_group", "block")):
        meta = load(DATA / f"queue/{event}.json")
        runs = meta.pop("matrices")
        check(meta == assess(event, meta["base"], meta["head"], *runs, 30))
        check(all(x["version"] == "1.0.0" for x in runs))
        check(meta["decision"] == verdict)
        if verdict == "block":
            check("result_sensitive" in meta["reasons"])
        total += sum(x["dbt_runs"] for x in runs)
    check(total == 80)
    print("PASS 2 local events | 4 matrices | 80 calls")
    return total


def duration():
    folder = DATA / "short"
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as z:
        for name in sorted(FILES):
            z.write(folder / name, name)
    result = verify(data, 600)
    check(
        result == load(folder / "short-pass.json")
        and result["decision"] == "pass"
        and result["requested_seconds"] == 600
    )
    refused = verify(data)
    check(
        refused == load(folder / "short-block.json")
        and refused["reasons"] == ["duration_shortfall"]
    )
    print("PASS 600-second paired rehearsal | 24-hour threshold correctly blocked")


if __name__ == "__main__":
    check(paired() + arrivals() + review() == 644)
    duration()
    check((ROOT / "site/index.html").read_text(encoding="utf8") == render())
    print("PASS 10 external projects | 28 retained matrices | 644 dbt calls | site reproduced")
