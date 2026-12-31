"""Verify archived matrix results and dashboard data without starting a server."""

import json
from pathlib import Path

from compose_history import reports

from batchrift.history import record

ROOT = Path(__file__).resolve().parents[1]
ARCHIVE = ROOT / "evidence/v5"


def check(value):
    if not value:
        raise SystemExit("Unexpected matrix evidence.")


def main():
    records = {
        p.stem: json.loads(p.read_text(encoding="utf-8"))
        for p in (ARCHIVE / "matrix").glob("*.json")
    }
    check(len(records) == 10)
    total = paired = equal = 0
    for name, r in sorted(records.items()):
        item = record(r)
        check(r["format"] == "batchrift.matrix/1" and r["version"] == "0.5.0")
        slots = [(t["id"], k) for t in r["tasks"] for k in t["ends"]]
        check(len(r["engines"]) * len(slots) * 2 == r["dbt_runs"] and r["repeats"] == 2)
        total += r["dbt_runs"]
        if len(r["engines"]) == 2:
            check(slots == [(c["task"], c["through"]) for c in r["comparisons"]])
            paired += len(slots)
            equal += sum(c["equal"] for c in r["comparisons"])
        for c in r["comparisons"]:
            if c["schema_equal"]:
                check(c["left_rows"] - c["left_only"] == c["right_rows"] - c["right_only"])
                check(c["equal"] == (c["left_only"] == c["right_only"] == 0))
            else:
                check(not c["equal"] and c["left_only"] is None and c["right_only"] is None)
        if name.endswith("-candidate"):
            proposal = json.loads(
                (ARCHIVE / "suggestions" / (name.split("-")[0] + ".json")).read_text()
            )
            check(
                item["candidate"] == proposal["candidate_sql_sha256"]
                and item["verdict"] == "stable"
            )
            check(
                all(r[key] == proposal[key] for key in ("project_sha256", "case_sha256", "model"))
            )
        if name.endswith("-port"):
            check(item["port"] != item["project"])
        if item["verdict"] == "sensitive":
            for engine in item["engines"].values():
                check(engine == dict(verdict="sensitive", mismatches=1))
        print(f"PASS {name} | {item['verdict']} | parity {item['parity']}")
    check((total, paired, equal) == (230, 40, 32))
    original = records["payment-original"]
    check(original["verdict"] == records["energy-port"]["verdict"] == "sensitive")
    check(records["territories-port"]["verdict"] == "stable")
    check(
        all(
            c["schema_changes"]
            == [dict(position=7, left=["kwh_per_ton", "DOUBLE"], right=["kwh_per_ton", "DECIMAL"])]
            for c in records["industrial-port"]["comparisons"]
        )
    )
    check(
        [c["equal"] for c in records["division"]["comparisons"]]
        == [True, False, False, True, False]
    )
    for tag, count in [("serial", 1), ("parallel", 4)]:
        check(records["payment-" + tag] == dict(original, workers=count))
    failed = json.loads((ARCHIVE / "native.json").read_text())
    check({f["project"] for f in failed} == {"energy", "industrial", "territories"})
    for row in failed:
        port = records[row["project"] + "-port"]
        check(
            row["verdict"] == "inconclusive"
            and row["project_sha256"] == port["project_sha256"]
            and row["case_sha256"] == port["case_sha256"]
        )
    volume = json.loads((ARCHIVE / "volume.json").read_text())
    check(
        volume["events"] == 10000000
        and volume["verdict"] == "stable"
        and volume["dbt_calls"] == 10
        and volume["peak_tree_rss_mib"] > 0
        and volume["sample_count"] > 0
    )
    page = (ROOT / "docs/history.html").read_text(encoding="utf-8")
    data = json.loads(
        page.split('<script type="application/json" id="data">')[1].split("</script>")[0]
    )
    check(len(data) == 24)
    for i, (actual, path) in enumerate(zip(data, reports(), strict=True), 1):
        check(actual.pop("id") == i and actual.pop("recorded"))
        check(actual == record(json.loads(path.read_text(encoding="utf-8"))))
    print(
        "PASS 230 dbt calls in 10 records, 32 of 40 equal paired comparisons, 3 native errors, volume and 24 history entries"
    )


if __name__ == "__main__":
    main()
