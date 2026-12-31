"""Recompute release invariants and the offline history from bundled evidence."""

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from external_v8 import check as external
from probe8 import verify as probe
from scale8 import verify as scale

from batchrift.gate import checked, load
from batchrift.history import database
from batchrift.regressions import compare, render
from batchrift.trend import assess

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "evidence/v8"
LABELS = {
    "payments": "Subscriptions",
    "energy": "Energy platform",
    "industrial": "Industrial operations",
    "territories": "Territories",
}


def check(ok):
    if not ok:
        raise ValueError("Unexpected release evidence.")


def history(path):
    calls = checks = 0
    check(len(list((BASE / "matrix").glob("*.json"))) == 12)
    for major in (16, 17, 18):
        for kind, label in LABELS.items():
            d = load(BASE / f"matrix/{kind}-{major}.json")
            external(d, kind, major)
            check(d["version"] == "0.8.0" and d["sql_change"]["status"] == "compared")
            if kind in ("payments", "energy"):
                check(
                    d["diagnosis"]["hypothesis"] == "bounded_lookback"
                    and d["diagnosis"]["first_step"] == 2
                )
            check(all(c["equal"] for c in d["comparisons"]))
            calls += d["dbt_runs"]
            checks += len(d["comparisons"])
            database(path, [d], label, f"PostgreSQL {major}")
    check((calls, checks) == (300, 78))
    for i in (2, 3, 4):
        d = load(BASE / f"timing/territories-18-{i}.json")
        external(d, "territories", 18)
        if i == 4:
            timed = assess(checked(d), database(path))
        database(path, [d], LABELS["territories"], f"Timing run {i}")
    series = load(BASE / "ledger/run-1.json")
    for i in (1, 2, 3):
        d = load(BASE / f"ledger/run-{i}.json")
        check(d["case_sha256"] == series["case_sha256"] and d["dbt_runs"] == 10)
        if i == 2:
            check(d["diagnosis"]["hypothesis"] == "qualify_row_number")
        database(
            path, [d], "Ledger control", ["Baseline", "Filter enabled", "Filter removed"][i - 1]
        )
    result = compare(database(path))
    events = result["events"]
    check(
        len(events) == 18
        and [row["status"] for row in events[-3:]] == ["first", "regression", "recovered"]
    )
    check(
        all(
            events[14]["budget"][k] == timed[k]
            for k in ("samples", "limit_ms", "median_ms", "mad_ms", "decision")
        )
    )
    return result


def release():
    total = 0
    for kind in LABELS:
        d = load(BASE / f"ci/{kind}.json")
        check(d["decision"] == ("pass" if kind == "industrial" else "block"))
        original = load(BASE / f"matrix/{kind}-18.json")
        check(d["project_sha256"] == original["project_sha256"])
        if kind == "territories":
            check(
                not d["runs"]
                and d["selection"]["uncovered"] == ["fact_sale"]
                and d["reason"] == "missing_cases"
            )
        else:
            (row,) = d["runs"]
            check(
                row["verdict"] == original["verdict"]
                and row["case_sha256"] == original["case_sha256"]
            )
            total += row["calls"]
    check(total == 42)
    probe_calls = 0
    for kind in ("energy", "payments"):
        d = load(BASE / f"probes/{kind}.json")
        probe(d)
        check(d["before"]["case_sha256"] == load(BASE / f"matrix/{kind}-18.json")["case_sha256"])
        probe_calls += sum(d[k]["dbt_runs"] for k in ("before", "after"))
    check(probe_calls == 64)
    e = load(BASE / "endurance.json")
    n = 100_000_000
    check(len(e["cycles"]) == 120 and e["rows"] == n and e["elapsed_seconds"] > 0)
    for i, c in enumerate(e["cycles"], 1):
        check(
            c["cycle"] == i
            and c["rows"] == n
            and c["wrong_positions"] == 0
            and c["sum_id"] == n * (n + 1) // 2
            and c["writer_exit"] == 77
            and c["wal_bytes"] > 0
        )
    v = load(BASE / "scale.json")
    scale(v["matrix"], n)
    check(v["rows"] == n and v["samples"] > 0 and v["rss_mib"] > 0 and v["elapsed_seconds"] > 0)
    return dict(
        matches=78,
        checks=78,
        matrices=12,
        cycles=len(e["cycles"]),
        seconds=v["elapsed_seconds"],
        rss=v["rss_mib"],
        recovery=e["elapsed_seconds"],
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build", action="store_true")
    args = parser.parse_args()
    with TemporaryDirectory() as folder:
        rows = history(Path(folder) / "history.sqlite")
    page = render(rows, release())
    doc = ROOT / "docs/regressions.html"
    archive = BASE / "regressions.json"
    if args.build:
        doc.write_text(page, encoding="utf8")
        archive.write_text(json.dumps(rows, indent=2) + "\n")
    check(load(archive) == rows and doc.read_text(encoding="utf8") == page)
    print("PASS 12 external matrices | 300 calls | 78 matching checks | 3 PostgreSQL versions")
    print("PASS 3 additional timing matrices | 60 calls | 3 ledger matrices | 30 calls")
    print("PASS 4 CI selections | 42 calls | 4 window probe matrices | 64 calls")
    print("PASS 100 million rows | 10 calls | 120 independent writer exits and recoveries")
    print("PASS 506 recorded dbt calls | regression, recovery, timing budget and offline report")


if __name__ == "__main__":
    main()
